"""Incident ledger and transactional delivery queue for AIDC employee conversations."""
from __future__ import annotations

import base64
import hashlib
import json
import re
import sqlite3
import time
from contextlib import closing, contextmanager, nullcontext
from aidc_swarm.cases.decisions import snapshot as decision_snapshot
from pathlib import Path
from uuid import uuid4


class CaseLedger:
    """Own case history; WorkSwarm owns the actual requests and agent sessions."""

    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as db:
            db.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS cases (
                    id TEXT PRIMARY KEY, tenant TEXT NOT NULL, origin TEXT NOT NULL,
                    intake_key TEXT NOT NULL, goal TEXT NOT NULL, chief TEXT NOT NULL,
                    roster TEXT NOT NULL, UNIQUE(tenant, origin, intake_key));
                CREATE TABLE IF NOT EXISTS case_site_bindings (
                    case_id TEXT NOT NULL REFERENCES cases(id), signature TEXT NOT NULL,
                    PRIMARY KEY(case_id,signature));
                CREATE TABLE IF NOT EXISTS case_links (
                    parent TEXT NOT NULL REFERENCES cases(id), child TEXT PRIMARY KEY REFERENCES cases(id));
                CREATE INDEX IF NOT EXISTS related_cases_by_parent ON case_links(parent);
                CREATE TABLE IF NOT EXISTS shift_offers (
                    case_id TEXT PRIMARY KEY REFERENCES cases(id), offered_by TEXT NOT NULL,
                    recipient TEXT NOT NULL, event_seq INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS site_takeovers (
                    case_id TEXT PRIMARY KEY REFERENCES cases(id), actor TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS members (
                    case_id TEXT NOT NULL REFERENCES cases(id), principal TEXT NOT NULL,
                    level TEXT NOT NULL CHECK(level IN ('owner','edit','view')),
                    PRIMARY KEY(case_id,principal));
                CREATE TABLE IF NOT EXISTS prepared_followups (delivery TEXT PRIMARY KEY,text TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS deliveries (
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id),
                    agent TEXT NOT NULL, conversation TEXT NOT NULL, text TEXT NOT NULL,
                    request_id TEXT, parent TEXT REFERENCES deliveries(id),
                    kind TEXT NOT NULL, terminal TEXT);
                CREATE TABLE IF NOT EXISTS events (
                    seq INTEGER PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id),
                    delivery TEXT NOT NULL REFERENCES deliveries(id), kind TEXT NOT NULL,
                    payload TEXT NOT NULL, at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
                CREATE INDEX IF NOT EXISTS case_event_kinds ON events(case_id, kind, seq);
                CREATE INDEX IF NOT EXISTS delivery_event_kinds ON events(delivery, kind);
                CREATE TABLE IF NOT EXISTS case_attention (
                    delivery TEXT PRIMARY KEY REFERENCES deliveries(id),
                    assignment TEXT NOT NULL REFERENCES deliveries(id),
                    case_id TEXT NOT NULL REFERENCES cases(id),
                    seq INTEGER NOT NULL REFERENCES events(seq),
                    question TEXT NOT NULL, deadline INTEGER NOT NULL,
                    answered_by TEXT REFERENCES deliveries(id));
                CREATE INDEX IF NOT EXISTS case_attention_open ON case_attention(case_id,answered_by);
                CREATE TABLE IF NOT EXISTS archived_reports (
                    closing_seq INTEGER PRIMARY KEY REFERENCES events(seq), markdown TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS evidence_originals (
                    seq INTEGER PRIMARY KEY REFERENCES events(seq), required_grant TEXT NOT NULL,
                    content BLOB NOT NULL);
            """)
            columns = {row["name"] for row in db.execute("PRAGMA table_info(cases)")}
            if "chief_version" not in columns:
                db.execute("ALTER TABLE cases ADD COLUMN chief_version TEXT")
            if "expires" not in {row["name"] for row in db.execute("PRAGMA table_info(shift_offers)")}:
                db.execute("ALTER TABLE shift_offers ADD COLUMN expires REAL")
                db.execute("UPDATE shift_offers SET expires=COALESCE((SELECT CAST(strftime('%s',at) AS INTEGER) "
                           "FROM events WHERE seq=event_seq),0)+900")

    @contextmanager
    def transaction(self, *, write=True):
        db = sqlite3.connect(self.path, timeout=15)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
        finally:
            db.close()

    @staticmethod
    def key(*parts: str) -> str:
        return hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode()).hexdigest()

    @staticmethod
    def event(db, case_id: str, delivery: str, kind: str, payload: dict,
              *, original: tuple[str, bytes] | None = None) -> int:
        cursor = db.execute("INSERT INTO events(case_id,delivery,kind,payload) VALUES (?,?,?,?)",
                   (case_id, delivery, kind, json.dumps(payload, ensure_ascii=False)))
        if original:
            db.execute("INSERT INTO evidence_originals VALUES(?,?,?)", (cursor.lastrowid, *original))
        return cursor.lastrowid

    @staticmethod
    def closure(db, case_id: str):
        # Receipts are evidence. An archived case requires a new linked task for further work.
        last = db.execute("SELECT seq FROM events WHERE case_id=? AND kind='case.closed' "
                          "ORDER BY seq DESC LIMIT 1", (case_id,)).fetchone()
        return last["seq"] if last else None

    @classmethod
    def require_open(cls, db, case_id: str) -> None:
        if cls.closure(db, case_id):
            raise PermissionError("本案已结案，可以追问归档证据。新的现场调查请另建任务。")

    def archive(self, tenant: str, case_id: str) -> tuple[int, str | None] | None:
        with self.transaction() as db:
            if not db.execute("SELECT 1 FROM cases WHERE tenant=? AND id=?", (tenant, case_id)).fetchone():
                raise KeyError("Unknown case")
            seq = self.closure(db, case_id)
            if seq is None:
                return None
            entry = db.execute("SELECT markdown FROM archived_reports WHERE closing_seq=?", (seq,)).fetchone()
            return seq, entry[0] if entry else None

    def enqueue(self, db, case_id: str, key: str, agent: str, conversation: str,
                message: str, parent: str | None, kind: str, sender: str | None = None, source_event: dict | None = None) -> str:
        inserted = db.execute("INSERT INTO deliveries(id,case_id,agent,conversation,text,parent,kind) "
                              "VALUES(?,?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
                              (key, case_id, agent, conversation, message, parent, kind)).rowcount
        if inserted:
            details = {"agent": agent, "text": message}
            if sender:
                details["sender"] = sender
            if kind == "assignment_followup":
                details["assignment"] = parent
            if source_event:
                details["source_event"] = source_event
            self.event(db, case_id, key, kind + ".queued", details)
        return key

    def open(self, tenant: str, origin: str, intake_key: str, goal: str, chief: str, roster: dict, owner: str | None = None, chief_version: str | None = None, *, alert_snapshot: dict | None = None, parent: str | None = None, on_open=None, transaction=None) -> str:
        if not all([tenant, origin, intake_key, goal.strip(), chief]) or chief in roster:
            raise ValueError("Invalid incident or worker roster")
        with (self.transaction() if transaction is None else nullcontext(transaction)) as db:
            if parent and not db.execute("SELECT 1 FROM cases WHERE id=? AND tenant=?", (parent,tenant)).fetchone():
                raise KeyError("Unknown parent incident")
            old = db.execute("SELECT * FROM cases WHERE tenant=? AND origin=? AND intake_key=?",
                             (tenant, origin, intake_key)).fetchone()
            if old:
                if old["goal"] != goal:
                    raise ValueError("Source identifier already used for a different goal")
                return old["id"]
            case_id = "OPS-" + uuid4().hex
            db.execute("INSERT INTO cases(id,tenant,origin,intake_key,goal,chief,roster,chief_version) VALUES(?,?,?,?,?,?,?,?)",
                       (case_id, tenant, origin, intake_key, goal, chief, json.dumps(roster, ensure_ascii=False), chief_version))
            if owner:
                db.execute("INSERT INTO members VALUES(?,?,?)", (case_id, owner, "owner"))
            task = {"goal": goal, "workers": roster}
            if alert_snapshot and alert_snapshot.get("alert"):
                task["alert_data"] = alert_snapshot["alert"]
            if alert_snapshot and alert_snapshot["bindings"]:
                task["site_operations"] = [
                    {"server": binding["server"], "kind": binding["kind"], "operation": binding["binding"],
                     "scope": binding["scope"], "assigned_workers": [worker for worker in binding.get("employees", [])
                                                                     if worker in roster]}
                    for binding in alert_snapshot["bindings"]
                ]
            text = json.dumps(task, ensure_ascii=False)
            self.enqueue(db, case_id, self.key(case_id, "intake"), chief, case_id, text, None, "intake")
            if parent:
                db.execute("INSERT INTO case_links VALUES(?,?)", (parent, case_id))
            if alert_snapshot is not None:
                site_bindings = alert_snapshot["bindings"]
                db.executemany("INSERT INTO case_site_bindings VALUES(?,?)",
                               [(case_id, item["signature"]) for item in site_bindings])
                self.event(db, case_id, self.key(case_id, "intake"), "site.matched", alert_snapshot)
            if on_open is not None:
                on_open(db, case_id)
            return case_id

    def related(self, tenant: str, case_id: str, member: str, admin: bool) -> list[dict]:
        with self.transaction() as db:
            return [dict(row) for row in db.execute("""
                SELECT c.id,c.goal,CASE WHEN k.parent=? THEN 'child' ELSE 'parent' END AS relation
                FROM case_links k JOIN cases c ON c.id=CASE WHEN k.parent=? THEN k.child ELSE k.parent END
                WHERE (k.parent=? OR k.child=?) AND c.tenant=? AND (? OR EXISTS(
                    SELECT 1 FROM members m WHERE m.case_id=c.id AND m.principal=?) OR EXISTS(
                    SELECT 1 FROM shift_offers s WHERE s.case_id=c.id AND s.recipient=?))
                ORDER BY c.rowid
            """, (case_id,case_id,case_id,case_id,tenant,admin,member,member))]

    def site_signatures(self, tenant: str, case: str) -> set[str]:
        # Read-only lookup also works while the action path holds a write reservation.
        with closing(sqlite3.connect(self.path)) as db:
            return {r[0] for r in db.execute(
                "SELECT b.signature FROM case_site_bindings b JOIN cases c ON c.id=b.case_id "
                "WHERE c.id=? AND c.tenant=?", (case, tenant)
            )}

    def delegate(self, tenant: str, request_id: str, actor: str, worker: str, question: str) -> str:
        if not question.strip():
            raise ValueError("A worker needs a question")
        with self.transaction() as db:
            turn = db.execute("SELECT d.*,c.chief,c.roster,c.chief_version FROM deliveries d JOIN cases c ON c.id=d.case_id "
                              "WHERE c.tenant=? AND d.request_id=? AND d.agent=?", (tenant, request_id, actor)).fetchone()
            if not turn or actor != turn["chief"] or turn["terminal"] or worker not in json.loads(turn["roster"]):
                raise PermissionError("No active chief request or eligible worker")
            case_id = turn["case_id"]
            self.require_open(db, case_id)
            if db.execute("SELECT 1 FROM shift_offers WHERE case_id=? UNION ALL "
                          "SELECT 1 FROM site_takeovers WHERE case_id=?", (case_id,case_id)).fetchone():
                raise PermissionError("人工接管或交班期间暂停新派工，请先确认当前负责人")
            key = self.key(turn["id"], worker, question.strip())
            return self.enqueue(db, case_id, key, worker, key, question.strip(), turn["id"], "delegation")

    def accepted(self, delivery: str, request_id: str) -> None:
        with self.transaction() as db:
            row = db.execute("SELECT * FROM deliveries WHERE id=?", (delivery,)).fetchone()
            if row["request_id"] == request_id:
                return
            if row["request_id"] is not None:
                raise ValueError("Conflicting host request")
            db.execute("UPDATE deliveries SET request_id=? WHERE id=?", (request_id, delivery))
            self.event(db, row["case_id"], delivery, "host.accepted", {"request_id": request_id})

    def ended(self, delivery: str, outcome: str, replies: list[str]) -> None:
        with self.transaction() as db:
            row = db.execute("SELECT d.*,c.chief FROM deliveries d JOIN cases c ON c.id=d.case_id WHERE d.id=?",
                             (delivery,)).fetchone()
            if row["terminal"]:
                return
            if not row["request_id"]:
                raise ValueError("Host acceptance required before completion")
            report = {"worker": row["agent"], "request_id": row["request_id"], "outcome": outcome,
                      "replies": replies, "missing_report": not any(x.strip() for x in replies)}
            db.execute("UPDATE deliveries SET terminal=? WHERE id=?", (outcome, delivery))
            self.event(db, row["case_id"], delivery, "host.ended", report)
            if outcome in {"failed", "paused", "stopped", "cancelled", "unknown"} and not self.closure(db, row["case_id"]):
                self.event(db, row["case_id"], delivery, "host.interrupted", {
                    "worker":row["agent"], "request_id":row["request_id"], "outcome":outcome,
                })
            if row["kind"] in {"delegation", "assignment_followup", "command_result"}:
                if row["kind"] == "assignment_followup":
                    report["assignment"] = row["parent"]
                self.enqueue(db, row["case_id"], self.key(delivery, "report"), row["chief"], row["case_id"],
                             json.dumps(report, ensure_ascii=False), delivery, "report")

    def recovered_deliveries(self, tenant, recoveries) -> None:
        with self.transaction() as db:
            for recovery in recoveries:
                row = db.execute("SELECT d.id,d.case_id FROM deliveries d JOIN cases c ON c.id=d.case_id "
                                 "WHERE c.tenant=? AND d.request_id=? AND d.terminal IS NULL", (tenant,recovery.request_id)).fetchone()
                if row:
                    self.event(db, row["case_id"], row["id"], "host.recovered", {
                        "request_id":recovery.request_id, "decision":recovery.decision,
                    })

    def restart_after_crash(self, delivery, recovery):
        """Finish an interrupted host request and replay only the missing case delivery."""
        with self.transaction() as db:
            row = db.execute("SELECT d.*,c.chief FROM deliveries d JOIN cases c ON c.id=d.case_id WHERE d.id=? "
                             "AND d.terminal IS NULL", (delivery,)).fetchone()
            if not row or row["request_id"] != recovery.request_id:
                return False
            case = row["case_id"]
            if not db.execute("SELECT 1 FROM events WHERE delivery=? AND kind='host.recovered'", (delivery,)).fetchone():
                self.event(db, case, delivery, "host.recovered", {
                    "request_id": recovery.request_id, "decision": recovery.decision,
                })
            db.execute("UPDATE deliveries SET terminal='interrupted' WHERE id=?", (delivery,))
            payload = {"worker":row["agent"],"request_id":row["request_id"],"outcome":"interrupted","missing_report":True}
            self.event(db,case,delivery,"host.ended",payload)
            seq = self.event(db,case,delivery,"host.interrupted",payload)
            blocked = self.closure(db,case) or db.execute("SELECT 1 FROM site_actions WHERE case_id=? AND state IN ('sending','unknown') "
                "UNION ALL SELECT 1 FROM shift_offers WHERE case_id=? UNION ALL SELECT 1 FROM site_takeovers WHERE case_id=?",
                (case,case,case)).fetchone()
            delegated = db.execute("SELECT 1 FROM deliveries WHERE parent=? AND kind='delegation'", (delivery,)).fetchone()
            needs_operator = db.execute("SELECT 1 FROM case_attention WHERE delivery=?", (delivery,)).fetchone()
            if not blocked and not delegated and not needs_operator:
                self._queue_investigation_retry(db,case,row,seq,"站点重启恢复")
            return True

    def retry_interrupted(self, tenant, case, seq, actor):
        with self.transaction() as db:
            self.require_open(db, case)
            row = db.execute("SELECT d.*,c.chief FROM events e JOIN deliveries d ON d.id=e.delivery "
                             "JOIN cases c ON c.id=d.case_id WHERE c.tenant=? AND c.id=? AND e.seq=? "
                             "AND e.kind='host.interrupted' AND d.terminal IS NOT NULL", (tenant,case,seq)).fetchone()
            if not row:
                raise KeyError("未找到中断的调查")
            key = self.key(row["id"], "retry_interrupted")
            if db.execute("SELECT 1 FROM deliveries WHERE id=?", (key,)).fetchone():
                return key
            if db.execute("SELECT 1 FROM shift_offers WHERE case_id=? UNION ALL "
                          "SELECT 1 FROM site_takeovers WHERE case_id=?", (case,case)).fetchone():
                raise ValueError("请先确认交班或结束人工接管")
            if db.execute("SELECT 1 FROM site_actions WHERE case_id=? AND state IN ('sending','unknown')", (case,)).fetchone():
                raise ValueError("请先核对原现场动作，再重新调查")
            if db.execute("SELECT 1 FROM case_attention WHERE delivery=?", (row["id"],)).fetchone():
                raise ValueError("此任务已留下待办，请沿原任务回复")
            return self._queue_investigation_retry(db,case,row,seq,actor)

    def _queue_investigation_retry(self, db, case, row, seq, actor):
        key = self.key(row["id"], "retry_interrupted")
        kind = row["kind"] if row["kind"] == "assignment_followup" else (
            "followup" if row["agent"] == row["chief"] else "delegation")
        text = "恢复中断的调查。先核对已取得的证据和动作回执，只补齐缺失的调查。\n" + row["text"]
        self.enqueue(db, case, key, row["agent"], row["conversation"], text, row["parent"], kind, actor)
        self.event(db, case, key, "host.retried", {"interruption":seq,"original":row["id"],"by":actor})
        return key

    def retry_after_scope_change(self, delivery: str) -> bool:
        with self.transaction() as db:
            row = db.execute("SELECT * FROM deliveries WHERE id=?", (delivery,)).fetchone()
            if row["terminal"]:
                return True
            previous = db.execute("SELECT 1 FROM events WHERE case_id=? AND kind='host.scope_changed' AND "
                                  "json_extract(payload,'$.retry')=?", (row["case_id"], delivery)).fetchone()
            if previous:
                return False
            key = self.key(delivery, "retry_scope")
            db.execute("UPDATE deliveries SET terminal='scope_changed' WHERE id=?", (delivery,))
            self.event(db, row["case_id"], delivery, "host.scope_changed", {
                "request_id": row["request_id"], "retry": key, "worker": row["agent"],
            })
            self.enqueue(db, row["case_id"], key, row["agent"], row["conversation"],
                         row["text"], row["parent"], row["kind"])
            return True

    def outstanding(self) -> list[dict]:
        with self.transaction() as db:
            return [dict(r) for r in db.execute("SELECT d.*,c.tenant FROM deliveries d JOIN cases c ON c.id=d.case_id "
                                                "WHERE terminal IS NULL ORDER BY d.rowid")]

    def history(self, tenant: str, case_id: str) -> list[dict]:
        with self.transaction() as db:
            return [dict(r) for r in db.execute("SELECT e.* FROM events e JOIN cases c ON c.id=e.case_id "
                                                "WHERE c.tenant=? AND c.id=? ORDER BY seq", (tenant, case_id))]

    def bind_execution(self, tenant: str, key: str, actor: str, request: str, version: str) -> bool:
        """Verify the host's frozen identity before assembling the effective tools."""
        with self.transaction() as db:
            row = db.execute("SELECT d.*,c.chief,c.roster,c.chief_version FROM deliveries d JOIN cases c ON c.id=d.case_id "
                             "WHERE c.tenant=? AND d.id=? AND d.agent=?", (tenant, key, actor)).fetchone()
            if not row or row["request_id"] not in (None, request) or row["terminal"]:
                raise PermissionError("Mismatched incident delivery")
            if actor == row["chief"] and row["chief_version"] and row["chief_version"] != version:
                raise PermissionError("Chief version changed; replan required")
            if actor != row["chief"] and json.loads(row["roster"])[actor]["version"] != version:
                raise PermissionError("Worker version changed; replan required")
            if row["request_id"] is None:
                db.execute("UPDATE deliveries SET request_id=? WHERE id=?", (request, key))
                self.event(db, row["case_id"], key, "host.accepted", {"request_id": request})
            return actor == row["chief"]

    def list_cases(self, tenant: str) -> list[dict]:
        with self.transaction() as db:
            return [dict(r) for r in db.execute("SELECT id,goal,origin FROM cases WHERE tenant=? ORDER BY rowid DESC",
                                                (tenant,))]

    def dispatch_text(self,row):
        if row["kind"] != "followup":
            return row["text"]
        with self.transaction() as db:
            previous=db.execute("SELECT text FROM prepared_followups WHERE delivery=?",(row["id"],)).fetchone()
            if previous:
                return previous[0]
            state=decision_snapshot(db,row["case_id"])
            text=(row["text"]+"\n案件当前记录（unknown_action_ids 须按编号核查，不得重发）\n"+
                  json.dumps(state,ensure_ascii=False))
            db.execute("INSERT INTO prepared_followups VALUES(?,?)",(row["id"],text))
            return text

    def reply(self, tenant: str, case_id: str, source: str, message: str, sender: str | None = None,
              *, source_event: dict | None = None, transaction=None) -> str:
        with (self.transaction() if transaction is None else nullcontext(transaction)) as db:
            case = db.execute("SELECT chief FROM cases WHERE tenant=? AND id=?", (tenant, case_id)).fetchone()
            if not case:
                raise KeyError("Unknown incident")
            key = self.key(case_id, "followup", source)
            old = db.execute("SELECT text FROM deliveries WHERE id=?", (key,)).fetchone()
            if old and old["text"] != message:
                raise ValueError("Message identity conflict")
            return self.enqueue(db, case_id, key, case["chief"], case_id, message, None, "followup", sender, source_event)

    def assignment_followup(self, tenant: str, case: str, assignment: str, source: str,
                            message: str, sender: str, *, site_admin: bool = False,
                            source_event: dict | None = None, transaction=None) -> str:
        with (self.transaction() if transaction is None else nullcontext(transaction)) as db:
            row = db.execute("""
                SELECT d.* FROM deliveries d JOIN cases c ON c.id=d.case_id
                WHERE c.tenant=? AND d.case_id=? AND d.id=? AND d.kind='delegation'
            """, (tenant, case, assignment)).fetchone()
            if not row:
                raise KeyError("Unknown assignment")
            if not site_admin and not db.execute(
                    "SELECT 1 FROM members WHERE case_id=? AND principal=? AND level IN ('owner','edit')",
                    (case, sender)).fetchone():
                raise PermissionError("当前值班员没有本案编辑权限")
            key = self.key(case, "assignment_followup", source)
            old = db.execute("SELECT text,parent FROM deliveries WHERE id=?", (key,)).fetchone()
            if old:
                if (old["text"], old["parent"]) != (message, assignment):
                    raise ValueError("消息编号已用于另一条线索")
                return key
            self.require_open(db, case)
            key = self.enqueue(db, case, key, row["agent"], row["conversation"], message, assignment,
                               "assignment_followup", sender, source_event)
            waiting_rows = db.execute("SELECT * FROM case_attention WHERE assignment=? AND answered_by IS NULL",
                                      (assignment,)).fetchall()
            for waiting in waiting_rows:
                db.execute("UPDATE case_attention SET answered_by=? WHERE delivery=?", (key, waiting["delivery"]))
                self.event(db, case, key, "attention.answered", {"request": waiting["seq"], "actor": sender})
            return key

    def ask_operator(self, tenant: str, request: str, worker: str,
                     question: str, receipt: int | None) -> int:
        if not isinstance(question, str) or not question.strip() or len(question) > 1200:
            raise ValueError("请提供一条需要值班员回答的具体问题")
        question = question.strip()
        with self.transaction() as db:
            row = db.execute("""
                SELECT d.* FROM deliveries d JOIN cases c ON c.id=d.case_id
                WHERE c.tenant=? AND d.request_id=? AND d.agent=? AND d.terminal IS NULL
                  AND d.kind IN ('delegation','assignment_followup')
            """, (tenant, request, worker)).fetchone()
            if not row:
                raise PermissionError("只有本案领到委派的员工可以请求值班员确认")
            case = row["case_id"]
            self.require_open(db, case)
            if receipt is not None and (type(receipt) is not int or not db.execute(
                    "SELECT 1 FROM events WHERE case_id=? AND seq=? AND kind='evidence.collected'", (case, receipt)
            ).fetchone()):
                raise ValueError("请引用本案的现场回执")
            old = db.execute("SELECT seq,question FROM case_attention WHERE delivery=?", (row["id"],)).fetchone()
            if old:
                if old["question"] != question:
                    raise ValueError("这一轮已提交了待办，先等待答复")
                return old["seq"]
            if receipt is None:
                latest = db.execute("SELECT seq FROM events WHERE delivery=? AND kind='evidence.collected' "
                                    "ORDER BY seq DESC LIMIT 1", (row["id"],)).fetchone()
                receipt = latest["seq"] if latest else None
            assignment = row["parent"] if row["kind"] == "assignment_followup" else row["id"]
            deadline = int(time.time()) + 600
            seq = self.event(db, case, row["id"], "attention.requested",
                             {"assignment": assignment, "worker": worker, "question": question,
                              "receipt": receipt, "deadline": deadline})
            db.execute("INSERT INTO case_attention VALUES(?,?,?,?,?,?,NULL)",
                       (row["id"], assignment, case, seq, question, deadline))
            return seq

    def membership(self, tenant: str, case_id: str, principal: str) -> dict | None:
        with self.transaction() as db:
            row = db.execute("""
                SELECT COALESCE(m.level, CASE WHEN s.recipient=? THEN 'view' END) AS level,
                  s.recipient AS awaiting_member,s.event_seq AS offer_seq,
                  (SELECT principal FROM members WHERE case_id=c.id AND level='owner') AS owner
                FROM cases c LEFT JOIN members m ON m.case_id=c.id AND m.principal=?
                LEFT JOIN shift_offers s ON s.case_id=c.id
                WHERE c.tenant=? AND c.id=?
            """, (principal, principal, tenant, case_id)).fetchone()
            return dict(row) if row else None

    def level(self, tenant: str, case_id: str, principal: str) -> str | None:
        membership = self.membership(tenant, case_id, principal)
        return membership["level"] if membership else None

    def share(self, tenant: str, case_id: str, actor: str, subject: str, level: str) -> None:
        if level not in {"none","view","edit"}:
            raise ValueError("Unknown access level")
        with self.transaction() as db:
            owner = db.execute("SELECT 1 FROM members m JOIN cases c ON c.id=m.case_id WHERE c.tenant=? "
                               "AND c.id=? AND m.principal=? AND m.level='owner'", (tenant,case_id,actor)).fetchone()
            if not owner or actor == subject:
                raise PermissionError("Only the case owner can change collaborators")
            db.execute("DELETE FROM members WHERE case_id=? AND principal=?", (case_id,subject))
            if level == "none" and db.execute("DELETE FROM shift_offers WHERE case_id=? AND recipient=?",
                                               (case_id, subject)).rowcount:
                self.event(db, case_id, self.key(case_id, "intake"), "case.handoff_cancelled",
                           {"actor": actor, "to": subject})
            if level != "none":
                db.execute("INSERT INTO members VALUES(?,?,?)",(case_id,subject,level))
            self.event(db,case_id,self.key(case_id,"intake"),"access.changed",{"actor":actor,"member":subject,"level":level})

    def delivery_error(self, row: dict, error: str) -> None:
        with self.transaction() as db:
            last = db.execute("SELECT kind,payload FROM events WHERE delivery=? ORDER BY seq DESC LIMIT 1",
                              (row["id"],)).fetchone()
            if last and last["kind"] == "host.retry" and json.loads(last["payload"]).get("error") == error:
                return
            self.event(db,row["case_id"],row["id"],"host.retry",{"error":error})

    @staticmethod
    def matched_site(db, case):
        row = db.execute("SELECT payload FROM events WHERE case_id=? AND kind='site.matched' ORDER BY seq LIMIT 1",
                         (case,)).fetchone()
        return json.loads(row["payload"]) if row else {}

    def read_intake(self, tenant: str, request_id: str, employee: str) -> dict:
        with self.transaction() as db:
            row = db.execute("SELECT c.id,c.goal,c.origin,c.chief,d.parent,d.kind AS delivery_kind FROM cases c JOIN deliveries d "
                             "ON c.id=d.case_id WHERE c.tenant=? AND d.request_id=? AND d.agent=? AND d.terminal IS NULL",
                             (tenant,request_id,employee)).fetchone()
            if not row:
                raise PermissionError("No active employee delivery")
            intake = {"source":"incident intake", "case":row["id"],"origin":row["origin"],"text":row["goal"],"delivery_kind":row["delivery_kind"]}
            intake["assignment"] = row["parent"] if row["delivery_kind"] in {"assignment_followup", "command_result"} else None
            intake["matched_site"] = self.matched_site(db, row["id"])
            if alert_data := intake["matched_site"].get("alert"):
                intake["alert_data"] = alert_data
            seq = self.closure(db, row["id"])
            if seq:
                closing = db.execute("SELECT payload FROM events WHERE seq=?", (seq,)).fetchone()
                proof = json.loads(closing[0])
                receipt = db.execute("SELECT payload FROM events WHERE case_id=? AND seq=?",
                                     (row["id"], proof.get("receipt_seq"))).fetchone()
                intake["archive"] = {"closed_at_seq": seq, "verification": proof,
                                     "shared_receipt": json.loads(receipt[0]) if receipt else None}
            else:
                receipts = []
                proposals = {}
                for event in db.execute("SELECT kind,payload FROM events WHERE case_id=? "
                                        "AND kind IN ('action.proposed','action.executed','action.failed') ORDER BY seq",
                                        (row["id"],)):
                    payload = json.loads(event["payload"])
                    if event["kind"] == "action.proposed":
                        proposals[payload["id"]] = payload
                        continue
                    proposal = proposals.get(payload["id"], {})
                    if "command" not in proposal:
                        continue
                    if employee in {proposal.get("by"), row["chief"]}:
                        receipts.append({"id": payload["id"], "state": event["kind"].split(".")[1],
                                         "command_result": payload.get("command_result")})
                    if employee in proposal.get("verification", {}).get("employees", []):
                        receipts.append({"id": payload["id"], "command": proposal["command"],
                                         "expected": proposal.get("expected"),
                                         "verification_binding": proposal["verification"].get("binding")})
                if receipts:
                    intake["action_receipts"] = receipts[-5:]
            change = db.execute("SELECT payload FROM events WHERE case_id=? AND kind='case.replanned' "
                                "ORDER BY seq DESC LIMIT 1", (row["id"],)).fetchone()
            if change:
                intake["current_goal"] = json.loads(change["payload"])["goal"]
            intake["decision_state"] = decision_snapshot(db,row["id"])
            return intake

    def read_shared_receipt(self, tenant: str, request_id: str, employee: str, receipt_seq: int) -> dict:
        """Return just the member-visible observation from a coordinator's active follow-up."""
        with self.transaction(write=False) as db:
            row = db.execute("""
                SELECT e.payload FROM deliveries d JOIN cases c ON c.id=d.case_id
                JOIN events e ON e.case_id=c.id
                WHERE c.tenant=? AND d.request_id=? AND d.agent=? AND c.chief=d.agent
                  AND d.kind='followup' AND d.terminal IS NULL AND e.seq=? AND e.kind='evidence.collected'
            """, (tenant, request_id, employee, receipt_seq)).fetchone()
        if not row:
            raise PermissionError("该编号不是本轮可读取的现场回执")
        payload = json.loads(row["payload"])
        fields = {key: payload[key] for key in ("server", "method", "scope", "observation", "evidence_gap",
                                                "restricted_original", "sha256") if key in payload}
        result = json.dumps(payload.get("result"), ensure_ascii=False)
        value = ({"result": payload.get("result")} if len(result) <= 12000 else
                 {"result_preview": result[:12000], "truncated": True})
        return {"receipt_seq": receipt_seq, **fields, **value}

    def assignments(self, tenant: str, case_id: str) -> list[dict]:
        with self.transaction() as db:
            case = db.execute("SELECT roster FROM cases WHERE tenant=? AND id=?", (tenant, case_id)).fetchone()
            if not case:
                raise KeyError("Unknown case")
            roster = json.loads(case["roster"])
            rows = db.execute("""
                SELECT d.id,d.agent,d.text AS question,d.request_id,d.terminal AS outcome,
                       p.request_id AS chief_request,r.id AS return_delivery,
                       r.request_id AS return_request,r.terminal AS return_outcome,r.text AS report_text,
                       (EXISTS(SELECT 1 FROM events e WHERE e.delivery=d.id AND e.kind='host.paused'
                              AND d.terminal IS NULL) OR EXISTS(SELECT 1 FROM case_attention w
                                WHERE w.assignment=d.id AND w.answered_by IS NULL)) AS awaiting_input
                FROM deliveries d JOIN cases c ON c.id=d.case_id
                JOIN deliveries p ON p.id=d.parent AND p.case_id=d.case_id
                LEFT JOIN deliveries r ON r.parent=d.id AND r.case_id=d.case_id AND r.kind='report'
                WHERE c.tenant=? AND d.case_id=? AND d.kind='delegation' ORDER BY d.rowid
            """, (tenant, case_id))
            result = []
            for row in rows:
                item = dict(row)
                report = item.pop("report_text")
                item["report"] = json.loads(report) if report else None
                employee = roster.get(item["agent"], {})
                result.append({**item, "employee_name": employee.get("name") or item["agent"],
                               "version": employee.get("version")})
            return result

    def request_ids(self, tenant: str, case_id: str) -> list[str]:
        with self.transaction() as db:
            return [r[0] for r in db.execute("SELECT d.request_id FROM deliveries d JOIN cases c ON c.id=d.case_id "
                     "WHERE c.tenant=? AND c.id=? AND d.request_id IS NOT NULL ORDER BY d.rowid",(tenant,case_id))]

    def waiting(self, delivery: str, reason: str) -> None:
        with self.transaction() as db:
            row = db.execute("SELECT case_id FROM deliveries WHERE id=?", (delivery,)).fetchone()
            last = db.execute("SELECT kind FROM events WHERE delivery=? ORDER BY seq DESC LIMIT 1", (delivery,)).fetchone()
            if last and last[0] != "host.paused":
                self.event(db,row["case_id"],delivery,"host.paused",{"reason":reason})

    def host_denial(self, delivery: str, approval: str, tools: list[str]) -> None:
        with self.transaction() as db:
            row = db.execute("SELECT case_id FROM deliveries WHERE id=?", (delivery,)).fetchone()
            exists = db.execute("SELECT 1 FROM events WHERE delivery=? AND kind='host.denied' AND "
                                "json_extract(payload,'$.approval')=?", (delivery,approval)).fetchone()
            if not exists:
                self.event(db,row["case_id"],delivery,"host.denied",
                           {"approval":approval,"tools":tools,"reason":"案件权限检查拒绝调用"})

    def record_experience_offer(self, tenant, request, employee, documents):
        with self.transaction() as db:
            row = db.execute("SELECT d.id,d.case_id FROM deliveries d JOIN cases c ON c.id=d.case_id "
                             "WHERE c.tenant=? AND d.request_id=? AND d.agent=? AND d.terminal IS NULL",
                             (tenant, request, employee)).fetchone()
            if row and not self.closure(db, row["case_id"]):
                offer = {d["ref"]: {k: d[k] for k in ("eligible", "reason")} for d in documents}
                previous = db.execute("SELECT payload FROM events WHERE delivery=? AND kind='experience.offered' "
                                      "ORDER BY seq DESC LIMIT 1", (row["id"],)).fetchone()
                if not previous or json.loads(previous[0]) != offer:
                    self.event(db, row["case_id"], row["id"], "experience.offered", offer)

    def evidence(self, tenant: str, request_id: str, employee: str, receipt: dict, *, failed: bool = False,
                 original: tuple[str, bytes] | None = None) -> int:
        with self.transaction() as db:
            row = db.execute("SELECT d.id,d.case_id FROM deliveries d JOIN cases c ON c.id=d.case_id "
                             "WHERE c.tenant=? AND d.request_id=? AND d.agent=? AND d.terminal IS NULL",
                             (tenant,request_id,employee)).fetchone()
            if not row:
                raise PermissionError("Evidence requires an active incident delivery")
            self.require_open(db, row["case_id"])
            return self.event(db, row["case_id"], row["id"], "evidence.failed" if failed else "evidence.collected",
                              receipt, original=original)

    def deliver_attachment(self, execution, name: str, markdown: str | None = None,
                           content_base64: str | None = None) -> dict:
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,100}", name):
            raise ValueError("Use a plain filename")
        if (markdown is None) == (content_base64 is None):
            raise ValueError("Supply one attachment body")
        if markdown is not None:
            if not isinstance(markdown, str) or not markdown.strip() or not name.endswith(".md"):
                raise ValueError("Supply a nonempty Markdown report with a .md filename")
            content = markdown.encode("utf-8")
        else:
            if not isinstance(content_base64, str) or not content_base64 or len(content_base64) > 349528:
                raise ValueError("Invalid attachment size")
            content = base64.b64decode(content_base64, validate=True)
        if len(content) > 256 * 1024:
            raise ValueError("Attachment exceeds 256 KiB")
        digest = hashlib.sha256(content).hexdigest()
        with self.transaction() as db:
            row = db.execute("SELECT d.id,d.case_id FROM deliveries d JOIN cases c ON c.id=d.case_id "
                             "WHERE c.tenant=? AND d.agent=? AND d.request_id=? AND d.terminal IS NULL "
                             "AND d.kind='delegation'", (execution.namespace_id, execution.agent_id,
                                                        execution.request_id)).fetchone()
            if not row:
                raise PermissionError("An active worker assignment is required")
            self.require_open(db, row["case_id"])
            metadata = {"by": execution.agent_id, "name": name, "sha256": digest, "bytes": len(content)}
            previous = db.execute("SELECT seq FROM events WHERE delivery=? AND kind='report.attached' "
                                  "AND json_extract(payload,'$.name')=? AND json_extract(payload,'$.sha256')=?",
                                  (row["id"], name, digest)).fetchone()
            seq = previous[0] if previous else self.event(db, row["case_id"], row["id"], "report.attached",
                                                          metadata, original=("case:member", content))
            return {**metadata, "seq": seq}

    def original(self, tenant, case_id, seq, grants):
        with self.transaction() as db:
            item = db.execute("""
                SELECT o.required_grant,o.content FROM evidence_originals o JOIN events e ON e.seq=o.seq
                JOIN cases c ON c.id=e.case_id WHERE c.tenant=? AND c.id=? AND e.seq=?
            """, (tenant, case_id, seq)).fetchone()
            if item is None:
                raise KeyError("Unknown original")
            if item["required_grant"] not in grants:
                raise PermissionError("缺少此来源的原件读取权限")
            return item["content"]

    def claim(self, tenant: str, case_id: str, actor: str, *, require_member: bool = False) -> None:
        with self.transaction() as db:
            case = db.execute("SELECT id FROM cases WHERE id=? AND tenant=? AND origin='alert'",(case_id,tenant)).fetchone()
            if not case:
                raise KeyError("Unknown alert")
            self.require_open(db,case_id)
            if require_member and not db.execute("SELECT 1 FROM members WHERE case_id=? AND principal=? AND level IN ('edit','owner')",(case_id,actor)).fetchone():
                raise PermissionError("本案协作权已收回")
            owner = db.execute("SELECT principal FROM members WHERE case_id=? AND level='owner'",(case_id,)).fetchone()
            if owner:
                if owner[0] != actor:
                    raise ValueError("Alert already assigned")
                return
            db.execute("INSERT INTO members VALUES(?,?,'owner') ON CONFLICT(case_id,principal) "
                       "DO UPDATE SET level='owner'",(case_id,actor))
            self.event(db,case_id,self.key(case_id,"intake"),"case.claimed",{"owner":actor})

    @staticmethod
    def handoff_eligible(db, case, recipient, may_approve):
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='site_actions'").fetchone():
            return True
        actions = db.execute("SELECT state,requester,sandbox_command FROM site_actions WHERE case_id=? "
                             "AND (state IN ('sending','unknown') OR (state='proposed' AND valid_until>?))",
                             (case,time.time())).fetchall()
        return all(may_approve and not (a["state"] == "proposed" and a["sandbox_command"] is not None
                                        and a["requester"] == recipient) for a in actions)

    def handoff_candidates(self, case, people):
        with self.transaction(write=False) as db:
            return [p["id"] for p in people if self.handoff_eligible(db, case, p["id"], "approve" in p.get("grants", []))]

    def expire_handoffs(self, people):
        identities = {(p["tenant"],p["id"]):p for p in people if p["role"] in {"admin","edit"}}
        with self.transaction() as db:
            for offer in db.execute("SELECT s.*,c.tenant FROM shift_offers s JOIN cases c ON c.id=s.case_id").fetchall():
                person = identities.get((offer["tenant"],offer["recipient"]))
                case = offer["case_id"]
                if offer["expires"] <= time.time():
                    reason = "接班确认超时"
                elif not person or not self.handoff_eligible(db, case, person["id"], "approve" in person.get("grants", [])):
                    reason = "接班人已无资格处理本案待办"
                else:
                    continue
                db.execute("DELETE FROM shift_offers WHERE case_id=?", (case,))
                self.event(db,case,self.key(case,"intake"),"case.handoff_cancelled",
                           {"from":offer["offered_by"],"to":offer["recipient"],"offer_seq":offer["event_seq"],"reason":reason})

    def handoff(self, tenant: str, case_id: str, actor: str, recipient: str, notes: str, *, may_approve=True) -> int:
        with self.transaction() as db:
            owner = db.execute("SELECT 1 FROM members m JOIN cases c ON c.id=m.case_id WHERE c.tenant=? "
                               "AND c.id=? AND m.principal=? AND m.level='owner'", (tenant,case_id,actor)).fetchone()
            if not owner or actor == recipient:
                raise PermissionError("Only the current owner may invite another member")
            self.require_open(db, case_id)
            if not self.handoff_eligible(db,case_id,recipient,may_approve):
                raise PermissionError("接班人须具备处理待批或待核查动作的审批资格")
            offer = db.execute("SELECT e.payload,s.event_seq,s.expires FROM shift_offers s JOIN events e ON e.seq=s.event_seq "
                               "WHERE s.case_id=?", (case_id,)).fetchone()
            payload = {"from":actor,"to":recipient,"notes":notes,"decisions":decision_snapshot(db,case_id)}
            if offer and offer["expires"] > time.time() and {k:v for k,v in json.loads(offer["payload"]).items() if k != "expires"} == payload:
                return offer["event_seq"]
            payload["expires"] = time.time() + 900
            seq = self.event(db,case_id,self.key(case_id,"intake"),"case.handoff_offered",payload)
            db.execute("INSERT INTO shift_offers(case_id,offered_by,recipient,event_seq,expires) VALUES (?,?,?,?,?) "
                       "ON CONFLICT(case_id) DO UPDATE SET offered_by=excluded.offered_by,recipient=excluded.recipient,"
                       "event_seq=excluded.event_seq,expires=excluded.expires", (case_id,actor,recipient,seq,payload["expires"]))
            return seq

    def answer_handoff(self, tenant: str, case_id: str, actor: str, seq: int, accept: bool, *, may_approve=True) -> str:
        with self.transaction() as db:
            offer = db.execute("SELECT s.* FROM shift_offers s JOIN cases c ON c.id=s.case_id "
                               "JOIN members m ON m.case_id=c.id AND m.principal=s.offered_by AND m.level='owner' "
                               "WHERE c.tenant=? AND c.id=? AND s.event_seq=?", (tenant,case_id,seq)).fetchone()
            if not offer or actor not in {offer["recipient"],offer["offered_by"]}:
                raise PermissionError("交班请求已更新或不属于当前成员")
            before, after = offer["offered_by"], offer["recipient"]
            if accept and actor != after:
                raise PermissionError("请由指定接班人确认")
            if accept and (offer["expires"] <= time.time() or not self.handoff_eligible(db,case_id,actor,may_approve)):
                raise PermissionError("交班已过期或缺少待办所需的审批权限")
            db.execute("DELETE FROM shift_offers WHERE case_id=?", (case_id,))
            if accept:
                db.execute("UPDATE members SET level='edit' WHERE case_id=? AND principal=?", (case_id,before))
                db.execute("INSERT INTO members VALUES(?,?,'owner') ON CONFLICT(case_id,principal) DO UPDATE SET "
                           "level='owner'", (case_id,after))
                db.execute("UPDATE site_takeovers SET actor=? WHERE case_id=? AND actor=?", (after,case_id,before))
            self.event(db,case_id,self.key(case_id,"intake"),"case.handed_off" if accept else "case.handoff_cancelled",
                       {"from":before,"to":after,"actor":actor,"offer_seq":seq})
            return after if accept else before
