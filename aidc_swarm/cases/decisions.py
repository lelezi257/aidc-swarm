"""Case decisions used by the shared conversation, shift handoff and operator workspace."""
from __future__ import annotations

import json
import time


def snapshot(db, case):
    rows=db.execute("SELECT seq,kind,payload,at FROM events WHERE case_id=? AND "
                    "(kind LIKE 'action.%' OR kind LIKE 'observation.%' OR kind='case.closed' "
                    "OR kind='approval.requested') ORDER BY seq",(case,))
    actions={}
    observation=None
    closed=False
    for event in rows:
        kind=event["kind"]
        payload=json.loads(event["payload"])
        if kind in {"action.proposed","action.approved","action.unknown","action.executed","action.denied","action.failed","action.expired","action.rejected","action.not_executed"} and payload.get("id"):
            action=actions.setdefault(payload["id"],{"id":payload["id"]})
            action.update({k:payload[k] for k in ("scope","description","binding","by","reason","valid_until") if k in payload})
            action["state"]=kind.split(".",1)[1]
            if kind!="action.unknown":
                action.pop("background_status", None)
            action["seq"]=event["seq"]
            if kind=="action.executed":
                closed=False
        elif kind=="action.background_started":
            action=actions.setdefault(payload["id"],{"id":payload["id"]})
            action.update(state="unknown", background_status=payload["status"], seq=event["seq"])
        elif kind=="action.background_unconfirmed" and payload.get("id") in actions:
            actions[payload["id"]].pop("background_status", None)
        elif kind=="approval.requested" and payload.get("id") in actions:
            actions[payload["id"]]["reviewer"]=payload["reviewer"]
        elif kind=="observation.scheduled":
            observation=payload
        elif kind=="observation.due" and observation:
            observation={**observation,"due":True}
        elif kind=="case.closed":
            closed=True
    pending=[dict(r) for r in db.execute("SELECT agent,request_id FROM deliveries WHERE case_id=? AND kind='delegation' AND terminal IS NULL",(case,))]
    gaps=[dict(r) for r in db.execute("""SELECT seq,kind FROM events WHERE case_id=? AND
            (kind='evidence.failed' OR (kind='evidence.collected' AND json_extract(payload,'$.evidence_gap') IS NOT NULL)
            OR (kind='host.ended' AND json_extract(payload,'$.missing_report')=1)) ORDER BY seq DESC LIMIT 5""",(case,))]
    return {"pending_assignments":pending,"recorded_gaps":gaps,"actions":list(actions.values()),"observation":observation,"closed":closed,
            "unknown_action_ids":[a["id"] for a in actions.values() if a["state"] in ("approved","unknown")]}


def observe(ledger, case, member, deadline, condition):
    with ledger.transaction() as db:
        ledger.require_open(db,case)
        if deadline<=time.time():
            raise ValueError("请选择未来的复查时间")
        payload={"owner":member,"deadline":deadline,"condition":condition}
        ledger.event(db,case,ledger.key(case,"intake"),"observation.scheduled",payload)
        db.execute("INSERT INTO duty_observations VALUES(?,?,0) ON CONFLICT(case_id) DO UPDATE SET "
                   "deadline=excluded.deadline,due=0",(case,deadline))
    return payload


def request_review(ledger, case, member, action, reviewer):
    with ledger.transaction() as db:
        ledger.require_open(db,case)
        row = db.execute("SELECT requester,sandbox_command FROM site_actions WHERE case_id=? AND id=? AND state='proposed'",
                         (case, action)).fetchone()
        if row is None:
            raise ValueError("该提案已失效")
        if row["sandbox_command"] is not None and row["requester"] == reviewer:
            raise PermissionError("自拟命令须交给另一名有审批权的值班人")
        previous=db.execute("SELECT payload FROM events WHERE case_id=? AND kind='approval.requested' AND "
                            "json_extract(payload,'$.id')=? ORDER BY seq DESC LIMIT 1",(case,action)).fetchone()
        payload={"id":action,"reviewer":reviewer,"requester":member}
        if not previous or json.loads(previous[0])!=payload:
            ledger.event(db,case,ledger.key(case,"intake"),"approval.requested",payload)
    return payload
