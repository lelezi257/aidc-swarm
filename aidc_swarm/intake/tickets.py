"""Bridge an authenticated issue source and an idempotent external status receiver."""
from __future__ import annotations

import json
import os
import time
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from aidc_swarm.config import deployment_path

STATUS = {"intake.queued": "investigating", "approval.requested": "awaiting_approval",
          "action.proposed": "awaiting_approval", "action.unknown": "checking_result",
          "action.executed": "verifying", "host.ended": "progress", "case.closed": "closed"}


def routes():
    path = deployment_path("ticket_routes")
    return json.loads(Path(path).read_text()) if path else {}


class TicketBridge:
    def __init__(self, ledger):
        self.ledger = ledger
        with ledger.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS external_tickets (
                tenant TEXT, source TEXT, external_id TEXT, case_id TEXT, sent_seq INTEGER NOT NULL DEFAULT 0,
                retry_after REAL NOT NULL DEFAULT 0, last_error TEXT,
                PRIMARY KEY(tenant,source,external_id), UNIQUE(case_id))""")

            columns = {row["name"] for row in db.execute("PRAGMA table_info(external_tickets)")}
            if "assignment" not in columns:
                db.execute("ALTER TABLE external_tickets ADD COLUMN assignment TEXT REFERENCES deliveries(id)")
            db.execute("""CREATE TABLE IF NOT EXISTS external_ticket_messages (
                id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, response TEXT NOT NULL)""")

    def link(self, tenant: str, source: str, external_id: str, case: str, assignment: str | None = None):
        with self.ledger.transaction() as db:
            if not db.execute("SELECT 1 FROM cases WHERE tenant=? AND id=?", (tenant, case)).fetchone():
                raise KeyError("找不到本站工单")
            row = db.execute("SELECT case_id,assignment FROM external_tickets "
                             "WHERE tenant=? AND source=? AND external_id=?", (tenant, source, external_id)).fetchone()
            if row and row["case_id"] != case:
                raise ValueError("外部工单已连接到另一张工单")
            if assignment is not None:
                self.ledger.require_open(db, case)
                if not db.execute("SELECT 1 FROM deliveries WHERE case_id=? AND id=? AND kind='delegation'",
                                  (case, assignment)).fetchone():
                    raise KeyError("找不到本案委派")
                if row and row["assignment"] and row["assignment"] != assignment:
                    raise ValueError("外部对话已经连接到原委派")
            other = db.execute("SELECT source,external_id FROM external_tickets WHERE case_id=?", (case,)).fetchone()
            if other and (other["source"], other["external_id"]) != (source, external_id):
                raise ValueError("本案已有外部工单连接")
            if not row:
                db.execute("INSERT INTO external_tickets(tenant,source,external_id,case_id,assignment) VALUES(?,?,?,?,?)",
                           (tenant, source, external_id, case, assignment))
            elif assignment and not row["assignment"]:
                db.execute("UPDATE external_tickets SET assignment=? WHERE case_id=?", (assignment, case))
            if assignment and (not row or not row["assignment"]):
                self.ledger.event(db, case, assignment, "ticket.bound",
                                  {"source": source, "object": external_id, "assignment": assignment})

    def by_case(self, tenant: str, case: str) -> dict | None:
        with self.ledger.transaction(write=False) as db:
            row = db.execute("SELECT external_id,source,assignment,sent_seq,last_error FROM external_tickets "
                             "WHERE tenant=? AND case_id=?", (tenant, case)).fetchone()
            return dict(row) if row else None

    def get(self, tenant: str, source: str, external_id: str) -> str | None:
        with self.ledger.transaction(write=False) as db:
            row = db.execute("SELECT case_id FROM external_tickets WHERE tenant=? AND source=? AND external_id=?",
                             (tenant, source, external_id)).fetchone()
            return row["case_id"] if row else None

    def receive_message(self, tenant: str, source: str, external_id: str, message_id: str,
                        text: str, external_actor: str | None, member: dict | None) -> dict:
        with self.ledger.transaction() as db:
            row = db.execute("SELECT case_id,assignment FROM external_tickets "
                             "WHERE tenant=? AND source=? AND external_id=?", (tenant, source, external_id)).fetchone()
            if not row:
                raise KeyError("找不到来源工单")
            case, assignment = row["case_id"], row["assignment"]
            key = self.ledger.key(tenant, source, external_id, message_id)
            fingerprint = self.ledger.key(external_actor or "", text)
            prior = db.execute("SELECT fingerprint,response FROM external_ticket_messages WHERE id=?", (key,)).fetchone()
            if prior:
                if prior["fingerprint"] != fingerprint:
                    raise ValueError("外部消息编号对应的内容已改变")
                return json.loads(prior["response"])

            event = {"kind": "ticket.updated", "source": source, "id": message_id, "object": external_id}
            sender = member["id"] if member else None
            admin = bool(member and member["role"] == "admin")
            editor = admin or bool(member and member["role"] == "edit" and db.execute(
                "SELECT 1 FROM members WHERE case_id=? AND principal=? AND level IN ('owner','edit')",
                (case, sender)).fetchone())
            closed = self.ledger.closure(db, case) is not None
            if editor and assignment and not closed:
                delivery = self.ledger.assignment_followup(tenant, case, assignment, key, text, sender,
                                                           site_admin=admin, source_event=event, transaction=db)
                response = {"id": case, "assignment": assignment, "delivery": delivery, "route": "assignment"}
            elif editor:
                delivery = self.ledger.reply(tenant, case, key, text, sender, source_event=event, transaction=db)
                response = {"id": case, "delivery": delivery, "route": "archive" if closed else "chief"}
            else:
                seq = self.ledger.event(db, case, self.ledger.key(case, "intake"), "ticket.evidence",
                                        {"source_event": event, "external_actor": external_actor, "text": text})
                response = {"id": case, "receipt_seq": seq, "route": "evidence"}
            db.execute("INSERT INTO external_ticket_messages VALUES(?,?,?)",
                       (key, fingerprint, json.dumps(response)))
            return response

    def pending(self):
        with self.ledger.transaction() as db:
            return [dict(row) for row in db.execute("""
                SELECT t.*,e.seq,e.kind,e.at FROM external_tickets t JOIN events e
                ON e.case_id=t.case_id AND e.seq=(SELECT MIN(n.seq) FROM events n WHERE n.case_id=t.case_id
                AND n.seq>t.sent_seq AND NOT EXISTS (SELECT 1 FROM events ended WHERE ended.case_id=n.case_id
                    AND ended.kind='case.closed' AND ended.seq<n.seq) AND n.kind IN ('intake.queued','approval.requested','action.proposed',
                    'action.unknown','action.executed','host.ended','case.closed'))
                WHERE t.retry_after<=? ORDER BY e.seq LIMIT 20
            """, (time.time(),))]

    async def flush(self):
        target_map = routes()
        for row in self.pending():
            route = target_map.get(row["tenant"], {}).get(row["source"], {})
            error = None
            try:
                url = urlsplit(route.get("url", ""))
                if (url.scheme != "https" and not (url.scheme == "http" and url.hostname in {"localhost","127.0.0.1"})) \
                        or not url.hostname or url.username or url.password:
                    raise ValueError("receiver unavailable")
                reference = route.get("credential_env", "")
                credential = os.environ.get(reference) if reference else None
                if reference and not credential:
                    raise ValueError("receiver credential unavailable")
                delivery = self.ledger.key(row["case_id"], str(row["seq"]))
                headers = {"Idempotency-Key": delivery}
                if credential:
                    headers["Authorization"] = "Bearer " + credential
                async with httpx.AsyncClient(timeout=4, follow_redirects=False, trust_env=False) as client:
                    reply = await client.post(url.geturl(), headers=headers, json={
                        "external_id": row["external_id"], "case": row["case_id"], "event": row["kind"],
                        "phase": STATUS[row["kind"]], "at": row["at"], "event_id": delivery,
                    })
                    reply.raise_for_status()
            except (ValueError, httpx.HTTPError) as exc:
                error = type(exc).__name__
            with self.ledger.transaction() as db:
                db.execute("UPDATE external_tickets SET sent_seq=?,retry_after=?,last_error=? "
                           "WHERE tenant=? AND source=? AND external_id=? AND sent_seq=?",
                           (row["sent_seq"] if error else row["seq"], time.time()+30 if error else 0, error,
                            row["tenant"], row["source"], row["external_id"], row["sent_seq"]))
