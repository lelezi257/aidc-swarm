"""Case-bound, operator-approved actions with no implicit retry of external writes."""
import asyncio
import hashlib
import json
import time
import unicodedata

from aidc_swarm.site.artifacts import evidence_policy, shared_receipt
from aidc_swarm.site.site_scope import case_entries
from aidc_swarm.actions.verification import matches
from aidc_swarm.actions.receipts import command_action, command_result, command_snapshot, summarize_command
from aidc_swarm.site.connectors import configured, connected


class Actions:
    def replan(self, case: str, actor: str, key: str, goal: str) -> dict:
        """Discard unapproved plans atomically with the operator's new objective."""
        with self.ledger.transaction() as db:
            self.ledger.require_open(db, case)
            delivery = self.ledger.key(case, "replan", actor, key)
            previous = db.execute("SELECT payload FROM events WHERE case_id=? AND delivery=? AND kind='case.replanned'",
                                  (case, delivery)).fetchone()
            if previous:
                change = json.loads(previous["payload"])
                if change["goal"] != goal:
                    raise ValueError("同一请求编号已提交不同的调查目标")
                return change
            expired = [row[0] for row in db.execute(
                "SELECT id FROM site_actions WHERE case_id=? AND state='proposed'", (case,))]
            db.execute("UPDATE site_actions SET state='expired' WHERE case_id=? AND state='proposed'", (case,))
            for ident in expired:
                self.ledger.event(db, case, self.ledger.key(case, "intake"), "action.expired",
                                  {"id": ident, "reason": "值班员调整调查目标"})
            chief = db.execute("SELECT chief FROM cases WHERE id=?", (case,)).fetchone()[0]
            self.ledger.enqueue(db, case, delivery, chief, case,
                                "值班员已调整调查目标。请重新核实，并保留在途动作的原编号用于核查。\n" + goal,
                                None, "followup", actor)
            change = {"goal": goal, "actor": actor, "expired_actions": expired, "delivery": delivery}
            self.ledger.event(db, case, delivery, "case.replanned", change)
            return change

    def __init__(self, ledger, reviewers=None):
        self.ledger = ledger
        self.reviewers = reviewers
        with ledger.transaction() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS site_actions (
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id), server TEXT NOT NULL,
                    binding TEXT NOT NULL, digest TEXT NOT NULL, state TEXT NOT NULL, requester TEXT NOT NULL,
                    approver TEXT, receipt TEXT, UNIQUE(case_id,server,binding,digest));
                CREATE TABLE IF NOT EXISTS background_commands (
                    action_id TEXT PRIMARY KEY REFERENCES site_actions(id),
                    assignment TEXT REFERENCES deliveries(id), deadline REAL NOT NULL,
                    next_check REAL NOT NULL, running_reported INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS site_takeovers (
                    case_id TEXT PRIMARY KEY REFERENCES cases(id), actor TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS edit_sessions (
                    case_id TEXT NOT NULL REFERENCES cases(id), member TEXT NOT NULL, session_id TEXT NOT NULL,
                    expires REAL NOT NULL, PRIMARY KEY(case_id,member,session_id));
            """)
            columns = {column[1] for column in db.execute("PRAGMA table_info(site_actions)")}
            if "sandbox_command" not in columns:
                db.execute("ALTER TABLE site_actions ADD COLUMN sandbox_command TEXT")
            if "expected" not in columns:
                db.execute("ALTER TABLE site_actions ADD COLUMN expected TEXT")
            if "plan_digest" not in columns:
                db.execute("ALTER TABLE site_actions ADD COLUMN plan_digest TEXT")
            if "assignment" not in columns:
                db.execute("ALTER TABLE site_actions ADD COLUMN assignment TEXT REFERENCES deliveries(id)")
            if "scope" not in columns:
                db.execute("ALTER TABLE site_actions ADD COLUMN scope TEXT")
                db.execute("""UPDATE site_actions SET scope=(SELECT json_extract(payload,'$.scope') FROM events
                    WHERE case_id=site_actions.case_id AND kind='action.proposed' AND
                    json_extract(payload,'$.id')=site_actions.id ORDER BY seq LIMIT 1)""")
            db.execute("CREATE INDEX IF NOT EXISTS action_scope_lock ON site_actions(scope) WHERE state IN ('sending','unknown')")

            if "valid_until" not in columns:
                db.execute("ALTER TABLE site_actions ADD COLUMN valid_until REAL")
            # Preserve the remaining lifetime of recent proposals, using their original creation time.
            db.execute("""UPDATE site_actions SET valid_until=COALESCE((
                SELECT CAST(strftime('%s', e.at) AS INTEGER)+900 FROM events e
                WHERE e.case_id=site_actions.case_id AND e.kind='action.proposed'
                AND json_extract(e.payload,'$.id')=site_actions.id ORDER BY seq DESC LIMIT 1),0)
                WHERE state='proposed' AND valid_until IS NULL""")
            db.execute("CREATE INDEX IF NOT EXISTS proposal_deadlines ON site_actions(valid_until) WHERE state='proposed'")

    def _expire(self, db, row) -> bool:
        if row["state"] != "proposed" or row["valid_until"] > time.time():
            return False
        db.execute("UPDATE site_actions SET state='expired' WHERE id=?", (row["id"],))
        case = row["case_id"]
        self.ledger.event(db, case, self.ledger.key(case, "intake"), "action.expired", {"id": row["id"]})
        return True

    def expire_pending(self) -> None:
        with self.ledger.transaction() as db:
            for row in db.execute("SELECT * FROM site_actions WHERE state='proposed' AND valid_until<=? LIMIT 64",
                                  (time.time(),)).fetchall():
                self._expire(db, row)

    def reject(self, case: str, actor: str, ident: str, reason: str) -> dict:
        with self.ledger.transaction() as db:
            self.ledger.require_open(db, case)
            row = db.execute("SELECT * FROM site_actions WHERE id=? AND case_id=?", (ident, case)).fetchone()
            if not row:
                raise KeyError("Unknown action")
            if self._expire(db, row):
                return {"state": "expired"}
            if row["state"] == "rejected":
                return {"state": "rejected"}
            if row["state"] != "proposed":
                raise ValueError("该方案已离开待审批状态")
            db.execute("UPDATE site_actions SET state='rejected' WHERE id=?", (ident,))
            self.ledger.event(db, case, self.ledger.key(case, "intake"), "action.rejected",
                              {"id": ident, "by": actor, "reason": reason})
            chief = db.execute("SELECT chief FROM cases WHERE id=?", (case,)).fetchone()[0]
            self.ledger.enqueue(db, case, self.ledger.key(ident, "rejected"), chief, case,
                                f"退回方案 {ident}。请依此补查并重新评估。理由：{reason}", None, "followup", actor)
            return {"state": "rejected"}

    def options(self,t,case):
        signatures = self.ledger.site_signatures(t, case)
        return [{"server":name,"binding":a["id"],"description":a["description"],"scope":a["scope"],
                 "command_required":a.get("command_mode") == "proposed", "takeover_eligible":not command_action(c,a), "executable":not bool(a.get("unavailable_reason")),"unavailable_reason":a.get("unavailable_reason"),
                 "decision":{k:a.get("decision",{}).get(k) for k in ("benefit","cost","inaction","rollback","risk","prerequisite","basis")}}
                for name,c in configured(t).items() for a in case_entries(name,c,"actions",case,signatures).values()]

    def binding(self,t,case,server,binding):
        c=configured(t).get(server,{})
        for a in case_entries(server,c,"actions",case,self.ledger.site_signatures(t,case)).values():
            if a["id"]==binding:
                if a.get("unavailable_reason"):
                    raise PermissionError(a["unavailable_reason"])
                identity = [c.get("url"), c.get("command"), c.get("args"), a]
                if a.get("acknowledgement") or a.get("reconciliation"):
                    # Bind the destination and query contract as well as the mutating tool.
                    identity.append({k: v for k, v in c.items() if k not in {"actions", "reads"}})
                    read_id = a.get("reconciliation", {}).get("read_binding")
                    identity.extend(read for read in c.get("reads", []) if read.get("id") == read_id)
                digest = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
                return c,a,digest
        raise PermissionError("此动作没有绑定到本案")

    def takeover(self, case, actor, enabled):
        with self.ledger.transaction() as db:
            existing = db.execute("SELECT actor FROM site_takeovers WHERE case_id=?", (case,)).fetchone()
            if enabled:
                self.ledger.require_open(db, case)
            if enabled and existing and existing[0] != actor:
                raise PermissionError("已有其他值班人接管")
            if enabled:
                db.execute("INSERT OR IGNORE INTO site_takeovers VALUES(?,?)", (case, actor))
                db.execute("DELETE FROM edit_sessions WHERE case_id=?", (case,))
            elif existing:
                db.execute("DELETE FROM site_takeovers WHERE case_id=?", (case,))
            if bool(existing) != enabled:
                self.ledger.event(db, case, self.ledger.key(case, "intake"), "site.takeover",
                                  {"actor": actor, "enabled": enabled})
        return {"enabled": enabled}

    def require_auto(self, db, case):
        self.ledger.require_open(db, case)
        if db.execute("SELECT 1 FROM shift_offers WHERE case_id=?", (case,)).fetchone():
            raise PermissionError("交班等待确认，暂停新的现场处置")
        if db.execute("SELECT 1 FROM site_takeovers WHERE case_id=?", (case,)).fetchone():
            raise PermissionError("现场已由人工接管，新的处置指令已暂停")

    def require_takeover_execution(self, db, case, actor, config, action, *, sandbox_command=None):
        self.ledger.require_open(db, case)
        if db.execute("SELECT 1 FROM shift_offers WHERE case_id=?", (case,)).fetchone():
            raise PermissionError("交班等待确认，暂停新的现场处置")
        if not db.execute("SELECT 1 FROM site_takeovers WHERE case_id=? AND actor=?", (case, actor)).fetchone():
            raise PermissionError("只有当前接管人可以执行本案已发布的固定动作")
        if sandbox_command is not None or command_action(config, action):
            raise PermissionError("接管处置仅支持站点预先发布的固定动作")

    def edit(self, case, actor, enabled, session="internal"):
        with self.ledger.transaction() as db:
            db.execute("DELETE FROM edit_sessions WHERE expires <= ?", (time.time(),))
            if enabled:
                self.require_auto(db, case)
                db.execute("INSERT INTO edit_sessions VALUES(?,?,?,?) ON CONFLICT(case_id,member,session_id) "
                           "DO UPDATE SET expires=excluded.expires", (case, actor, session, time.time() + 900))
            else:
                db.execute("DELETE FROM edit_sessions WHERE case_id=? AND member=? AND session_id=?",
                           (case, actor, session))
            self.ledger.event(db,case,self.ledger.key(case,"intake"),"scene.mode",{"actor":actor,"edit":enabled})

    @staticmethod
    def require_edit(db, case, actor, session):
        active = db.execute("SELECT 1 FROM edit_sessions WHERE case_id=? AND member=? AND session_id=? "
                            "AND expires>?", (case, actor, session, time.time())).fetchone()
        if not active:
            raise PermissionError("请在当前任务窗口启用现场 Edit，有效期为 15 分钟")

    def command_plan(self, config, entry, digest, command, expected=None, *, legacy=False):
        if command is None:
            if entry.get("command_mode") == "proposed":
                raise ValueError("该沙箱操作需要提交具体命令供审批")
            return config, entry, digest
        args = entry.get("arguments", {})
        if (config.get("provider_kind") != "adx" or entry.get("command_mode") != "proposed"
                or entry["method"] != "command_run" or entry.get("action_id_argument") != "command_id"
                or not args.get("environment_id") or args["environment_id"] != entry["scope"] or "command" in args):
            raise PermissionError("此绑定不接受自拟命令")
        if (not isinstance(command, str) or not command.strip() or len(command.encode()) > 8192
                or any(unicodedata.category(char) in {"Cc", "Cf", "Zl", "Zp"} for char in command)):
            raise ValueError("命令须为单行可审阅文本，禁止控制符和隐藏字符")
        verification = entry.get("verification", {})
        expected_path = verification.get("expected_path")
        if expected is None and legacy:
            return config, {**entry, "arguments": {**args, "command": command}}, self.ledger.key(digest, command)
        if not isinstance(expected, str) or not expected.strip() or len(expected) > 500 or not expected_path:
            raise ValueError("自拟命令须填写预期结果，站点须配置对应的独立验证字段")
        checks = [*verification.get("checks", []), {"path": expected_path, "equals": expected}]
        return config, {**entry, "arguments": {**args, "command": command},
                        "verification": {**verification, "checks": checks}}, self.ledger.key(digest, command, expected)

    def saved_plan(self, tenant, case, row):
        return self.command_plan(*self.binding(tenant, case, row["server"], row["binding"]),
                                 row["sandbox_command"], row["expected"], legacy=row["state"] != "proposed")

    def propose(self,t,case,actor,server,binding,reassessment="", *, expected_digest=None, command=None, expected=None, request_id: str | None = None, by_takeover: bool = False):
        config,entry,digest=self.binding(t,case,server,binding)
        if expected_digest is not None and digest != expected_digest:
            raise PermissionError("Sandbox authorization changed")
        _, entry, digest = self.command_plan(config, entry, digest, command, expected)
        reviewer = next((person for person in self.reviewers(t, case) if person != actor), None) if command and self.reviewers else None
        with self.ledger.transaction() as db:
            if by_takeover:
                self.require_takeover_execution(db, case, actor, config, entry, sandbox_command=command)
            else:
                self.require_auto(db, case)
            if request_id and db.execute("""
                SELECT 1 FROM deliveries d JOIN events q ON q.delivery=d.id
                JOIN events r ON r.case_id=d.case_id AND r.kind='case.replanned' AND r.seq>q.seq
                WHERE d.case_id=? AND d.request_id=? AND q.kind=d.kind||'.queued' AND r.delivery<>d.id
            """, (case, request_id)).fetchone():
                raise PermissionError("调查目标已调整，请在新委派中重新核对后提交提案")
            previous = db.execute(
                "SELECT * FROM site_actions WHERE case_id=? AND server=? AND binding=? "
                "AND COALESCE(plan_digest,digest)=? ORDER BY rowid DESC LIMIT 1", (case,server,binding,digest)
            ).fetchone()
            if previous:
                proof = json.loads(previous["receipt"] or "{}")
                expired = self._expire(db, previous)
                if expired or previous["state"] in ("expired", "rejected", "failed", "not_executed"):
                    if not reassessment.strip():
                        raise ValueError("重新提案前请填写刚核实的现场情况")
                elif previous["state"] != "denied" or proof.get("never_dispatched") is not True:
                    return previous["id"]
                attempt = self.ledger.key(digest, previous["id"])
            else:
                attempt = digest
            if command is not None and db.execute(
                "SELECT 1 FROM site_actions WHERE case_id=? AND server=? AND binding=? "
                "AND requester=? AND state IN ('proposed','sending','unknown')",
                (case, server, binding, actor),
            ).fetchone():
                raise ValueError("此人员在该绑定已有未处理的命令，请先审阅或核查")
            ident = self.ledger.key(case,server,binding,attempt)
            deadline = time.time() + 900
            assignment = None
            if request_id:
                worker = db.execute("SELECT id FROM deliveries WHERE case_id=? AND request_id=? AND agent=? "
                                    "AND kind='delegation' AND terminal IS NULL", (case, request_id, actor)).fetchone()
                assignment = worker["id"] if worker else None
            db.execute(
                "INSERT INTO site_actions(id,case_id,server,binding,digest,state,requester,plan_digest,valid_until,"
                "sandbox_command,expected,scope,assignment) VALUES(?,?,?,?,?,'proposed',?,?,?,?,?,?,?)",
                (ident,case,server,binding,attempt,actor,digest,deadline,command,expected,entry["scope"],assignment),
            )
            self.ledger.event(db,case,self.ledger.key(case,"intake"),"action.proposed",
                              {"id":ident,"by":actor,"valid_until":deadline,"reassessment":reassessment,"scope":entry["scope"],"description":entry["description"],
                               **({"command": entry["arguments"]["command"], "command_required": command is not None} if config.get("provider_kind") == "adx" and entry["method"] == "command_run" else {}),
                               "supersedes":previous["id"] if previous else None,
                               "decision":entry.get("decision",{}),"server":server,"binding":binding,"expected":expected,
                               "verification":entry.get("verification",{}),"takeover_eligible":not command_action(config, entry)})
            if reviewer:
                self.ledger.event(db, case, self.ledger.key(case, "intake"), "approval.requested",
                                  {"id": ident, "reviewer": reviewer, "requester": actor})
        return ident

    async def execute(self,t,case,actor,ident,recheck,session="internal", *, automatic=None, by_takeover=False):
        with self.ledger.transaction() as db:
            row=db.execute("SELECT * FROM site_actions WHERE id=? AND case_id=?", (ident,case)).fetchone()
            if not row:
                raise KeyError("Unknown action")
            if self._expire(db, row) or row["state"] == "expired":
                return {"state": "expired", "id": ident}
            if row["sandbox_command"] is not None and row["requester"] == actor:
                raise PermissionError("自拟命令须由另一名有审批权的值班人批准")
            config,a,digest=self.saved_plan(t,case,row)
            if digest!=(row["plan_digest"] or row["digest"]):
                raise PermissionError("动作配置已变化，请重新生成提案")
            if by_takeover:
                self.require_takeover_execution(db, case, actor, config, a, sandbox_command=row["sandbox_command"])
            else:
                self.require_auto(db, case)
                if automatic is None:
                    self.require_edit(db, case, actor, session)
            if row["state"]!="proposed":
                return {"state":row["state"],"id":ident}
            policy = evidence_policy(a)
            unresolved = db.execute("SELECT 1 FROM site_actions a JOIN cases c ON c.id=a.case_id "
                                    "WHERE c.tenant=? AND a.id<>? AND a.state IN ('unknown','sending') AND "
                                    "(a.scope=? OR (a.scope IS NULL AND a.case_id=? AND a.server=? AND a.binding=?))",
                                    (t,ident,a["scope"],case,row["server"],row["binding"])).fetchone()
            if unresolved:
                raise PermissionError("该现场对象仍有动作在途或待核查，请先处理原动作")
            if automatic is not None:
                proof = automatic(db, t, case, ident, config, a)
                self.ledger.event(db,case,self.ledger.key(case,"intake"),"action.auto_authorized",
                                  {"id":ident,"receipt_seq":proof,"scope":a["scope"],"by":actor})
            db.execute("UPDATE site_actions SET state='sending',approver=? WHERE id=?", (actor,ident))
            self.ledger.event(db,case,self.ledger.key(case,"intake"),"action.approved",{"id":ident,"by":actor,"dispatch_journal":True,
                               "via":"takeover" if by_takeover else "policy" if automatic else "approval"})
        original = None
        summary = None
        dispatched = False
        running = None
        background = command_action(config, a) and a["arguments"].get("background_receipt") is True
        try:
            async with asyncio.timeout(60), connected(config) as client:
                recheck()
                if self.saved_plan(t,case,row)[2]!=digest:
                    raise PermissionError("动作绑定已变更")
                arguments = dict(a["arguments"])
                if a.get("action_id_argument"):
                    arguments[a["action_id_argument"]] = ident
                with self.ledger.transaction() as db:
                    if row["valid_until"] <= time.time():
                        db.execute("UPDATE site_actions SET state='expired' WHERE id=?", (ident,))
                        self.ledger.event(db, case, self.ledger.key(case, "intake"), "action.expired", {"id": ident})
                        return {"state": "expired", "id": ident}
                    if by_takeover:
                        self.require_takeover_execution(db, case, actor, config, a, sandbox_command=row["sandbox_command"])
                    else:
                        self.require_auto(db, case)
                        if automatic is None:
                            self.require_edit(db, case, actor, session)
                        else:
                            automatic(db, t, case, ident, config, a)
                    if background:
                        now = time.time()
                        db.execute("INSERT INTO background_commands(action_id,assignment,deadline,next_check) VALUES(?,?,?,?)",
                                   (ident, row["assignment"], now + 360, now))
                    self.ledger.event(db,case,self.ledger.key(case,"intake"),"action.dispatching",{"id":ident})
                dispatched = True
                result=await client.call_tool(a["method"],arguments=arguments)
                receipt=result.model_dump(mode="json",by_alias=True,exclude_none=True)
                acknowledgement = a.get("acknowledgement", [])
                contract = a.get("reconciliation", {})
                if acknowledgement and contract.get("id_path") and contract.get("scope_path"):
                    acknowledgement = [*acknowledgement, {"path": contract["id_path"], "equals": ident},
                                       {"path": contract["scope_path"], "equals": a["scope"]}]
                acknowledged = not result.isError and matches(receipt, acknowledgement)
                state = "executed" if acknowledged else "unknown"
                if not acknowledged and self.not_executed(receipt, a, ident):
                    state = "not_executed"
                if command_action(config, a):
                    result = command_result(receipt, ident, a["scope"])
                    if result is None:
                        state = "unknown"
                        snapshot = command_snapshot(receipt, ident, a["scope"]) if background else None
                        if snapshot and snapshot.get("status") in {"RUNNING", "PENDING"}:
                            running = snapshot["status"]
                    else:
                        state = "executed" if result.get("exit_code") == 0 else "failed"
                        summary = summarize_command(result, policy is None)
                if policy is not None:
                    encoded = json.dumps(receipt, ensure_ascii=False).encode()
                    if len(encoded) > 512000:
                        raise ValueError("Receipt is too large")
                    shared, original = shared_receipt(receipt, encoded, policy)
                    receipt = {"restricted_original": True, "sha256": hashlib.sha256(encoded).hexdigest(),
                               "result": shared}
        except PermissionError:
            state = "unknown" if dispatched else "denied"
            receipt = {"never_dispatched": not dispatched,
                       "reason": "permission error after dispatch" if dispatched else "authorization changed before dispatch"}
        except Exception as exc:
            state = "unknown" if dispatched else "denied"
            receipt = {"reason": type(exc).__name__, "never_dispatched": not dispatched}
        with self.ledger.transaction() as db:
            db.execute("UPDATE site_actions SET state=?,receipt=? WHERE id=?", (state,json.dumps(receipt),ident))
            if running:
                self.record_background_running(db, case, ident, a["scope"], running)
            else:
                self.record_outcome(db, case, row, a, state, receipt, summary, original)
        return {"state":state,"id":ident, **({"command_status": running} if running else {})}

    def record_outcome(self, db, case, row, action, state, receipt, summary=None, original=None):
        ident = row["id"]
        self.ledger.event(db, case, self.ledger.key(case, "intake"), "action." + state,
                          {"id": ident, "receipt": receipt, "command_result": summary}, original=original)
        if summary is not None:
            chief, roster = db.execute("SELECT chief,roster FROM cases WHERE id=?", (case,)).fetchone()
            requester = row["requester"]
            worker = requester if requester in json.loads(roster) else chief
            assignment = db.execute("SELECT id,agent,conversation FROM deliveries WHERE id=? AND case_id=?",
                                    (row["assignment"], case)).fetchone()
            message = (f"ADX 动作 {ident} 已结束（退出码 {summary['exit_code']}）。"
                       "把以下受限回执作为现场证据，按需调用 read_case_input 核对本案执行记录。\n"
                       + json.dumps(summary, ensure_ascii=False))
            if not (self.ledger.closure(db, case) or db.execute(
                    "SELECT 1 FROM site_takeovers WHERE case_id=?", (case,)).fetchone()):
                self.ledger.enqueue(db, case, self.ledger.key(ident, "result"),
                                    assignment["agent"] if assignment else worker,
                                    assignment["conversation"] if assignment else (
                                        case if worker == chief else self.ledger.key(case, worker, "command-results")),
                                    message, assignment["id"] if assignment else None, "command_result", "ADX 执行回执",
                                    {"kind": "adx.command_result", "id": ident})
        verification = action.get("verification", {})
        if state == "executed" and verification.get("checks") and verification.get("server") and verification.get("binding"):
            chief, roster = db.execute("SELECT chief,roster FROM cases WHERE id=?", (case,)).fetchone()
            eligible = sorted((set(verification.get("employees", [])) & set(json.loads(roster))) - {row["requester"]})
            if eligible:
                message = (
                    f"现场动作 {action['description']} 已收到执行回执（{ident}）。"
                    "请安排独立复验，委派下面列出的员工读取新的现场证据，并提交验证报告。"
                    f"员工 ID：{', '.join(eligible)}。"
                    f"复验绑定：{verification['server']}/{verification['binding']}。"
                )
                self.ledger.enqueue(db, case, self.ledger.key(ident, "verify"), chief, case,
                                    message, None, "followup", "现场执行回执",
                                    {"kind": "action.verify", "id": ident})

    @staticmethod
    def not_executed(receipt, action, ident):
        contract = action.get("reconciliation", {})
        checks = contract.get("not_executed_checks")
        return bool(checks and contract.get("id_path") and contract.get("scope_path") and matches(receipt, [
            *checks, {"path": contract["id_path"], "equals": ident},
            {"path": contract["scope_path"], "equals": action["scope"]},
        ]))

    def resolve_manually(self, tenant, case, actor, ident, outcome, source, reason, evidence_seq=None):
        """Record an operator's review of an external operation record, never replay the write."""
        source, reason = source.strip(), reason.strip()
        if not source or not reason:
            raise ValueError("请填写外部原始记录编号和核查依据")
        with self.ledger.transaction() as db:
            self.ledger.require_open(db, case)
            row = db.execute("SELECT a.* FROM site_actions a JOIN cases c ON c.id=a.case_id "
                             "WHERE a.id=? AND a.case_id=? AND c.tenant=?", (ident,case,tenant)).fetchone()
            if not row:
                raise KeyError(ident)
            if row["state"] != "unknown":
                raise ValueError("仅可人工核查结果未知的原动作")
            if outcome != "unknown" and db.execute(
                    "SELECT 1 FROM background_commands WHERE action_id=? AND running_reported=1 AND deadline>?",
                    (ident, time.time())).fetchone():
                raise ValueError("沙箱后台命令还在跟踪中，请等待同一编号的退出回执")
            proposal = db.execute("SELECT payload FROM events WHERE case_id=? AND kind='action.proposed' "
                                  "AND json_extract(payload,'$.id')=?", (case,ident)).fetchone()
            if not proposal:
                raise ValueError("缺少原审批计划")
            action = json.loads(proposal[0])
            if outcome != "unknown":
                raise ValueError("人工说明仅记录线索。请按原动作编号和对象取回经配置的外部回执确认结果")
            if evidence_seq is not None:
                evidence = db.execute("SELECT payload FROM events WHERE seq=? AND case_id=? AND "
                                      "kind IN ('evidence.collected','action.checked')", (evidence_seq,case)).fetchone()
                if not evidence or json.loads(evidence[0]).get("scope") != action["scope"]:
                    raise ValueError("证据编号须对应本案同一现场对象")
            receipt = {"id":ident,"scope":action["scope"],"actor":actor,"outcome":outcome,
                       "source":source,"reason":reason,"evidence_seq":evidence_seq,"manual":True}
            self.ledger.event(db,case,self.ledger.key(case,"intake"),"action.manual_review",receipt)
            return {"id":ident,"state":"unknown"}

    def record_background_running(self, db, case: str, ident: str, scope: str, status: str) -> None:
        changed = db.execute("UPDATE background_commands SET running_reported=1 "
                             "WHERE action_id=? AND running_reported=0", (ident,)).rowcount
        if changed:
            assignment = db.execute("SELECT assignment FROM background_commands WHERE action_id=?", (ident,)).fetchone()[0]
            self.ledger.event(db, case, assignment or self.ledger.key(case, "intake"), "action.background_started",
                              {"id": ident, "scope": scope, "status": status, "assignment": assignment})

    async def poll_background(self) -> None:
        with self.ledger.transaction() as db:
            now = time.time()
            rows = db.execute("""SELECT b.action_id,b.deadline,a.case_id,c.tenant FROM background_commands b
                JOIN site_actions a ON a.id=b.action_id JOIN cases c ON c.id=a.case_id
                WHERE a.state='unknown' AND b.next_check<=? ORDER BY b.next_check LIMIT 8""", (now,)).fetchall()
            due = []
            for row in rows:
                if now >= row["deadline"]:
                    self.ledger.event(db, row["case_id"], self.ledger.key(row["case_id"], "intake"),
                                      "action.background_unconfirmed", {"id": row["action_id"]})
                    next_check = float("inf")
                else:
                    due.append(row)
                    next_check = now + 5
                db.execute("UPDATE background_commands SET next_check=? WHERE action_id=?",
                           (next_check, row["action_id"]))
        await asyncio.gather(*(self.poll_command(row) for row in due))

    async def poll_command(self, row) -> None:
        try:
            await self.reconcile(row["tenant"], row["case_id"], "adx-background", row["action_id"],
                                 lambda: None, background_poll=True)
        except (KeyError, PermissionError, ValueError):
            # The connector's current binding may have changed. Never use the old grant.
            return

    async def reconcile(self, tenant, case, actor, ident, recheck, *, background_poll: bool = False):
        """Query the registered read-only operation journal for one exact command."""
        with self.ledger.transaction() as db:
            row = db.execute("SELECT * FROM site_actions WHERE case_id=? AND id=?", (case, ident)).fetchone()
            if not row:
                raise KeyError("Unknown action")
            if row["state"] != "unknown":
                return {"id": ident, "state": row["state"]}
        config, action, digest = self.saved_plan(tenant, case, row)
        if digest != (row["plan_digest"] or row["digest"]):
            raise PermissionError("此提案的现场配置已改变")
        contract = action.get("reconciliation", {})
        eligible = case_entries(row["server"], config, "reads", case, self.ledger.site_signatures(tenant,case))
        reads = [r for r in eligible.values() if r["id"] == contract.get("read_binding")
                 and r.get("scope") == action["scope"]]
        is_adx = command_action(config, action)
        if is_adx:
            query = {"id": "command-status", "method": "command_status",
                     "arguments": {"environment_id": action["scope"]}}
            contract = {"id_argument": "command_id"}
        else:
            if (len(reads) != 1 or not action.get("action_id_argument") or not contract.get("id_argument")
                    or not contract.get("id_path") or not contract.get("scope_path") or not contract.get("checks")):
                raise ValueError("站点尚未为此提案配置按动作编号和对象查询的只读回执")
            query = reads[0]
        policy = evidence_policy(action) if is_adx else evidence_policy(query)
        original = None
        if any(binding.get("method") == query["method"] for binding in config.get("actions", [])):
            raise ValueError("对账须使用独立的只读查询方法")
        arguments = {**query.get("arguments", {}), contract["id_argument"]: ident}
        checks = [] if is_adx else [*contract["checks"], {"path": contract["id_path"], "equals": ident},
                                    {"path": contract["scope_path"], "equals": action["scope"]}]
        state_after = None
        summary = None
        running = None
        def check_access():
            recheck()
            current, _, current_digest = self.saved_plan(tenant, case, row)
            if current_digest != digest or (not is_adx and query not in current.get("reads", [])):
                raise PermissionError("现场查询授权已变更")
        proof = {"id": ident, "actor": actor, "server": row["server"], "scope": action["scope"],
                 "binding": query["id"], "method": query["method"]}
        try:
            async with asyncio.timeout(35), connected(config) as client:
                check_access()
                result = await client.call_tool(query["method"], arguments=arguments)
                check_access()
                receipt = result.model_dump(mode="json", by_alias=True, exclude_none=True)
                encoded = json.dumps(receipt, ensure_ascii=False).encode()
                if len(encoded) > 512000:
                    raise ValueError("Receipt is too large")
                shared, original = shared_receipt(receipt, encoded, policy)
                proof.update(receipt=shared, sha256=hashlib.sha256(encoded).hexdigest())
                if original:
                    proof["restricted_original"] = True
                if is_adx:
                    terminal = command_result(receipt, ident, action["scope"])
                    if terminal is not None:
                        state_after = "executed" if terminal.get("exit_code") == 0 else "failed"
                        summary = summarize_command(terminal, policy is None)
                    else:
                        snapshot = command_snapshot(receipt, ident, action["scope"])
                        if snapshot and snapshot.get("status") in {"RUNNING", "PENDING"}:
                            running = snapshot["status"]
                elif not result.isError and matches(receipt, checks):
                    state_after = "executed"
                elif self.not_executed(receipt, action, ident):
                    state_after = "not_executed"
        except PermissionError:
            raise
        except Exception as exc:
            state_after = None
            proof["query_error"] = type(exc).__name__
        check_access()
        with self.ledger.transaction() as db:
            state = db.execute("SELECT state FROM site_actions WHERE id=?", (ident,)).fetchone()[0]
            if state == "unknown" and not self.ledger.closure(db, case):
                if running:
                    self.record_background_running(db, case, ident, action["scope"], running)
                if not background_poll or state_after:
                    self.ledger.event(db, case, self.ledger.key(case, "intake"), "action.checked", proof, original=original)
                if state_after:
                    state = state_after
                    db.execute("UPDATE site_actions SET state=?, receipt=? WHERE id=?", (state, json.dumps(proof), ident))
                    self.record_outcome(db, case, row, action, state,
                                        {"confirmed_by": actor, "query_sha256": proof["sha256"]}, summary)
        return {"id": ident, "state": state, **({"command_status": running} if running else {})}

    def recover(self):
        """A process may have died on either side of an external acknowledgement."""
        with self.ledger.transaction() as db:
            pending = db.execute("SELECT id,case_id,EXISTS(SELECT 1 FROM events e WHERE e.case_id=a.case_id "
                                 "AND e.kind='action.dispatching' AND json_extract(e.payload,'$.id')=a.id) AS dispatched "
                                 ", EXISTS(SELECT 1 FROM events e WHERE e.case_id=a.case_id AND e.kind='action.approved' "
                                 "AND json_extract(e.payload,'$.id')=a.id AND json_extract(e.payload,'$.dispatch_journal')=1) AS journal "
                                 "FROM site_actions a WHERE state='sending'").fetchall()
            for row in pending:
                state = "not_executed" if row["journal"] and not row["dispatched"] else "unknown"
                receipt = {"never_dispatched":state=="not_executed", "reason":"dispatcher restarted"}
                db.execute("UPDATE site_actions SET state=?,receipt=? WHERE id=?",(state,json.dumps(receipt),row["id"]))
                self.ledger.event(db,row["case_id"],self.ledger.key(row["case_id"],"intake"),
                                  "action."+state,{"id":row["id"],**receipt})
