"""Incident/source isolation, durable return to chief, and concurrent redelivery."""
from concurrent.futures import ThreadPoolExecutor

import pytest

from jiuwenswarm.server.aidc.cases import CaseLedger


def test_replay_survives_restart_and_only_chief_can_delegate(tmp_path):
    ledger = CaseLedger(tmp_path / "cases.db")
    def submit(_):
        return ledger.open("west", "alert", "a1", "slow reads", "chief", {"io": {"version": "v1"}})
    with ThreadPoolExecutor(5) as pool:
        results = list(pool.map(submit, range(8)))
    assert len(set(results)) == 1
    case_id = results[0]
    assert ledger.history("east", case_id) == []
    with pytest.raises(ValueError):
        ledger.open("west", "alert", "a1", "different body", "chief", {})
    turn, = ledger.outstanding()
    ledger.accepted(turn["id"], "r1")
    assert ledger.bind_execution("west", turn["id"], "chief", "r1", "v1")
    for tenant, worker in [("east","io"), ("west","unknown")]:
        with pytest.raises(PermissionError):
            ledger.delegate(tenant, "r1", "chief", worker, "check queue")
    child = ledger.delegate("west","r1","chief","io","check queue")
    assert child == ledger.delegate("west","r1","chief","io","check queue")
    with pytest.raises(PermissionError):
        ledger.bind_execution("west",child,"io","r2","v2")
    assert not ledger.bind_execution("west",child,"io","r2","v1")
    with pytest.raises(PermissionError):
        ledger.delegate("west","r2","io","io","check queue")
    ledger.ended(turn["id"],"completed",["waiting"])
    ledger = CaseLedger(tmp_path / "cases.db")
    ledger.ended(child,"completed",[])
    ledger.ended(child,"completed",[])
    delivery, = ledger.outstanding()
    assert delivery["conversation"] == case_id
    assert delivery["agent"] == "chief"
    assert '"missing_report": true' in delivery["text"]
    assert [r["kind"] for r in ledger.history("west",case_id)].count("report.queued") == 1


def test_new_message_key_is_scoped_to_case_and_tenant(tmp_path):
    ledger = CaseLedger(tmp_path / "cases.db")
    case_id = ledger.open("west","web","u1","goal","chief",{})
    key = ledger.reply("west",case_id,"123","question")
    assert key == ledger.reply("west",case_id,"123","question")
    with pytest.raises(ValueError):
        ledger.reply("west",case_id,"123","conflict")
    with pytest.raises(KeyError):
        ledger.reply("east",case_id,"123","question")


def test_case_membership_can_be_revoked_only_by_its_owner(tmp_path):
    ledger = CaseLedger(tmp_path / "cases.db")
    case = ledger.open("west", "web", "u1", "check", "chief", {}, "alice")
    ledger.share("west", case, "alice", "bob", "edit")
    assert ledger.level("west", case, "bob") == "edit"
    assert ledger.level("east", case, "bob") is None
    with pytest.raises(PermissionError):
        ledger.share("west", case, "bob", "eve", "edit")
    ledger.share("west", case, "alice", "bob", "none")
    assert ledger.level("west", case, "bob") is None
