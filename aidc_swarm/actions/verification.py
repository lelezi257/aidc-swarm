"""Check a published postcondition against an independent, scoped and current tool receipt."""

import json

from aidc_swarm.cases.report import render_report


def matches(receipt, checks):
    if not checks:
        return False
    for check in checks:
        value = receipt
        try:
            for part in check["path"]:
                if part == "$json":
                    value = json.loads(value)
                else:
                    value = value[part]
        except (KeyError, TypeError, ValueError, IndexError):
            return False
        if "equals" in check:
            if type(value) is not type(check["equals"]) or value != check["equals"]:
                return False
        elif check.get("nonempty") is True:
            if not isinstance(value, (str, list, dict)) or not value:
                return False
        else:
            return False
    return True


def verify(ledger, tenant, case, actor, *, host_reads=()):
    with ledger.transaction() as db:
        case_row = db.execute(
            "SELECT chief FROM cases WHERE id=? AND tenant=?", (case, tenant)
        ).fetchone()
        if not case_row:
            raise KeyError("Unknown case")
        rows = list(
            db.execute(
                "SELECT e.*,d.agent FROM events e JOIN deliveries d ON d.id=e.delivery "
                "WHERE e.case_id=? ORDER BY seq",
                (case,),
            )
        )

        def last(kind):
            return next((r for r in reversed(rows) if r["kind"] == kind), None)

        unsettled = set()
        for row in rows:
            if row["kind"] in {"action.approved", "action.unknown"}:
                unsettled.add(json.loads(row["payload"])["id"])
            elif row["kind"] in {"action.executed", "action.denied", "action.failed", "action.expired"}:
                unsettled.discard(json.loads(row["payload"])["id"])
        if unsettled:
            raise ValueError("仍有现场动作在途或结果未知，须先逐项核查")
        action = last("action.executed")
        manual = last("case.manual_recovery_recorded")
        if not action and not manual:
            raise ValueError("请先记录现场人工处置或执行经批准的动作")
        baseline = action if action and (not manual or action["seq"] > manual["seq"]) else manual
        is_manual = baseline["kind"] == "case.manual_recovery_recorded"
        if any(r["kind"] in {"action.approved", "action.unknown", "action.failed"}
               and r["seq"] > baseline["seq"] for r in rows):
            raise ValueError("较新的动作仍待现场核对")
        if last("case.closed") and last("case.closed")["seq"] > baseline["seq"]:
            return {"state": "closed"}
        if is_manual and db.execute("SELECT 1 FROM site_actions WHERE case_id=? AND state='proposed'", (case,)).fetchone():
            raise ValueError("本案另有现场提案待处理，请先核对")
        baseline_data = json.loads(baseline["payload"])
        action_id = baseline_data.get("id")
        proposal = baseline_data if is_manual else next(
            (json.loads(r["payload"]) for r in rows if r["kind"] == "action.proposed"
             and json.loads(r["payload"])["id"] == action_id), {})
        required = proposal.get("verification", {})
        if proposal.get("command_required") and not proposal.get("expected"):
            raise ValueError("此自拟命令缺少随审批冻结的预期结果")
        for row in reversed(rows):
            if row["seq"] <= baseline["seq"] or row["kind"] != "evidence.collected":
                continue
            p = json.loads(row["payload"])
            if (
                p.get("evidence_gap")
                or p.get("read_started_after_seq", -1) < baseline["seq"]
                or row["agent"] == proposal.get("by")
                or row["agent"] == case_row["chief"]
                or row["agent"] not in required.get("employees", [])
                or p.get("server") != required.get("server")
                or p.get("binding") != required.get("binding")
                or p.get("scope") != proposal.get("scope")
                or (is_manual and p.get("binding_signature") != required.get("signature"))
            ):
                continue
            value = p.get("result")
            if p.get("restricted_original"):
                stored = db.execute("SELECT content FROM evidence_originals WHERE seq=?", (row["seq"],)).fetchone()
                value = json.loads(stored["content"]) if stored else None
            if matches(value, required.get("checks", [])):
                proof = {
                    **({"mode": "manual", "manual_record": baseline["seq"]} if is_manual else {"action": action_id}),
                    "receipt_seq": row["seq"],
                    "employee": row["agent"],
                    "scope": p["scope"],
                    "digest": p["sha256"],
                    "accepted_by": actor,
                }
                closing_seq = ledger.event(db, case, ledger.key(case, "intake"), "case.closed", proof)
                events = db.execute("SELECT * FROM events WHERE case_id=? AND seq<=? ORDER BY seq",
                                    (case, closing_seq)).fetchall()
                markdown = render_report(case, events, host_reads)
                db.execute("INSERT INTO archived_reports VALUES(?,?)", (closing_seq, markdown))
                return {"state": "closed", **proof}
        raise ValueError("尚无符合提案验收条件的独立复验回执")


def close_diagnosis(ledger, tenant, case, actor, reason, *, host_reads=()):
    """Sign off an incident whose disposition does not depend on a Swarm write."""
    with ledger.transaction() as db:
        if not db.execute("SELECT 1 FROM cases WHERE tenant=? AND id=?", (tenant, case)).fetchone():
            raise KeyError("Unknown case")
        if ledger.closure(db, case):
            return {"state": "closed"}
        if db.execute("SELECT 1 FROM site_actions WHERE case_id=? AND state IN "
                      "('proposed','sending','unknown','executed','failed')", (case,)).fetchone():
            raise ValueError("本案有现场提案或已下发动作，请先处理，不能按无现场动作结案")
        if db.execute("SELECT 1 FROM deliveries WHERE case_id=? AND terminal IS NULL", (case,)).fetchone():
            raise ValueError("请等待员工汇报完成再结案")
        if db.execute("SELECT 1 FROM events WHERE case_id=? AND kind='case.manual_recovery_recorded'", (case,)).fetchone():
            raise ValueError("已记录现场人工处置，请核对独立复验后结案")
        proof = {"mode": "diagnosis", "accepted_by": actor, "reason": reason}
        seq = ledger.event(db, case, ledger.key(case, "intake"), "case.closed", proof)
        events = db.execute("SELECT * FROM events WHERE case_id=? AND seq<=? ORDER BY seq",
                            (case, seq)).fetchall()
        db.execute("INSERT INTO archived_reports VALUES(?,?)", (seq, render_report(case, events, host_reads)))
        return {"state": "closed", **proof}
