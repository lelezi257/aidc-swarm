"""Discover approved site MCP tools and collect their original read-only evidence."""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.sse import sse_client
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client


def configured(tenant: str) -> dict:
    path = os.getenv("AIDC_CONNECTORS_FILE")
    if not path:
        return {}
    return json.loads(Path(path).read_text()).get(tenant, {})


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
    config=configured(tenant)[server]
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


def allowed(config, employee):
    return {item["id"]:item for item in config.get("reads",[]) if employee in item["employees"]}


async def collect(ledger, execution, server, binding):
    tenant, employee=execution.namespace_id,execution.agent_id
    config=configured(tenant)[server]
    item=allowed(config,employee)[binding]
    # Only the site operator supplies the method and its resource scope. The model chooses a published binding.
    case = ledger.read_intake(tenant,execution.request_id,employee)["case"]
    if case not in item.get("cases",[]):
        raise PermissionError("Evidence source outside this incident")
    args=item.get("arguments",{})
    async with asyncio.timeout(35), connected(config) as session:
        def check_binding():
            current = configured(tenant).get(server, {})
            authorized = allowed(current, employee).get(binding)
            if current != config or authorized != item or case not in item.get("cases", []):
                raise PermissionError("Evidence authorization changed during the read")
        check_binding()
        with ledger.transaction() as db:
            starting_seq = db.execute("SELECT MAX(seq) FROM events WHERE case_id=?", (case,)).fetchone()[0]
        result=await session.call_tool(item["method"],arguments=args)
        check_binding()
        if result.isError:
            raise RuntimeError("MCP service reported a failed read")
        body=result.model_dump(mode="json",by_alias=True,exclude_none=True)
        encoded=json.dumps(body,ensure_ascii=False).encode()
        if len(encoded)>512000:
            raise ValueError("Evidence exceeds the configured record limit")
        receipt={"server":server,"method":item["method"],"binding":binding,"scope":item.get("scope"),
                 "read_started_after_seq": starting_seq, "arguments":args,"sha256":hashlib.sha256(encoded).hexdigest(),"result":body}
        ledger.evidence(tenant,execution.request_id,employee,receipt)
        return receipt
