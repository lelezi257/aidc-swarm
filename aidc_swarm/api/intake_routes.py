from __future__ import annotations
from fastapi import Depends, HTTPException
from aidc_swarm.intake.alerts import Notification, ingest
from aidc_swarm.site.site_scope import match_alert
from aidc_swarm.site import binding_rules, initialization
from aidc_swarm.site.connectors import configured
from aidc_swarm.api.schemas import Input


def register(app, *, admission, case_access, intake, ledger, members, principal, roles):

    def create_alert(tenant, transaction, key, text, source, material):
        labels = material["labels"]
        matches = match_alert(configured(tenant), source, labels)
        return intake(tenant, "alert", Input(key=key, text=text), None,
                      severity=labels.get("severity", "unspecified"), transaction=transaction,
                      alert_snapshot={"source": source, "bindings": matches, "alert": material})["id"]

    @app.get("/api/site/alert-admissions")
    def alert_admissions(t=Depends(roles("admin", "edit"))):
        return admission.recent(t)

    @app.post("/api/site/alert-admissions/{key}/promote")
    def promote_alert(key: str, t=Depends(roles("admin", "edit")), person=Depends(principal)):
        template = initialization.policy(t)
        if not template:
            raise HTTPException(409, "请先配置告警入口")
        sources = {p["id"] for p in members() if p["tenant"] == t and p["role"] == "alert"}
        try:
            case = admission.promote(t, key, person["id"], template["ingress"], sources,
                                     lambda *args: create_alert(t, *args))
            return {"id": case}
        except KeyError as exc:
            raise HTTPException(404, "找不到告警观察记录") from exc
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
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
    def alert(body: Input, t=Depends(roles("alert")), person=Depends(principal)):
        template = initialization.policy(t)
        if not template:
            return intake(t, "alert", body, None)
        ingress = template["ingress"]
        source = person["id"]
        if not ingress["enabled"] or ingress["source"] not in {"", source}:
            raise HTTPException(403, "此告警入口或来源未启用")
        return admission.offer(t, ledger.key("generic-alert", source, body.key), source, body.text,
                               {"labels": {"event_kind": "generic"}, "annotations": {}},
                               ingress, template["revision"], lambda *args: create_alert(t, *args))

    @app.post("/api/alerts/alertmanager")
    def alertmanager(body: Notification, person=Depends(principal), t=Depends(roles("alert"))):
        template = initialization.policy(t)
        if template:
            ingress = template["ingress"]
            if not ingress["enabled"] or ingress["source"] not in {"", person["id"]}:
                raise HTTPException(403, "此告警入口或来源未启用")

        source = person["id"]
        opener = lambda *args: create_alert(t, *args)
        offer = None
        if template:
            def offer(key, text, material):
                return admission.offer(t, key, source, text, material, template["ingress"],
                                       template["revision"], opener)
        try:
            receipts = ingest(body, ledger, t, source,
                              lambda key, text, labels, material: opener(None, key, text, source, material),
                              offer=offer, resolve=lambda key: admission.resolve(t, key))
            initialization.record_alert(binding_rules.database(), t, source, receipts)
            return {"alerts": receipts}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
