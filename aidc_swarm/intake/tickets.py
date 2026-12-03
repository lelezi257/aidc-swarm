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

    def link(self, tenant, source, external_id, case):
        with self.ledger.transaction() as db:
            row = db.execute("SELECT case_id FROM external_tickets WHERE tenant=? AND source=? AND external_id=?",
                             (tenant, source, external_id)).fetchone()
            if row and row["case_id"] != case:
                raise ValueError("外部工单已连接到另一张工单")
            db.execute("INSERT OR IGNORE INTO external_tickets(tenant,source,external_id,case_id) VALUES(?,?,?,?)",
                       (tenant, source, external_id, case))

    def by_case(self, tenant, case):
        with self.ledger.transaction() as db:
            row = db.execute("SELECT external_id,source,sent_seq,last_error FROM external_tickets WHERE tenant=? AND case_id=?",
                             (tenant, case)).fetchone()
        return dict(row) if row else None

    def get(self, tenant, source, external_id):
        with self.ledger.transaction() as db:
            row = db.execute("SELECT case_id FROM external_tickets WHERE tenant=? AND source=? AND external_id=?",
                             (tenant, source, external_id)).fetchone()
        return row["case_id"] if row else None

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
