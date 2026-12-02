"""A site can drain its queue without dropping inbound alerts or starving other sites."""
import pytest

from jiuwenswarm.server.aidc.cases import CaseLedger
from jiuwenswarm.server.aidc.dispatch_control import DispatchControl


def test_admission_survives_crash_before_submit_and_respects_site_limit(tmp_path):
    ledger = CaseLedger(tmp_path / "cases.db")
    control = DispatchControl(ledger)
    first, second = [ledger.open("west", "alert", key, key, "chief", {}) for key in ("a", "b")]
    east = ledger.open("east", "alert", "a", "a", "chief", {})
    control.configure("west", "admin", 0, False, 1)
    initial = control.ready()
    assert [r["case_id"] for r in initial] == [first, east]
    control.configure("west", "admin", 1, True, 1)
    restored = DispatchControl(CaseLedger(ledger.path))
    assert [r["id"] for r in restored.ready()] == [r["id"] for r in initial]
    ledger.accepted(initial[0]["id"], "host1")
    ledger.ended(initial[0]["id"], "succeeded", ["ok"])
    assert [r["case_id"] for r in restored.ready()] == [east]
    assert restored.status("west") == dict(paused=True, active_limit=1, revision=2,
                                          changed_by="admin", active=0, queued=1)
    with pytest.raises(ValueError):
        restored.configure("west", "other", 1, False, 0)
    restored.configure("west", "admin", 2, False, 1)
    assert [r["case_id"] for r in restored.ready()] == [second, east]


def test_old_accepted_requests_continue_while_paused(tmp_path):
    ledger = CaseLedger(tmp_path / "cases.db")
    first = ledger.open("west", "alert", "a", "a", "chief", {})
    old = ledger.outstanding()[0]
    ledger.accepted(old["id"], "native")
    control = DispatchControl(ledger)
    control.configure("west","admin",0,True,2)
    ledger.open("west", "alert", "b", "b", "chief", {})
    assert [r["case_id"] for r in control.ready()] == [first]
    assert (control.status("west")["active"], control.status("west")["queued"]) == (1,1)


def test_assignment_links_one_worker_turn_to_its_actual_return(tmp_path):
    ledger=CaseLedger(tmp_path/"cases.db")
    case=ledger.open("west","web","a","diagnose","chief",{"w":{"name":"Field engineer","version":"v2"}})
    intake=ledger.outstanding()[0]
    ledger.accepted(intake["id"],"chief-1")
    child=ledger.delegate("west","chief-1","chief","w","check sensor")
    second=ledger.delegate("west","chief-1","chief","w","check disk")
    ledger.accepted(child,"worker-1")
    ledger.ended(child,"completed",["Sensor result"])
    first,other=ledger.assignments("west",case)
    assert (first["employee_name"],first["version"],first["chief_request"])==("Field engineer","v2","chief-1")
    assert first["return_delivery"] and first["return_request"] is None
    ledger.accepted(first["return_delivery"],"chief-2")
    ledger.ended(first["return_delivery"],"completed",["Read the report"])
    first,other=ledger.assignments("west",case)
    assert first["return_request"]=="chief-2" and first["return_outcome"]=="completed"
    assert other["id"]==second and other["return_delivery"] is None and other["request_id"] is None
    with pytest.raises(KeyError):
        ledger.assignments("east",case)
