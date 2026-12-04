"""Persist admission decisions by alert lifetime, independently of case execution."""
from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any

from aidc_swarm.cases.cases import CaseLedger


class AlertAdmission:
    def __init__(self, ledger: CaseLedger):
        self.ledger = ledger
        with ledger.transaction() as db:
            db.execute("""
                CREATE TABLE IF NOT EXISTS alert_admissions (
                    tenant TEXT NOT NULL, id TEXT NOT NULL, source TEXT NOT NULL,
                    title TEXT NOT NULL, material TEXT NOT NULL, mode TEXT NOT NULL,
                    revision INTEGER NOT NULL, rule TEXT, reason TEXT NOT NULL,
                    case_id TEXT REFERENCES cases(id), promoted_by TEXT,
                    resolved INTEGER NOT NULL DEFAULT 0, created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                    PRIMARY KEY (tenant,id))
            """)

    def offer(self, tenant: str, key: str, source: str, text: str, material: dict,
              ingress: dict, revision: int, open_case: Callable[..., str]) -> dict:
        with self.ledger.transaction() as db:
            # The second lookup closes the gap between the Alertmanager lookup and this transaction.
            case = db.execute("SELECT id FROM cases WHERE tenant=? AND origin='alert' AND intake_key=?",
                              (tenant, key)).fetchone()
            if case:
                return {"id": case["id"], "status": "firing"}
            previous = self.lookup(db, tenant, key)
            if previous:
                return {"observation": key, "status": "resolved" if previous["resolved"] else previous["mode"]}
            mode = ingress["admission"]
            if mode == "off":
                return {"status": "off"}
            matched = next((r["name"] for r in ingress["rules"]
                            if all(material["labels"].get(k) == v for k, v in r["labels"].items())), None)
            decision = mode if mode == "observe" or matched is not None else "unmatched"
            case_id = open_case(db, key, text, source, material) if decision == "auto" else None
            reason = f"命中接单规则「{matched}」" if matched is not None else "没有匹配的接单规则"
            db.execute("""
                INSERT INTO alert_admissions
                    (tenant,id,source,title,material,mode,revision,rule,reason,case_id)
                VALUES(?,?,?,?,?,?,?,?,?,?)
            """, (tenant, key, source, text, json.dumps(material, ensure_ascii=False),
                  decision, revision, matched, reason, case_id))
            if case_id:
                self.record_case(db, case_id, key, source, decision, revision, matched, reason)
                return {"id": case_id, "status": "firing"}
            return {"observation": key, "status": decision}

    @staticmethod
    def lookup(db, tenant: str, key: str):
        return db.execute("SELECT * FROM alert_admissions WHERE tenant=? AND id=?", (tenant, key)).fetchone()

    def resolve(self, tenant: str, key: str) -> bool:
        with self.ledger.transaction() as db:
            return bool(db.execute("UPDATE alert_admissions SET resolved=1 WHERE tenant=? AND id=?",
                                   (tenant, key)).rowcount)

    def recent(self, tenant: str) -> list[dict[str, Any]]:
        with self.ledger.transaction(write=False) as db:
            return [dict(row) for row in db.execute("""
                SELECT id,source,substr(title,1,instr(title||char(10),char(10))-1) AS title,
                       mode,revision,rule,reason,case_id,promoted_by,resolved,created_at
                FROM alert_admissions WHERE tenant=? ORDER BY rowid DESC LIMIT 50
            """, (tenant,))]

    def promote(self, tenant: str, key: str, actor: str, ingress: dict, active_sources: set[str],
                open_case: Callable[..., str]) -> str:
        with self.ledger.transaction() as db:
            row = self.lookup(db, tenant, key)
            if not row:
                raise KeyError(key)
            if row["case_id"]:
                return row["case_id"]
            if row["resolved"] or not ingress["enabled"] or ingress["admission"] == "off":
                raise ValueError("这条告警已解除或接单已关闭")
            if row["source"] not in active_sources or ingress["source"] not in {"", row["source"]}:
                raise PermissionError("该告警来源已失去本站授权")
            case = open_case(db, key, row["title"], row["source"], json.loads(row["material"]))
            db.execute("UPDATE alert_admissions SET case_id=?,promoted_by=? WHERE tenant=? AND id=?",
                       (case, actor, tenant, key))
            self.record_case(db, case, key, row["source"], "manual", row["revision"], row["rule"],
                             row["reason"], actor)
            return case

    def record_case(self, db, case, key, source, decision, revision, rule, reason, actor=None):
        self.ledger.event(db, case, self.ledger.key(case, "intake"), "alert.admitted", {
            "event_id": key, "source": source, "decision": decision, "revision": revision,
            "rule": rule, "reason": reason, "actor": actor,
        })
