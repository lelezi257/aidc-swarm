"""Preview, probe and install the shipped inference operations pack."""
from __future__ import annotations

import asyncio
import json

from cryptography.fernet import InvalidToken
from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from aidc_swarm.agents.identity import CHIEF
from aidc_swarm.api.schemas import Input
from aidc_swarm.host.models import PersistentAgentError
from aidc_swarm.site import binding_rules, provider_catalog
from aidc_swarm.site.connectors import configured, connected, discover_config
from aidc_swarm.site.packs import install as packs
from aidc_swarm.site.site_scope import signature


class PackInput(BaseModel):
    name: str = Field(min_length=1, max_length=63)
    candidate: str = Field(default="", max_length=150)
    url: str = Field(default="", max_length=1000)
    token: str = Field(default="", max_length=64)
    namespace: str = Field(default="", max_length=63)
    service: str = Field(default="", max_length=63)
    alert_source: str = Field(default="", max_length=150)
    alert_name: str = Field(default="InferenceRequestFailed", min_length=1, max_length=100)
    enable_actions: bool = False
    approved: str | None = Field(default=None, max_length=512)


class PresetInput(BaseModel):
    kind: str = Field(max_length=30)
    name: str = Field(min_length=1, max_length=63)
    candidate: str = Field(min_length=1, max_length=150)
    employee: str = Field(min_length=1, max_length=150)
    approved: str | None = Field(default=None, max_length=512)


def register(app, *, intake, ledger, library, members, principal, roles, selection, service, worker_persona, signer):
    @app.get("/api/site/packs")
    def list_packs(t=Depends(roles("admin"))):
        pack = packs.manifest()
        candidates = provider_catalog.deployed_catalog(t)
        primary_read = pack["connector"]["primary_read"]
        return {
            **{k: pack[k] for k in ("name", "version", "title", "local_roles")},
            "candidates": [{"name": name, "scope": next((r.get("scope") for r in config.get("reads", [])
                                                        if r.get("method") == primary_read), "")}
                           for name, config in candidates.items() if any(r.get("method") == primary_read
                               for r in config.get("reads", []))],
            "sources": [m["id"] for m in members() if m["tenant"] == t and m["role"] == "alert"],
            "installed": sorted(set(provider_catalog.candidates(binding_rules.database(), t)) - set(candidates)),
        }

    async def inspect(config, *, tools=None):
        if tools is None:
            tools = await discover_config(config)
        required = {r["method"] for kind in ("reads", "actions") for r in config.get(kind, [])
                    if not r.get("unavailable_reason")}
        if missing := sorted(required - set(tools)):
            raise ValueError("连接器缺少工具 " + "、".join(missing))
        if any((tools[r["method"]].get("annotations") or {}).get("readOnlyHint") is False
               for r in config.get("reads", []) if r["method"] in tools):
            raise ValueError("该连接声明部分读取操作可写，无法安装")
        return tools

    @app.post("/api/site/packs/prepare")
    async def prepare(body: PackInput, t=Depends(roles("admin"))):
        try:
            pack = packs.manifest()
            config = make_draft(t, pack, body)
            await check_draft(config, body, pack)
            spec = pack["connector"]
            check = next(r for r in config["reads"] if r["method"] == spec["primary_read"])
            async with asyncio.timeout(20), connected(config) as session:
                reply = await session.call_tool(check["method"], arguments=check.get("arguments", {}))
                if reply.isError or not reply.content:
                    raise ValueError("工具可发现，读取工作负载失败。请核对服务账号、现场对象和权限")
                value = reply.structuredContent or json.loads(reply.content[0].text)
            if (not isinstance(value, dict) or "/".join(str(value.get(field)) for field in spec["scope_fields"]) != check["scope"]):
                raise ValueError("连接器实际返回的命名空间或工作负载与授权范围不符")
            return {"approved": sign(t, approval(pack, config, body.name)), "scope": check["scope"],
                    "readiness": {"workload": "verified", "alert": "awaiting_test_alert", "notification": "awaiting_route_test"},
                    "workload": {key: value.get(key) for key in spec["receipt_fields"]},
                    "documents": [{"title": d["title"], "kind": d["kind"]} for d in pack["documents"]],
                    "missing": sorted(packs.methods(pack) - {r["method"] for r in config["reads"]}),
                    "operations": [{"name": r["id"], "method": r["method"], "kind": kind}
                                   for kind in ("reads", "actions") for r in config.get(kind, [])]}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(502, "现场连接检查失败 " + type(exc).__name__) from exc

    async def check_draft(config, body, pack):
        tools = await discover_config(config)
        if body.url:
            # Remote read-only targets can start with workload evidence. Missing
            # optional tools will be shown before publication.
            config["reads"] = [r for r in config["reads"] if r["method"] == pack["connector"]["primary_read"] or r["method"] in tools]
        await inspect(config, tools=tools)

    def make_draft(tenant, pack, body):
        if body.url and not any(m["tenant"] == tenant and m["role"] == "alert" and m["id"] == body.alert_source
                                for m in members()):
            raise ValueError("请选择本站告警来源")
        return packs.draft(tenant, pack, **body.model_dump(exclude={"approved"}))

    def approval(pack, config, name):
        return provider_catalog.digest([pack["digest"], config, name])

    def sign(tenant, digest):
        return signer.encrypt(f"{tenant}:{digest}".encode()).decode()

    def confirm(tenant, token, digest):
        try:
            value = signer.decrypt((token or "").encode(), ttl=600).decode()
            if value == f"{tenant}:{digest}":
                return
        except InvalidToken:
            pass
        raise ValueError("现场检查已过期或内容已修改，请重新检查后发布")

    @app.post("/api/site/packs/install")
    async def install(body: PackInput, t=Depends(roles("admin")), person=Depends(principal)):
        try:
            pack = packs.manifest()
            config = make_draft(t, pack, body)
            selection(t)
            await check_draft(config, body, pack)
            confirm(t, body.approved, approval(pack, config, body.name))
            result = await asyncio.to_thread(packs.install, t, person["id"], body.name, pack, config,
                                             selection, library, service, worker_persona)
            return {"name": body.name, "version": pack["version"], "roles": result}
        except (ValueError, PersistentAgentError) as exc:
            raise HTTPException(409, str(exc)) from exc
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(502, "发布未完成，可核对配置后重试 " + type(exc).__name__) from exc

    @app.get("/api/site/connection-presets")
    def connection_presets(t=Depends(roles("admin"))):
        candidates = provider_catalog.deployed_catalog(t)
        return [{"kind": kind, "title": spec["title"], "candidates": [name for name, config in candidates.items()
                if any(entry["method"] in spec["methods"] for entry in config.get("reads", []))]}
                for kind, spec in packs.PRESETS.items()]

    @app.post("/api/site/connection-presets/apply")
    async def apply_preset(body: PresetInput, t=Depends(roles("admin")), person=Depends(principal)):
        try:
            if body.employee not in {w.agent_id for w in service.list_colleagues(t) if w.enabled and w.current_version
                                     and w.source_template_id != CHIEF}:
                raise ValueError("请选择本站已发布的专项员工")
            config = packs.preset(t, body.kind, body.name, body.candidate, body.employee)
            path = binding_rules.database()
            if body.name in binding_rules.deployment(t) or body.name in provider_catalog.deployed_catalog(t):
                raise ValueError("此接入名称已被站点占用")
            proof = provider_catalog.digest([body.name, config])
            await inspect(config)
            if not body.approved:
                checked = []
                async with asyncio.timeout(35), connected(config) as session:
                    for read in config["reads"]:
                        reply = await session.call_tool(read["method"], arguments=read.get("arguments", {}))
                        if reply.isError:
                            raise ValueError(f"工具已发现，{read['method']} 取证失败")
                        checked.append({"tool": read["method"], "scope": read["scope"]})
                return {"approved": sign(t, proof), "checked": checked}
            confirm(t, body.approved, proof)
            provider_catalog.publish_pack(path, t, body.name, person["id"], config, body.kind, {})
            return {"name": body.name}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(502, "连接预设未就绪 " + type(exc).__name__) from exc

    @app.get("/api/site/packs/{name}/status")
    def pack_status(name: str, t=Depends(roles("admin"))):
        if name not in configured(t):
            raise HTTPException(404)
        with ledger.transaction() as db:
            row = db.execute("""SELECT c.id FROM cases c JOIN events e ON e.case_id=c.id
                JOIN json_each(e.payload, '$.bindings') b
                WHERE c.tenant=? AND c.origin='alert' AND e.kind='site.matched'
                AND json_extract(b.value,'$.server')=? ORDER BY e.seq DESC LIMIT 1""", (t, name)).fetchone()
            if not row:
                return {"alert_case": None, "notification": None}
            notice = db.execute("SELECT phase,state FROM duty_notices WHERE case_id=? ORDER BY rowid DESC LIMIT 1",
                                (row["id"],)).fetchone()
        return {"alert_case": row["id"], "notification": dict(notice) if notice else None}

    @app.post("/api/site/packs/{name}/trial")
    def trial(name: str, body: Input, t=Depends(roles("admin")), person=Depends(principal)):
        path = binding_rules.database()
        if name not in set(provider_catalog.candidates(path, t)) - set(provider_catalog.deployed_catalog(t)):
            raise HTTPException(404)
        config = configured(t).get(name)
        if config is None:
            raise HTTPException(409, "现场连接已停用")
        bindings = [{"server": name, "kind": "reads", "binding": row["id"], "scope": row["scope"],
                     "source": person["id"], "employees": row["employees"],
                     "signature": signature(name, config, "reads", row)}
                    for row in config["reads"] if not row.get("after_action")]
        key = f"{name}-{provider_catalog.digest([person['id'], body.key])[:32]}"
        return intake(t, "web", Input(key=key, text=body.text), person["id"],
                      alert_snapshot={"source": person["id"], "bindings": bindings})
