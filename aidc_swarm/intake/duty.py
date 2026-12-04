"""Persist on-call windows and incident pages, independently of the agent runtime."""
from __future__ import annotations

import json
from aidc_swarm.config import deployment_path
import os
import time
from pathlib import Path
from uuid import uuid4

import httpx
from pydantic import AwareDatetime, BaseModel, Field, model_validator


class Fallback(BaseModel):
    primary: str = Field(min_length=1, max_length=150)
    backup: str = Field(min_length=1, max_length=150)
    timeout_minutes: int = Field(ge=1, le=1440)


class Shift(BaseModel):
    starts: AwareDatetime
    ends: AwareDatetime
    primary: str = Field(min_length=1, max_length=150)
    backup: str = Field(min_length=1, max_length=150)
    severity: str = Field(default="*", min_length=1, max_length=80)
    timeout_minutes: int = Field(ge=1, le=1440)

    @model_validator(mode="after")
    def valid(self):
        if self.ends <= self.starts or self.primary == self.backup:
            raise ValueError("Specify a positive shift window and two distinct members")
        return self


class Duty:
    def __init__(self, ledger):
        self.ledger = ledger
        with ledger.transaction() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS duty_fallbacks(
                    tenant TEXT PRIMARY KEY, primary_member TEXT NOT NULL, backup TEXT NOT NULL, timeout INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS duty_shifts(
                    id TEXT PRIMARY KEY, tenant TEXT NOT NULL, starts INTEGER NOT NULL,
                    ends INTEGER NOT NULL, primary_member TEXT NOT NULL, backup TEXT NOT NULL,
                    severity TEXT NOT NULL, timeout INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS duty_wecom(notice TEXT PRIMARY KEY,account TEXT NOT NULL,gateway TEXT);
                CREATE TABLE IF NOT EXISTS cancelled_shifts(id TEXT PRIMARY KEY,actor TEXT NOT NULL,at INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS duty_pages(
                    case_id TEXT PRIMARY KEY REFERENCES cases(id), shift_id TEXT NOT NULL,
                    deadline INTEGER NOT NULL, escalated INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS duty_observations(case_id TEXT PRIMARY KEY REFERENCES cases(id),
                    deadline INTEGER NOT NULL, due INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS duty_notices(
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id),
                    member TEXT NOT NULL, phase TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'queued',
                    created INTEGER NOT NULL, UNIQUE(case_id,phase));
                CREATE INDEX IF NOT EXISTS due_pages ON duty_pages(escalated,deadline);
            """)

            if "fallback_backup" not in {r[1] for r in db.execute("PRAGMA table_info(duty_pages)")}:
                db.execute("ALTER TABLE duty_pages ADD COLUMN fallback_backup TEXT")

    def set_fallback(self, tenant: str, policy: Fallback, members) -> None:
        if (policy.primary == policy.backup or
                not all(self._active(members, tenant, name) for name in (policy.primary, policy.backup))):
            raise ValueError("请选择本站两位不同的可协作成员")
        with self.ledger.transaction() as db:
            db.execute("INSERT INTO duty_fallbacks VALUES(?,?,?,?) ON CONFLICT(tenant) DO UPDATE SET "
                       "primary_member=excluded.primary_member,backup=excluded.backup,timeout=excluded.timeout",
                       (tenant, policy.primary, policy.backup, policy.timeout_minutes * 60))

    def fallback(self, db, tenant: str, members) -> dict:
        policy = db.execute("SELECT * FROM duty_fallbacks WHERE tenant=?", (tenant,)).fetchone()
        admins = sorted(m["id"] for m in members if m["tenant"] == tenant and m["role"] == "admin")
        assigned = [name for name in (policy["primary_member"], policy["backup"])
                    if self._active(members, tenant, name)] if policy else []
        recipients = list(dict.fromkeys(assigned + admins))
        return {"primary": next(iter(recipients), None), "backup": next(iter(recipients[1:]), None),
                "timeout_minutes": policy["timeout"] // 60 if policy else 10, "configured": bool(policy)}

    def schedule(self, tenant, shift, members, *, ensure=False):
        allowed = {m["id"] for m in members if m["tenant"] == tenant and m["role"] in ("admin","edit")}
        if not {shift.primary,shift.backup} <= allowed:
            raise ValueError("主班和升级接收人必须是本站可协作成员")
        starts, ends = int(shift.starts.timestamp()), int(shift.ends.timestamp())
        if ends <= starts:
            raise ValueError("班次时间至少相差一秒")
        severity = shift.severity.strip().lower()
        if not severity:
            raise ValueError("须指定告警等级或 *")
        with self.ledger.transaction() as db:
            if ensure:
                row = db.execute("SELECT id FROM duty_shifts WHERE tenant=? AND starts=? AND ends=? AND severity=? "
                                 "AND primary_member=? AND backup=? AND timeout=? "
                                 "AND id NOT IN (SELECT id FROM cancelled_shifts)",
                                 (tenant, starts, ends, severity, shift.primary, shift.backup, shift.timeout_minutes * 60)).fetchone()
                if row:
                    return row["id"]
            conflict = db.execute("SELECT 1 FROM duty_shifts WHERE tenant=? AND starts<? AND ends>? "
                                  "AND severity=? AND id NOT IN (SELECT id FROM cancelled_shifts)", (tenant,ends,starts,severity)).fetchone()
            if conflict:
                raise ValueError("该告警等级已有重叠班次")
            key = uuid4().hex
            db.execute("INSERT INTO duty_shifts VALUES(?,?,?,?,?,?,?,?)",
                       (key,tenant,starts,ends,shift.primary,shift.backup,severity,shift.timeout_minutes*60))
            return key

    def ensure_shift(self, tenant, shift, members):
        return self.schedule(tenant, shift, members, ensure=True)

    def cancel(self, tenant, shift, actor):
        with self.ledger.transaction() as db:
            if not db.execute("SELECT 1 FROM duty_shifts WHERE tenant=? AND id=?",(tenant,shift)).fetchone():
                raise KeyError("无此排班")
            db.execute("INSERT OR IGNORE INTO cancelled_shifts VALUES(?,?,?)",(shift,actor,int(time.time())))

    def shifts(self, tenant):
        with self.ledger.transaction() as db:
            return [dict(r) for r in db.execute("SELECT s.*,EXISTS(SELECT 1 FROM cancelled_shifts c WHERE c.id=s.id) AS cancelled FROM duty_shifts s WHERE tenant=? ORDER BY starts DESC",(tenant,))]

    def _event(self, db, case, kind, payload):
        self.ledger.event(db,case,self.ledger.key(case,"intake"),kind,payload)

    def _page(self, db, case, member, phase, now):
        notice = self.ledger.key(case,phase)
        db.execute("INSERT INTO duty_notices(id,case_id,member,phase,created) VALUES(?,?,?,?,?)",
                   (notice,case,member,phase,now))
        db.execute("INSERT OR IGNORE INTO members VALUES(?,?,'edit')",(case,member))
        self._event(db,case,"duty."+phase,{"recipient":member,"notice":notice})

    def opened(self, db, tenant, case, severity, members, now=None):
        now = int(time.time()) if now is None else now
        row = db.execute("SELECT * FROM duty_shifts WHERE tenant=? AND starts<=? AND ends>? "
                         "AND id NOT IN (SELECT id FROM cancelled_shifts) AND severity IN ('*',?) ORDER BY (severity='*') LIMIT 1",
                         (tenant,now,now,severity.lower())).fetchone()
        if not row:
            policy = self.fallback(db, tenant, members)
            self._event(db, case, "duty.unstaffed", {"severity": severity, "recipient": policy["primary"]})
            if policy["primary"]:
                db.execute("INSERT INTO duty_pages(case_id,shift_id,deadline,fallback_backup) VALUES(?,?,?,?)",
                           (case, "", now + policy["timeout_minutes"] * 60, policy["backup"]))
                self._page(db, case, policy["primary"], "fallback", now)
            return
        db.execute("INSERT INTO duty_pages(case_id,shift_id,deadline) VALUES(?,?,?)",(case,row["id"],now+row["timeout"]))
        if self._active(members,tenant,row["primary_member"]):
            self._page(db,case,row["primary_member"],"paged",now)
        else:
            self._event(db,case,"duty.unavailable",{"recipient":row["primary_member"]})

    @staticmethod
    def _active(members, tenant, member):
        return any(m["tenant"]==tenant and m["id"]==member and m["role"] in ("admin","edit") for m in members)

    def advance(self, members, now=None):
        now = int(time.time()) if now is None else now
        with self.ledger.transaction() as db:
            observed=db.execute("SELECT case_id FROM duty_observations WHERE due=0 AND deadline<=? LIMIT 64",(now,)).fetchall()
            for item in observed:
                case=item["case_id"]
                db.execute("UPDATE duty_observations SET due=1 WHERE case_id=?",(case,))
                if not self.ledger.closure(db,case):
                    self._event(db,case,"observation.due",{"time":now})
            rows = db.execute("SELECT p.case_id,c.tenant,COALESCE(p.fallback_backup,s.backup) AS backup FROM duty_pages p JOIN cases c ON c.id=p.case_id LEFT JOIN duty_shifts s "
                              "ON s.id=p.shift_id WHERE p.escalated=0 AND p.deadline<=? LIMIT 64",(now,)).fetchall()
            for row in rows:
                case = row["case_id"]
                db.execute("UPDATE duty_pages SET escalated=1 WHERE case_id=?",(case,))
                if self.ledger.closure(db,case) or db.execute("SELECT 1 FROM members WHERE case_id=? AND level='owner'",(case,)).fetchone():
                    continue
                if self._active(members,row["tenant"],row["backup"]):
                    self._page(db,case,row["backup"],"escalated",now)
                else:
                    self._event(db,case,"duty.unavailable",{"recipient":row["backup"]})

    def queue_operator_questions(self, members, now=None):
        now = int(time.time()) if now is None else now
        with self.ledger.transaction() as db:
            rows = db.execute("""
                SELECT w.case_id,w.seq,w.deadline,c.tenant,
                    (SELECT principal FROM members WHERE case_id=w.case_id AND level='owner') AS owner,
                    COALESCE(p.fallback_backup,s.backup,f.backup) AS backup,
                    (SELECT json_extract(e.payload,'$.recipient') FROM events e WHERE e.case_id=w.case_id
                     AND e.kind IN ('duty.paged','duty.fallback','duty.escalated') ORDER BY e.seq DESC LIMIT 1) AS current_duty
                FROM case_attention w JOIN cases c ON c.id=w.case_id
                LEFT JOIN duty_pages p ON p.case_id=w.case_id
                LEFT JOIN duty_shifts s ON s.id=p.shift_id
                LEFT JOIN duty_fallbacks f ON f.tenant=c.tenant
                WHERE w.answered_by IS NULL
                  AND NOT EXISTS(SELECT 1 FROM events e WHERE e.case_id=w.case_id AND e.kind='case.closed')
                ORDER BY w.seq DESC
            """)
            for row in rows:
                primary = row["owner"] or row["current_duty"]
                targets = [(primary, "question-")]
                if row["deadline"] <= now and row["backup"] != primary:
                    targets.append((row["backup"], "question-escalated-"))
                for member, phase in targets:
                    permission = db.execute("SELECT level FROM members WHERE case_id=? AND principal=?",
                                            (row["case_id"], member)).fetchone()
                    if (not member or not permission or permission["level"] not in {"edit","owner"}
                            or not self._active(members, row["tenant"], member)):
                        continue
                    # A handoff can introduce a new owner for the same outstanding question.
                    seq = str(row["seq"])
                    notice = self.ledger.key(row["case_id"], phase + seq, member)
                    inserted = db.execute("""
                        INSERT OR IGNORE INTO duty_notices(id,case_id,member,phase,created)
                        VALUES(?,?,?,?,?)
                    """, (notice, row["case_id"], member, phase + seq + ":" + member, now)).rowcount
                    if inserted:
                        self._event(db, row["case_id"], "duty.question", {
                            "recipient": member, "notice": notice, "attention": row["seq"],
                            "deadline": row["deadline"], "escalated": phase != "question-",
                        })

    @staticmethod
    def valid_notice(db, row):
        case = row["case_id"]
        if row["phase"].startswith("question-"):
            seq = row["phase"].split(":")[0].rsplit("-", 1)[1]
            question = db.execute("SELECT 1 FROM case_attention WHERE case_id=? AND seq=? AND answered_by IS NULL",
                                  (case, seq)).fetchone()
            if not question:
                return False
            if row["phase"].startswith("question-escalated-"):
                return True
            owner = db.execute("SELECT principal FROM members WHERE case_id=? AND level='owner'", (case,)).fetchone()
            return not owner or owner["principal"] == row["member"]
        return not db.execute("SELECT 1 FROM members WHERE case_id=? AND level='owner'", (case,)).fetchone()

    def inbox(self, tenant, member):
        with self.ledger.transaction() as db:
            return [dict(r) for r in db.execute("""
                SELECT n.id,n.case_id,n.phase,n.state,n.created,COALESCE(w.deadline,p.deadline) AS deadline
                FROM duty_notices n JOIN cases c ON c.id=n.case_id LEFT JOIN duty_pages p ON p.case_id=c.id
                LEFT JOIN case_attention w ON w.case_id=n.case_id AND n.phase LIKE 'question-%'
                   AND w.seq=CAST(substr(n.phase, CASE WHEN n.phase LIKE 'question-escalated-%' THEN 20 ELSE 10 END) AS INTEGER)
                JOIN members m ON m.case_id=c.id AND m.principal=n.member
                WHERE c.tenant=? AND n.member=? ORDER BY n.created DESC LIMIT 100""",(tenant,member))]

    def recover(self):
        with self.ledger.transaction() as db:
            for row in db.execute("SELECT * FROM duty_notices WHERE state='sending'").fetchall():
                self._record(db,row,"unknown")

    def _record(self, db, notice, state):
        db.execute("UPDATE duty_notices SET state=? WHERE id=?",(state,notice["id"]))
        self._event(db,notice["case_id"],"duty.transport",{"recipient":notice["member"],"state":state,"notice":notice["id"]})

    async def send_one(self, members, routes, *, inbox_only=lambda tenant: False):
        with self.ledger.transaction() as db:
            row=db.execute("SELECT n.*,c.tenant FROM duty_notices n JOIN cases c ON c.id=n.case_id "
                           "WHERE state='queued' ORDER BY created LIMIT 1").fetchone()
            if not row:
                return
            case,member=row["case_id"],row["member"]
            if (not self._active(members,row["tenant"],member) or self.ledger.closure(db,case)
                    or not db.execute("SELECT 1 FROM members WHERE case_id=? AND principal=?",(case,member)).fetchone()
                    or not self.valid_notice(db, row)):
                self._record(db,row,"cancelled")
                return
            if inbox_only(row["tenant"]):
                self._record(db,row,"inbox_only")
                return
            target=routes.get(row["tenant"],{}).get(member)
            if not target:
                # Some installations run only the scheduler and have no message gateway.
                table=db.execute("SELECT 1 FROM sqlite_master WHERE name='im_bindings'").fetchone()
                accounts=(db.execute("SELECT account FROM im_bindings WHERE tenant=? AND channel='wecom' AND member=?",
                                     (row["tenant"],member)).fetchall() if table else [])
                if len(accounts)==1:
                    db.execute("INSERT INTO duty_wecom(notice,account) VALUES(?,?)",(row["id"],accounts[0][0]))
                    self._record(db,row,"awaiting_wecom")
                else:
                    self._record(db,row,"inbox_only")
                return
            self._record(db,row,"sending")
        # The destination is provisioned by the site operator. No case text or credentials in payload.
        try:
            async with httpx.AsyncClient(timeout=5,trust_env=False) as client:
                response=await client.post(target,json={"case":case,"recipient":member,"phase":row["phase"],"notice":row["id"]},
                                           headers={"Idempotency-Key":row["id"]})
            state="submitted" if response.is_success else "failed"
        except httpx.HTTPError:
            state="unknown"
        with self.ledger.transaction() as db:
            self._record(db,row,state)

    def claim_wecom(self,tenant,gateway,members):
        with self.ledger.transaction() as db:
            row=db.execute("""SELECT n.*,w.account FROM duty_notices n JOIN duty_wecom w ON w.notice=n.id
                JOIN cases c ON c.id=n.case_id WHERE c.tenant=? AND n.state='awaiting_wecom' ORDER BY created LIMIT 1""",(tenant,)).fetchone()
            if not row:
                return None
            linked=db.execute("SELECT 1 FROM im_bindings WHERE tenant=? AND channel='wecom' AND account=? AND member=?",
                              (tenant,row["account"],row["member"])).fetchone()
            access=db.execute("SELECT 1 FROM members WHERE case_id=? AND principal=?",(row["case_id"],row["member"])).fetchone()
            if not linked or not access or not self.valid_notice(db, row) or self.ledger.closure(db,row["case_id"]) or not self._active(members,tenant,row["member"]):
                self._record(db,row,"cancelled")
                return None
            db.execute("UPDATE duty_wecom SET gateway=? WHERE notice=?",(gateway,row["id"]))
            self._record(db,row,"sending")
            return {"submit":True,"duty_notice":row["id"],"account":row["account"],"case":row["case_id"],"phase":row["phase"]}

    def wecom_result(self,tenant,gateway,notice,state):
        with self.ledger.transaction() as db:
            row=db.execute("""SELECT n.* FROM duty_notices n JOIN duty_wecom w ON w.notice=n.id JOIN cases c ON c.id=n.case_id
                WHERE n.id=? AND c.tenant=? AND w.gateway=?""",(notice,tenant,gateway)).fetchone()
            if not row:
                raise KeyError("Unknown page")
            if row["state"] in {"sending", "unknown"}:
                self._record(db,row,state)
                return {"state":state}
            return {"state":row["state"]}


def notification_routes():
    path=deployment_path("notifications")
    return json.loads(Path(path).read_text()) if path else {}
