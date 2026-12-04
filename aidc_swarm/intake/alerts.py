"""Map Alertmanager notifications to incident lifetimes across retries and grouping changes."""

import json
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class Alert(BaseModel):
    status: Literal["firing", "resolved"]
    fingerprint: str = Field(min_length=1, max_length=128)
    startsAt: datetime
    labels: dict[str, str] = Field(max_length=128)
    annotations: dict[str, str] = Field(default_factory=dict, max_length=128)


class Notification(BaseModel):
    version: Literal["4"]
    alerts: list[Alert] = Field(min_length=1, max_length=256)


def ingest(notification, ledger, tenant, source, open_case, *, offer=None, resolve=None):
    result = []
    for alert in notification.alerts:
        key = ledger.key(
            "alertmanager", source, alert.fingerprint, alert.startsAt.isoformat()
        )
        # A changed annotation or group must not turn a redelivery into another incident.
        with ledger.transaction() as db:
            previous = db.execute(
                "SELECT id FROM cases WHERE tenant=? AND origin='alert' AND intake_key=?",
                (tenant, key),
            ).fetchone()
        title = alert.labels.get("alertname", alert.fingerprint)
        material = {"labels": alert.labels, "annotations": alert.annotations}
        document = json.dumps(
            material,
            ensure_ascii=False,
            sort_keys=True,
        )
        if len(document) > 15000:
            raise ValueError("单条告警超出工单材料容量")
        if previous:
            case = previous["id"]
        elif alert.status == "resolved":
            observed = resolve(key) if resolve else False
            result.append({"fingerprint": alert.fingerprint, "status": "resolved" if observed else "no_open_case"})
            continue
        else:
            text = (f"监控告警 · {title}\n首次触发 {alert.startsAt.isoformat()}\n"
                    f"对象 {json.dumps(alert.labels, ensure_ascii=False, sort_keys=True)}")
            if offer:
                result.append(offer(key, text, material))
                continue
            case = open_case(key, text, alert.labels, material)
        def deliver(text: str):
            event_id = ledger.key(key, alert.status, text)
            ledger.reply(tenant, case, event_id, text, source_event={
                "kind": "alertmanager." + alert.status, "source": source, "id": event_id,
                "lifetime": key, "fingerprint": alert.fingerprint, "starts_at": alert.startsAt.isoformat(),
                "object": alert.labels.get("resource", title),
            })

        if alert.status == "resolved":
            if resolve:
                resolve(key)
            text = f"Alertmanager 已停止报告 {title}。请核对当前业务是否恢复。"
            deliver(text)
        elif previous:
            # The first material is included in the opening delivery. Subsequent changes still reach the chief.
            with ledger.transaction() as db:
                matched = db.execute("SELECT payload FROM events WHERE case_id=? AND kind='site.matched' "
                                     "ORDER BY seq LIMIT 1", (case,)).fetchone()
            original = json.loads(matched["payload"]).get("alert") if matched else None
            if material != original:
                text = f"Alertmanager 原始告警材料\n{document}"
                deliver(text)
        result.append({"id": case, "status": alert.status})
    return result
