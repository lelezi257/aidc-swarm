"""Discover approved site MCP tools and collect their original read-only evidence."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import time
from contextlib import AsyncExitStack, asynccontextmanager
from urllib.parse import urlsplit

from aidc_swarm.site.artifacts import evidence_policy, shared_receipt
from aidc_swarm.site.binding_rules import effective as configured
from aidc_swarm.cases.scene import observation, quality
from aidc_swarm.site.site_scope import case_entries, signature

from mcp import ClientSession, StdioServerParameters
from mcp.client.sse import sse_client
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client


def approved_http_endpoint(url: str, token: str = "") -> dict:
    target = urlsplit(url)
    if (target.scheme not in {"https", "http"} or not target.hostname or target.username or target.password
            or target.query or target.fragment or not target.path or target.netloc != target.netloc.lower()):
        raise ValueError("请填写站点许可的 MCP 服务地址")
    origin = f"{target.scheme}://{target.netloc}"
    allowed = {part.strip().rstrip("/") for part in os.getenv("AIDC_MCP_ORIGINS", os.getenv("AIDC_PACK_MCP_ORIGINS", "")).split(",")}
    if origin not in allowed or (target.scheme == "http" and target.hostname not in {"127.0.0.1", "localhost", "::1"}):
        raise ValueError("MCP 主机未获站点许可，非本机地址须使用 HTTPS")
    connection = {"transport": "streamable-http", "url": url}
    if token:
        if not re.fullmatch(r"AIDC_PACK_TOKEN_[A-Z0-9_]{1,48}", token) or not os.getenv(token):
            raise ValueError("请选择已配置的连接凭据引用")
        connection["header_env"] = {"Authorization": token}
    return connection


@asynccontextmanager
async def connected(config):
    async with AsyncExitStack() as stack:
        mode = config["transport"]
        if mode == "stdio":
            params = StdioServerParameters(command=config["command"], args=config.get("args",[]),
                                          env={k:os.environ[k] for k in config.get("env_refs",[])})
            read,write = await stack.enter_async_context(stdio_client(params))
        else:
            headers = {name:os.environ[ref] for name,ref in config.get("header_env",{}).items()}
            if mode == "sse":
                read,write = await stack.enter_async_context(sse_client(config["url"],headers=headers))
            elif mode == "streamable-http":
                read,write,_ = await stack.enter_async_context(streamablehttp_client(config["url"],headers=headers))
            else:
                raise ValueError("Unsupported MCP transport")
        session=await stack.enter_async_context(ClientSession(read,write))
        await session.initialize()
        yield session


async def discover(tenant,server):
    return await discover_config(configured(tenant)[server])


async def discover_config(config):
    async with asyncio.timeout(25), connected(config) as session:
        cursor=None
        seen=set()
        result={}
        while True:
            page=await session.list_tools(cursor=cursor)
            for item in page.tools:
                result[item.name]=item.model_dump(mode="json",by_alias=True,exclude_none=True)
            cursor=page.nextCursor
            if not cursor:
                return result
            if cursor in seen:
                raise ValueError("Repeated MCP cursor")
            seen.add(cursor)


def allowed(server, config, employee, case, signatures):
    entries = case_entries(server, config, "reads", case, signatures)
    if config.get("provider_kind") == "adx":
        # The remaining ADX API includes creation, release and file/process mutations.
        entries = {name: item for name, item in entries.items()
                   if item["method"] in {"read_sandbox_text", "sandbox_info", "command_status"}
                   and item.get("arguments", {}).get("environment_id")
                   and item["arguments"]["environment_id"] == item.get("scope")}
    write_methods = {entry.get("method") for entry in config.get("actions", [])} | {"command_run"}
    return {name: item for name, item in entries.items() if employee in item.get("employees", [])
            and item.get("method") not in write_methods}


def available(ledger, server, config, employee, case, signatures):
    entries=allowed(server,config,employee,case,signatures)
    gated={key:item for key,item in entries.items() if item.get("after_action")}
    if not gated:
        return entries
    with ledger.transaction() as db:
        completed={(row["server"],row["binding"]) for row in db.execute(
            "SELECT server,binding FROM site_actions WHERE case_id=? AND state='executed'",(case,))}
    return {key:item for key,item in entries.items() if key not in gated or
            (item["after_action"].get("server"),item["after_action"].get("binding")) in completed}


async def collect(ledger, execution, server, binding, *, expected_signature=None):
    tenant, employee=execution.namespace_id,execution.agent_id
    config=configured(tenant)[server]
    # Only the site operator supplies the method and its resource scope. The model chooses a published binding.
    case = ledger.read_intake(tenant,execution.request_id,employee)["case"]
    signatures = ledger.site_signatures(tenant, case)
    item = available(ledger, server, config, employee, case, signatures).get(binding)
    if not item or (expected_signature is not None and signature(server, config, "reads", item) != expected_signature):
        raise PermissionError("Evidence source outside this incident")
    policy = evidence_policy(item)
    args=item.get("arguments",{})
    def check_binding():
        current = configured(tenant).get(server, {})
        authorized = available(ledger, server, current, employee, case, signatures).get(binding)
        if (not authorized or signature(server, current, "reads", authorized)
                != signature(server, config, "reads", item)):
            raise PermissionError("Evidence authorization changed during the read")
    check_binding()
    with ledger.transaction() as db:
        ledger.require_open(db, case)
        starting_seq = db.execute("SELECT MAX(seq) FROM events WHERE case_id=?", (case,)).fetchone()[0]
    identity = {"server": server, "binding": binding, "method": item["method"], "scope": item.get("scope"),
                "read_started_after_seq": starting_seq, "binding_signature": signature(server, config, "reads", item)}
    try:
        async with asyncio.timeout(35), connected(config) as session:
            result = await session.call_tool(item["method"], arguments=args)
    except Exception:
        check_binding()
        failure = {**identity, "status": "failed", "reason": "mcp_transport_error"}
        seq = ledger.evidence(tenant, execution.request_id, employee, failure, failed=True)
        return {**failure, "receipt_seq":seq}
    check_binding()
    if result.isError:
        text = getattr(result.content[0], "text", "") if result.content else ""
        missing = re.fullmatch(r"([A-Za-z][A-Za-z0-9_]{0,63}) is required", text.strip())
        failure = {**identity, "status": "failed", "reason": "mcp_tool_error"}
        if missing:
            failure.update(reason="missing_required_argument", field=missing.group(1))
        seq = ledger.evidence(tenant, execution.request_id, employee, failure, failed=True)
        return {**failure, "receipt_seq":seq}
    body = result.model_dump(mode="json", by_alias=True, exclude_none=True)
    encoded = json.dumps(body, ensure_ascii=False).encode()
    if len(encoded) > 512000:
        raise ValueError("Evidence exceeds the configured record limit")
    receipt = {**identity, "arguments": args, "sha256": hashlib.sha256(encoded).hexdigest(), "result": body}
    shared, original = shared_receipt(body, encoded, policy)
    if original:
        receipt.pop("arguments")
        receipt["restricted_original"] = True
        receipt["result"] = shared
    fact = observation(tenant, server, item, receipt["result"])
    if fact:
        receipt["observation"] = fact
    gap = quality(item, fact, time.time())
    if gap:
        receipt["evidence_gap"] = gap
    seq = ledger.evidence(tenant, execution.request_id, employee, receipt, original=original)
    return {**receipt, "receipt_seq":seq}
