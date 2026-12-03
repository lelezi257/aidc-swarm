from __future__ import annotations
import json
from aidc_swarm.config import deployment_path
from aidc_swarm.config import initial_model_name
import os
from pathlib import Path
from fastapi import Depends, FastAPI, HTTPException, Request
from aidc_swarm.site import binding_rules
from aidc_swarm.site import provider_catalog
from aidc_swarm.site.connectors import configured, discover, discover_config
from aidc_swarm.agents.identity import CHIEF
from aidc_swarm.api.schemas import DispatchChange, Publication, RuleChange


def register(app, *, channels, connector_health, control, members, principal, profiles, roles, service):
    @app.get("/api/site/domains")
    def site_domains(t=Depends(roles("admin","edit","view"))):
        path=deployment_path("domains")
        extra=json.loads(Path(path).read_text()).get(t,[]) if path else []
        return [
            {"name":d["name"],"url":d["url"]} for d in extra
            if isinstance(d.get("name"),str) and isinstance(d.get("url"),str) and d["url"].startswith("https://")]

    @app.get("/api/site/providers")
    def providers(t=Depends(roles("admin"))):
        return provider_catalog.overview(binding_rules.database(),t,binding_rules.deployment(t))

    @app.post("/api/site/providers/{name}")
    async def publish_provider(name: str, body: Publication, t=Depends(roles("admin")), person=Depends(principal)):
        config=provider_catalog.catalog(t).get(name)
        if not config:
            raise HTTPException(404)
        if body.active:
            published = {w.agent_id for w in service.list_colleagues(t)
                         if w.enabled and w.current_version and w.source_template_id != CHIEF}
            if set(body.assignments.values()) - published:
                raise HTTPException(422, "请从本站已发布的专项员工中选择")
            try:
                provider_catalog.resolve_assignments(config, body.assignments)
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            try:
                actual=await discover_config(config)
            except Exception as exc:
                raise HTTPException(502,"服务发现失败："+type(exc).__name__) from exc
            required={e["method"] for kind in ("reads","actions") for e in config.get(kind,[]) if not e.get("unavailable_reason")}
            if required-set(actual):
                raise HTTPException(409,"工具目录缺少已登记的方法")
            if any((actual[e["method"]].get("annotations") or {}).get("readOnlyHint") is False
                   for e in config.get("reads",[]) if not e.get("unavailable_reason")):
                raise HTTPException(409,"供应方声明可写的工具不能发布为只读")
        try:
            provider_catalog.publish(binding_rules.database(),t,name,person["id"],body.version,body.revision,
                                     body.active,binding_rules.deployment(t),body.assignments)
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc
        return {"published":body.active}

    @app.get("/api/connectors")
    def connectors(t=Depends(roles("admin","edit","view"))):
        return [{"name":name,"transport":c["transport"],"reads":[v["id"] for v in c.get("reads",[])]}
                for name,c in configured(t).items()]

    @app.get("/api/site/support")
    def support(t=Depends(roles("admin","edit","view"))):
        return {"administrators":[m["id"] for m in members() if m["tenant"]==t and m["role"]=="admin"]}

    @app.get("/api/site/connector-health")
    def connection_health(t=Depends(roles("admin"))):
        current=configured(t)
        return {name:r for name,r in connector_health.rows(t).items() if name in current and r["version"]==provider_catalog.digest(current[name])}

    @app.get("/api/site/readiness")
    def site_readiness(t=Depends(roles("admin"))):
        active = [w for w in service.list_colleagues(t) if w.enabled and w.current_version]
        model = next((p for p in profiles.list(t) if p["is_default"]), None)
        model_state = ("tested" if model and model.get("probe") == "tool_call_ok" else "configured"
                       if model or initial_model_name() else "missing")
        return {"model": model_state, "administrators":[m["id"] for m in members() if m["tenant"]==t and m["role"]=="admin"], "chief": any(w.source_template_id == CHIEF for w in active),
                "workers": sum(w.source_template_id != CHIEF for w in active),
                "connectors": len(configured(t)), "channel_bindings": len(channels.list(t))}

    @app.get("/api/site/dispatch")
    def dispatch_status(t=Depends(roles("admin"))):
        return control.status(t)

    @app.put("/api/site/dispatch")
    def change_dispatch(body: DispatchChange, t=Depends(roles("admin")), person=Depends(principal)):
        try:
            return control.configure(t, person["id"], body.revision, body.paused, body.active_limit)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/site/alert-rules")
    def alert_rules(t=Depends(roles("admin"))):
        return {"bindings":binding_rules.rows(t),
                "sources":[m["id"] for m in members() if m["tenant"] == t and m["role"] == "alert"]}

    @app.put("/api/site/alert-rules/{server}/{kind}/{binding}")
    def change_alert_rule(server: str, kind: str, binding: str, body: RuleChange, t=Depends(roles("admin")), person=Depends(principal)):
        rule = body.rule.model_dump() if body.rule else None
        if rule:
            if rule["source"] not in {m["id"] for m in members() if m["tenant"] == t and m["role"] == "alert"}:
                raise HTTPException(422,"请选择本站已登记的告警来源")
            if any(not k.strip() or not v.strip() or len(k)>128 or len(v)>512 for k,v in rule["labels"].items()):
                raise HTTPException(422,"标签名和值须是非空的短文本")
        try:
            binding_rules.update(t,person["id"],server,kind,binding,body.revision,rule,revert=body.revert)
        except KeyError as exc:
            raise HTTPException(404) from exc
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc
        return {"saved":True}

    @app.post("/api/connectors/{name}/discover")
    async def discover_tools(name: str,t=Depends(roles("admin"))):
        if name not in configured(t):
            raise HTTPException(404)
        try:
            return await discover(t,name)
        except Exception as exc:
            raise HTTPException(502,type(exc).__name__) from exc
