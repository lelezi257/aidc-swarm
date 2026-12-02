import json

import pytest

from jiuwenswarm.server.aidc.artifacts import evidence_policy, shared_receipt
from jiuwenswarm.server.aidc.cases import CaseLedger


def test_protected_projection_and_case_scoped_original(tmp_path):
    ledger=CaseLedger(tmp_path/"case.db")
    case=ledger.open("west","web","a","read","chief",{})
    other=ledger.open("west","web","b","read","chief",{})
    key=ledger.key(case,"intake")
    ledger.accepted(key,"r")
    body={"content":[{"text":json.dumps({"state":"ok","line":"private detail","nested":{"serial":"secret"}})}]}
    encoded=json.dumps(body).encode()
    policy=evidence_policy({"original_grant":"raw:log","summary_fields":{
        "state":["content",0,"text","$json","state"],"nested":["content",0,"text","$json","nested"]}})
    public,private=shared_receipt(body,encoded,policy)
    ledger.evidence("west","r","chief",{"result":public,"restricted_original":True},original=private)
    row=ledger.history("west",case)[-1]
    assert json.loads(row["payload"])["result"]=={"state":"ok"}
    assert ledger.original("west",case,row["seq"],["raw:log"])==encoded
    with pytest.raises(PermissionError):
        ledger.original("west",case,row["seq"],[])
    for tenant,incident in [("west",other),("east",case)]:
        with pytest.raises(KeyError):
            ledger.original(tenant,incident,row["seq"],["raw:log"])
    for invalid in [{"summary_fields":{}},{"original_grant":""},{"original_grant":"g","summary_fields":{"a":[None]}}]:
        with pytest.raises(ValueError):
            evidence_policy(invalid)
