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


def ingest(notification, ledger, tenant, source, open_case):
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
        document = json.dumps(
            {"labels": alert.labels, "annotations": alert.annotations},
            ensure_ascii=False,
            sort_keys=True,
        )
        if len(document) > 15000:
            raise ValueError("单条告警超出工单材料容量")
        if previous:
            case = previous["id"]
        elif alert.status == "resolved":
            result.append({"fingerprint": alert.fingerprint, "status": "no_open_case"})
            continue
        else:
            # Immutable opening text makes concurrent deliveries with varying annotations idempotent.
            case = open_case(
                key,
                f"监控告警 · {title}\n首次触发 {alert.startsAt.isoformat()}\n对象 {json.dumps(alert.labels, ensure_ascii=False, sort_keys=True)}",
                alert.labels,
            )
        if alert.status == "resolved":
            text = f"Alertmanager 已停止报告 {title}。请核对当前业务是否恢复。"
        else:
            text = f"Alertmanager 原始告警材料\n{document}"
        ledger.reply(tenant, case, ledger.key(key, alert.status, text), text)
        result.append({"id": case, "status": alert.status})
    return result
