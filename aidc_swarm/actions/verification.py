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


def verification_receipt(db, case, chief):
    """Find a receipt the normal sign-off endpoint would accept."""
    rows = list(
        db.execute(
            "SELECT e.*,d.agent FROM events e JOIN deliveries d ON d.id=e.delivery "
            "WHERE e.case_id=? AND (e.kind LIKE 'action.%' OR e.kind IN ('case.closed','evidence.collected')) "
            "ORDER BY seq", (case,),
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
    if not action:
        raise ValueError("没有已执行的现场动作")
    action_id = json.loads(action["payload"])["id"]
    if any(
        r["kind"] in {"action.approved", "action.unknown", "action.failed"}
        and r["seq"] > action["seq"]
        for r in rows
    ):
        raise ValueError("较新的动作仍待现场核对")
    if last("case.closed") and last("case.closed")["seq"] > action["seq"]:
        return None
    proposal = next(
        (
            json.loads(r["payload"])
            for r in rows
            if r["kind"] == "action.proposed"
            and json.loads(r["payload"])["id"] == action_id
        ),
        {},
    )
    required = proposal.get("verification", {})
    if proposal.get("command_required") and not proposal.get("expected"):
        raise ValueError("此自拟命令缺少随审批冻结的预期结果")
    for row in reversed(rows):
        if row["seq"] <= action["seq"] or row["kind"] != "evidence.collected":
            continue
        p = json.loads(row["payload"])
        if (
            not p.get("sha256")
            or p.get("evidence_gap")
            or p.get("read_started_after_seq", -1) < action["seq"]
            or row["agent"] == proposal.get("by")
            or row["agent"] == chief
            or row["agent"] not in required.get("employees", [])
            or p.get("server") != required.get("server")
            or p.get("binding") != required.get("binding")
            or p.get("scope") != proposal.get("scope")
        ):
            continue
        value = p.get("result")
        if p.get("restricted_original"):
            stored = db.execute("SELECT content FROM evidence_originals WHERE seq=?", (row["seq"],)).fetchone()
            value = json.loads(stored["content"]) if stored else None
        if matches(value, required.get("checks", [])):
            return {
                "action": action_id,
                "receipt_seq": row["seq"],
                "employee": row["agent"],
                "scope": p["scope"],
                "digest": p["sha256"],
            }
    raise ValueError("尚无符合提案验收条件的独立复验回执")


def verify(ledger, tenant, case, actor, *, host_reads=()):
    with ledger.transaction() as db:
        case_row = db.execute(
            "SELECT chief FROM cases WHERE id=? AND tenant=?", (case, tenant),
        ).fetchone()
        if not case_row:
            raise KeyError("Unknown case")
        proof = verification_receipt(db, case, case_row["chief"])
        if proof is None:
            return {"state": "closed"}
        proof["accepted_by"] = actor
        closing_seq = ledger.event(db, case, ledger.key(case, "intake"), "case.closed", proof)
        events = db.execute("SELECT * FROM events WHERE case_id=? AND seq<=? ORDER BY seq",
                            (case, closing_seq)).fetchall()
        markdown = render_report(case, events, host_reads)
        db.execute("INSERT INTO archived_reports VALUES(?,?)", (closing_seq, markdown))
        return {"state": "closed", **proof}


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
        proof = {"mode": "diagnosis", "accepted_by": actor, "reason": reason}
        seq = ledger.event(db, case, ledger.key(case, "intake"), "case.closed", proof)
        events = db.execute("SELECT * FROM events WHERE case_id=? AND seq<=? ORDER BY seq",
                            (case, seq)).fetchall()
        db.execute("INSERT INTO archived_reports VALUES(?,?)", (seq, render_report(case, events, host_reads)))
        return {"state": "closed", **proof}
