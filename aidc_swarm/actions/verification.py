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


class VerificationFailure(ValueError):
    def __init__(self, message, seq):
        super().__init__(message)
        self.seq = seq


def verification_progress(db, case, chief, *, attempts=None):
    try:
        proof = verification_receipt(db, case, chief, outcomes=attempts)
    except VerificationFailure as exc:
        return {"state":"failed","seq":exc.seq,"message":str(exc)}
    except ValueError as exc:
        return {"state":"pending","message":str(exc)}
    return {"state":"passed","seq":proof["receipt_seq"]} if proof else {"state":"pending"}


def verification_receipt(db, case, chief, *, outcomes=None):
    """Find a receipt the normal sign-off endpoint would accept."""
    rows = list(
        db.execute(
            "SELECT e.*,d.agent FROM events e JOIN deliveries d ON d.id=e.delivery "
            "WHERE e.case_id=? AND (e.kind LIKE 'action.%' OR e.kind IN ("
            "'case.closed','case.manual_recovery_recorded','evidence.collected','evidence.failed')) ORDER BY seq",
            (case,),
        )
    )

    def last(kind):
        return next((r for r in reversed(rows) if r["kind"] == kind), None)

    unsettled = set()
    for row in rows:
        if row["kind"] in {"action.approved", "action.unknown"}:
            unsettled.add(json.loads(row["payload"])["id"])
        elif row["kind"] in {"action.executed", "action.denied", "action.failed", "action.expired", "action.not_executed"}:
            unsettled.discard(json.loads(row["payload"])["id"])
    if unsettled:
        raise ValueError("仍有现场动作在途或结果未知，须先逐项核查")
    action = last("action.executed")
    manual = last("case.manual_recovery_recorded")
    if not action and not manual:
        raise ValueError("请先记录现场人工处置或执行经批准的动作")
    baseline = action if action and (not manual or action["seq"] > manual["seq"]) else manual
    is_manual = baseline["kind"] == "case.manual_recovery_recorded"
    if any(r["kind"] == "action.failed" and r["seq"] > baseline["seq"] for r in rows):
        raise ValueError("较新的动作仍待现场核对")
    if last("case.closed") and last("case.closed")["seq"] > baseline["seq"]:
        return None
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
    attempts = []
    for row in rows:
        if row["seq"] <= baseline["seq"] or row["kind"] not in {"evidence.collected", "evidence.failed"}:
            continue
        receipt = json.loads(row["payload"])
        started = receipt.get("read_started_after_seq")
        if started is None and row["kind"] == "evidence.failed":
            # Receipts from older connectors record only when the failure arrived.
            started = row["seq"]
        if (
            started is None
            or started < baseline["seq"]
            or row["agent"] == proposal.get("by")
            or row["agent"] == chief
            or row["agent"] not in required.get("employees", [])
            or receipt.get("server") != required.get("server")
            or receipt.get("binding") != required.get("binding")
            or receipt.get("scope") != proposal.get("scope")
            or (is_manual and receipt.get("binding_signature") != required.get("signature"))
        ):
            continue
        attempts.append((started, row["seq"], row["kind"], row["agent"], receipt))
    if not attempts:
        raise ValueError("尚无符合提案验收条件的独立复验回执")
    def failure(attempt):
        _, seq, kind, _, receipt = attempt
        if kind == "evidence.failed":
            return f"最新一次独立复验未取得现场回执（#{seq}）。请在原工单重新取证后结案。"
        if receipt.get("evidence_gap") or not receipt.get("sha256"):
            return f"最新一次独立复验存在证据缺口（#{seq}）。请按本案范围补采。"
        value = receipt.get("result")
        if receipt.get("restricted_original"):
            stored = db.execute("SELECT content FROM evidence_originals WHERE seq=?", (seq,)).fetchone()
            value = json.loads(stored["content"]) if stored else None
        if not matches(value, required.get("checks", [])):
            return f"最新一次独立复验未通过本案验收条件（#{seq}）。"
        return None

    latest = max(attempts, key=lambda item: (item[0], item[1]))
    if outcomes is not None:
        for attempt in attempts:
            outcomes[attempt[1]] = "未通过" if failure(attempt) else "通过"
    _, seq, _, employee, receipt = latest
    error = failure(latest)
    if error:
        raise VerificationFailure(error, seq)
    # The verifier may still be assembling and attaching its report after the site tool returns.
    active = db.execute("""
        SELECT 1 FROM events e JOIN deliveries d ON d.id=e.delivery
        WHERE e.case_id=? AND e.seq=? AND d.terminal IS NULL
    """, (case, seq)).fetchone()
    if active:
        raise ValueError(f"独立复验回执（#{seq}）已通过，等待复验员完成回报再结案。")
    return {
        **({"mode": "manual", "manual_record": baseline["seq"]} if is_manual else {"action": action_id}),
        "receipt_seq": seq,
        "employee": employee,
        "scope": receipt["scope"],
        "digest": receipt["sha256"],
    }


def verify(ledger, tenant, case, actor, *, host_reads=()):
    with ledger.transaction() as db:
        case_row = db.execute(
            "SELECT chief FROM cases WHERE id=? AND tenant=?", (case, tenant),
        ).fetchone()
        if not case_row:
            raise KeyError("Unknown case")
        attempts = {}
        proof = verification_receipt(db, case, case_row["chief"], outcomes=attempts)
        if proof is None:
            return {"state": "closed"}
        proof["accepted_by"] = actor
        closing_seq = ledger.event(db, case, ledger.key(case, "intake"), "case.closed", proof)
        events = db.execute("SELECT * FROM events WHERE case_id=? AND seq<=? ORDER BY seq",
                            (case, closing_seq)).fetchall()
        markdown = render_report(case, events, host_reads, attempts=attempts)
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
        if db.execute("SELECT 1 FROM events WHERE case_id=? AND kind='case.manual_recovery_recorded'", (case,)).fetchone():
            raise ValueError("已记录现场人工处置，请核对独立复验后结案")
        proof = {"mode": "diagnosis", "accepted_by": actor, "reason": reason}
        seq = ledger.event(db, case, ledger.key(case, "intake"), "case.closed", proof)
        events = db.execute("SELECT * FROM events WHERE case_id=? AND seq<=? ORDER BY seq",
                            (case, seq)).fetchall()
        db.execute("INSERT INTO archived_reports VALUES(?,?)", (seq, render_report(case, events, host_reads)))
        return {"state": "closed", **proof}
