"""Persistent per-site admission policy for the durable employee delivery queue."""
from __future__ import annotations

from aidc_swarm.cases.cases import CaseLedger


class DispatchControl:
    def __init__(self, ledger: CaseLedger):
        self.ledger = ledger
        with ledger.transaction() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS dispatch_policy (
                    tenant TEXT PRIMARY KEY, paused INTEGER NOT NULL, active_limit INTEGER NOT NULL,
                    revision INTEGER NOT NULL, changed_by TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS dispatch_admissions (
                    delivery TEXT PRIMARY KEY REFERENCES deliveries(id));
                CREATE INDEX IF NOT EXISTS pending_deliveries ON deliveries(case_id) WHERE terminal IS NULL;
            """)

    @staticmethod
    def _status(db, tenant: str) -> dict:
        policy = db.execute("SELECT paused,active_limit,revision,changed_by FROM dispatch_policy WHERE tenant=?",
                            (tenant,)).fetchone()
        policy = dict(policy) if policy else dict(paused=False, active_limit=0, revision=0, changed_by=None)
        policy["paused"] = bool(policy["paused"])
        counts = db.execute("""
            SELECT COUNT(*) AS total, COUNT(COALESCE(d.request_id,a.delivery)) AS active
            FROM deliveries d JOIN cases c ON c.id=d.case_id
            LEFT JOIN dispatch_admissions a ON a.delivery=d.id
            WHERE c.tenant=? AND d.terminal IS NULL
        """, (tenant,)).fetchone()
        return {**policy, "active": counts["active"], "queued": counts["total"] - counts["active"]}

    def status(self, tenant: str) -> dict:
        with self.ledger.transaction() as db:
            return self._status(db, tenant)

    def configure(self, tenant: str, actor: str, revision: int, paused: bool, active_limit: int) -> dict:
        if active_limit < 0:
            raise ValueError("Concurrency must be non-negative")
        with self.ledger.transaction() as db:
            if self._status(db, tenant)["revision"] != revision:
                raise ValueError("设置已被其他管理员修改，请刷新后再试")
            db.execute("""
                INSERT INTO dispatch_policy VALUES (?,?,?,?,?)
                ON CONFLICT(tenant) DO UPDATE SET paused=excluded.paused,active_limit=excluded.active_limit,
                    revision=excluded.revision,changed_by=excluded.changed_by
            """, (tenant, int(paused), active_limit, revision + 1, actor))
            return self._status(db, tenant)

    def ready(self, *, admit: bool = True) -> list[dict]:
        # Persist admission before calling WorkSwarm. If the process dies between them,
        # the next dispatcher retries the original idempotent message even if the site is now paused.
        with self.ledger.transaction() as db:
            db.execute("""
                WITH pending AS (
                    SELECT d.id,d.rowid AS position,c.tenant, d.kind='assignment_followup' AS priority,
                           (a.delivery IS NOT NULL OR d.request_id IS NOT NULL) AS active
                    FROM deliveries d JOIN cases c ON c.id=d.case_id
                    LEFT JOIN dispatch_admissions a ON a.delivery=d.id WHERE d.terminal IS NULL AND (
                        a.delivery IS NOT NULL OR d.request_id IS NOT NULL OR NOT (
                            d.kind='followup' AND EXISTS(
                                SELECT 1 FROM events e WHERE e.delivery=d.id AND e.kind='followup.queued'
                                AND json_extract(e.payload,'$.source_event.kind')='action.verify')
                            AND (EXISTS(SELECT 1 FROM site_takeovers WHERE case_id=d.case_id)
                                 OR EXISTS(SELECT 1 FROM shift_offers WHERE case_id=d.case_id))
                        )
                    )
                ), ranked AS (
                    SELECT *, SUM(active) OVER (PARTITION BY tenant) AS occupied,
                           ROW_NUMBER() OVER (PARTITION BY tenant,active ORDER BY priority DESC,position) AS rank
                    FROM pending
                )
                INSERT INTO dispatch_admissions(delivery)
                SELECT r.id FROM ranked r LEFT JOIN dispatch_policy p ON p.tenant=r.tenant
                WHERE ? AND r.active=0 AND COALESCE(p.paused,0)=0
                  AND (COALESCE(p.active_limit,0)=0 OR r.rank+r.occupied<=p.active_limit)
            """, (int(admit),))
            return [dict(row) for row in db.execute("""
                SELECT d.*,c.tenant, CASE WHEN c.chief=d.agent THEN c.chief_version ELSE
                       (SELECT json_extract(j.value,'$.version') FROM json_each(c.roster) j WHERE j.key=d.agent)
                       END AS pinned_version FROM deliveries d JOIN cases c ON c.id=d.case_id
                LEFT JOIN dispatch_admissions a ON a.delivery=d.id
                WHERE d.terminal IS NULL AND (a.delivery IS NOT NULL OR d.request_id IS NOT NULL)
                ORDER BY d.rowid
            """)]
