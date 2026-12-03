from __future__ import annotations
from fastapi import Depends, FastAPI, HTTPException, Request
from aidc_swarm.intake.alerts import Notification, ingest
from aidc_swarm.site.site_scope import match_alert
from aidc_swarm.site import binding_rules, initialization
from aidc_swarm.site.connectors import configured, discover, discover_config
from aidc_swarm.api.schemas import Input


def register(app, *, case_access, intake, ledger, principal, roles):
    @app.post("/api/cases")
    def open_case(body: Input,t=Depends(roles("admin","edit")),person=Depends(principal)):
        return intake(t,"web",Input(key=ledger.key(person["id"],body.key),text=body.text),person["id"])

    @app.get("/api/cases/{case_id}/related")
    def related_cases(case_id: str, person=Depends(principal)):
        tenant = case_access(person, case_id)
        return ledger.related(tenant, case_id, person["id"], person["role"] == "admin")

    @app.post("/api/cases/{case_id}/related")
    def open_related(case_id: str, body: Input, person=Depends(principal)):
        tenant = case_access(person, case_id, edit=True)
        scoped = Input(key=ledger.key("related", case_id, person["id"], body.key), text=body.text)
        return intake(tenant, "web", scoped, person["id"], parent=case_id)

    @app.post("/api/alerts")
    def alert(body: Input,t=Depends(roles("alert"))):
        return intake(t,"alert",body,None)

    @app.post("/api/alerts/alertmanager")
    def alertmanager(body: Notification, person=Depends(principal), t=Depends(roles("alert"))):
        template = initialization.policy(t)
        if template:
            ingress = template["ingress"]
            if not ingress["enabled"] or ingress["source"] not in {"", person["id"]}:
                raise HTTPException(403, "此告警入口或来源未启用")

        def create(key, text, labels, material):
            matches = match_alert(configured(t), person["id"], labels)
            return intake(t, "alert", Input(key=key, text=text), None, severity=labels.get("severity","unspecified"), alert_snapshot={"source": person["id"], "bindings": matches, "alert": material})["id"]
        try:
            receipts = ingest(body, ledger, t, person["id"], create)
            initialization.record_alert(binding_rules.database(), t, person["id"], receipts)
            return {"alerts": receipts}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
