"""Record a human action and request evidence from a separate verifier."""
from __future__ import annotations

import json

from aidc_swarm.site.connectors import configured
from aidc_swarm.site.site_scope import case_entries, signature


def verification_options(ledger, tenant, case):
    signatures = ledger.site_signatures(tenant, case)
    return [
        {"server": server, "binding": row["id"], "scope": row["scope"], "signature": signature(server, config, "reads", row),
         "employees": row["employees"], "checks": row["manual_checks"]}
        for server, config in configured(tenant).items()
        for row in case_entries(server, config, "reads", case, signatures).values()
        if row.get("manual_checks") and row.get("employees") and not row.get("after_action")
    ]


def record(ledger, tenant, case, actor, reason, selection):
    if not reason or len(reason) > 2000:
        raise ValueError("请记录明确的人工处置情况，最多 2000 字")
    options = verification_options(ledger, tenant, case)
    required = next((row for row in options if row["signature"] == selection), None)
    if not required:
        raise ValueError("复验绑定已变更，请重新选择本案授权的独立复验")
    with ledger.transaction() as db:
        incident = db.execute("SELECT chief FROM cases WHERE tenant=? AND id=?", (tenant, case)).fetchone()
        if not incident:
            raise KeyError("Unknown case")
        ledger.require_open(db, case)
        if not db.execute("SELECT 1 FROM members WHERE case_id=? AND principal=? AND level='owner'",
                          (case, actor)).fetchone():
            raise PermissionError("由本案负责人记录现场人工处置")
        if db.execute("SELECT 1 FROM site_actions WHERE case_id=? AND state IN "
                      "('proposed','sending','unknown','executed','failed')", (case,)).fetchone():
            raise ValueError("本案还有 Swarm 处置记录待核对，请先处理提案或已下发动作")
        material = {"by": actor, "reason": reason, "scope": required["scope"], "verification": required}
        prior = db.execute("SELECT seq,payload FROM events WHERE case_id=? AND kind='case.manual_recovery_recorded' "
                           "ORDER BY seq DESC LIMIT 1", (case,)).fetchone()
        if prior and json.loads(prior["payload"]) == material:
            return {"state": "manual_recorded", "record_seq": prior["seq"]}
        seq = ledger.event(db, case, ledger.key(case, "intake"), "case.manual_recovery_recorded", material)
        instruction = ("值班员已提交人工处置记录 #" + str(seq) + "。请派独立复验员工用当前授权绑定 "
                       + required["server"] + "/" + required["binding"] + " 对 " + required["scope"]
                       + " 重新发起业务验证，回报证据编号和原故障的恢复情况。此轮只取证。")
        ledger.enqueue(db, case, ledger.key(case, "manual-recovery", str(seq)), incident["chief"], case,
                       instruction, None, "followup", actor)
        return {"state": "manual_recorded", "record_seq": seq}
