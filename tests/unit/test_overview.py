from aidc_swarm.actions.actions import Actions
from aidc_swarm.cases.cases import CaseLedger
from aidc_swarm.cases.overview import overview


def test_overview_shows_current_owner_unknown_writes_and_only_visible_cases(tmp_path):
    ledger=CaseLedger(tmp_path/"db")
    Actions(ledger)
    a=ledger.open("west","web","a","A","chief",{},"lead")
    b=ledger.open("west","web","b","B","chief",{},"someone-else")
    ledger.open("east","web","a","east-only","chief",{},"lead")
    key=ledger.key(a,"intake")
    ledger.accepted(key,"req")
    ledger.waiting(key,"confirmation")
    ledger.evidence("west","req","chief",{"scope":"vol-A","result":{"line":"never-project-raw"}})
    with ledger.transaction() as db:
        db.execute("INSERT INTO site_actions(id,case_id,server,binding,digest,state,requester) "
                   "VALUES ('op',?,'s','restart','d','unknown','lead')",(a,))
    row,=overview(ledger,"west","lead",False)
    assert (row["id"],row["owner"],row["mine"],row["waiting"],row["unsettled"])==(a,"lead",True,True,1)
    assert row["unknown_action"] == "op" and not row["can_approve"]
    assert row["scope"]==["vol-A"] and "never-project-raw" not in str(row)
    ledger.ended(key,"completed",["done"])
    assert not overview(ledger,"west","lead",False)[0]["waiting"]
    assert set(r["id"] for r in overview(ledger,"west","admin",True))=={a,b}


def test_overview_keeps_role_and_handoff_eligibility_separate(tmp_path):
    ledger = CaseLedger(tmp_path / "db")
    Actions(ledger)
    case = ledger.open("west", "web", "case", "Investigate", "chief", {}, "lead")
    ledger.share("west", case, "lead", "observer", "view")
    ledger.handoff("west", case, "lead", "relief", "Pending action, check the original ID.")

    def row(member, *, editable_role=True, approval_grant=True):
        return overview(ledger, "west", member, False,
                        editable_role=editable_role, approval_grant=approval_grant)[0]

    assert row("lead")["can_approve"]
    assert not row("lead", approval_grant=False)["can_approve"]
    assert not row("observer")["can_approve"]
    assert not row("relief")["editable"]
    assert row("relief")["can_accept_handoff"]
    assert not row("relief", editable_role=False)["can_accept_handoff"]
    assert not row("observer")["can_accept_handoff"]
