from jiuwenswarm.server.aidc.actions import Actions
from jiuwenswarm.server.aidc.cases import CaseLedger
from jiuwenswarm.server.aidc.overview import overview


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
    assert row["scope"]==["vol-A"] and "never-project-raw" not in str(row)
    ledger.ended(key,"completed",["done"])
    assert not overview(ledger,"west","lead",False)[0]["waiting"]
    assert set(r["id"] for r in overview(ledger,"west","admin",True))=={a,b}
