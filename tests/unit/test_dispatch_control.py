"""A site can drain its queue without dropping inbound alerts or starving other sites."""
import pytest

from aidc_swarm.cases.cases import CaseLedger
from aidc_swarm.cases.dispatch_control import DispatchControl


def test_admission_survives_crash_before_submit_and_respects_site_limit(tmp_path):
    ledger = CaseLedger(tmp_path / "cases.db")
    control = DispatchControl(ledger)
    first, second = [ledger.open("west", "alert", key, key, "chief", {}) for key in ("a", "b")]
    east = ledger.open("east", "alert", "a", "a", "chief", {})
    control.configure("west", "admin", 0, False, 1)
    assert control.ready(admit=False) == []
    initial = control.ready()
    assert control.ready(admit=False) == initial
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


@pytest.mark.asyncio
async def test_case_cannot_grant_host_shell_approval(tmp_path):
    from types import SimpleNamespace
    from unittest.mock import AsyncMock
    from aidc_swarm.agents.runtime import pump_once

    ledger = CaseLedger(tmp_path / "cases.db")
    control = DispatchControl(ledger)
    case = ledger.open("west", "web", "approval", "Read intake", "investigator", {})
    row = control.ready()[0]
    ledger.accepted(row["id"], "worker-request")
    manager = AsyncMock()
    manager.request_view.return_value = SimpleNamespace(state=SimpleNamespace(outcome="paused"),
        approval={"approval_id": "native-permission", "intercepted": [{"tool_name": "bash"}]})
    await pump_once(ledger, manager, control)
    decision = manager.decide_permission_approval.await_args
    assert decision.args == ("native-permission",)
    assert decision.kwargs["decision"] == "reject"
    assert decision.kwargs["target_id"] == row["conversation"]
    assert [e["kind"] for e in ledger.history("west", case)].count("host.denied") == 1
    manager.request_view.return_value.approval = {"approval_id": "denied-tool", "intercepted": [{"tool_name": "other"}]}
    await pump_once(ledger, manager, control)
    assert manager.decide_permission_approval.await_count == 2
    assert [e["kind"] for e in ledger.history("west", case)].count("host.denied") == 2
    assert ledger.history("west", case)[-1]["kind"] == "host.denied"
    manager.request_view.return_value.approval.update(status="expired", intercepted=[{"tool_name": "bash"}])
    await pump_once(ledger, manager, control)
    assert manager.decide_permission_approval.await_count == 2


def test_case_keeps_original_chief_and_worker_versions_on_later_dispatch(tmp_path):
    ledger=CaseLedger(tmp_path/"cases.db")
    dispatch=DispatchControl(ledger)
    first=ledger.open("west","web","old","investigate","chief",{"engineer":{"version":"worker-v1"}},chief_version="chief-v1")
    ledger.open("west","web","new","investigate again","chief",{"engineer":{"version":"worker-v2"}},chief_version="chief-v2")
    rows={r["case_id"]:r for r in dispatch.ready()}
    assert {r["pinned_version"] for r in rows.values()}=={"chief-v1","chief-v2"}
    ledger.accepted(rows[first]["id"],"first-request")
    child=ledger.delegate("west","first-request","chief","engineer","check the original case")
    assert next(r for r in dispatch.ready() if r["id"]==child)["pinned_version"]=="worker-v1"


def test_published_site_connectors_follow_the_standalone_data_root(tmp_path,monkeypatch):
    from aidc_swarm.site import binding_rules
    monkeypatch.setenv("AIDC_DATA_DIR",str(tmp_path))
    monkeypatch.delenv("JIUWENSWARM_DATA_DIR",raising=False)
    (tmp_path/"aidc").mkdir()
    binding_rules.initialize(tmp_path/"aidc")
    assert binding_rules.database()==tmp_path/"aidc"/"binding_rules.sqlite3"
    assert binding_rules.database().exists()


@pytest.mark.asyncio
async def test_host_restart_consumes_decisions_from_each_site():
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from unittest.mock import Mock
    from aidc_swarm.host.agent_manager import AgentManager

    decisions = [SimpleNamespace(namespace_id=site, decision="reject") for site in ("west", "east")]
    pauses = [SimpleNamespace(namespace_id="west")]
    store = Mock()
    store.unregistered_pauses.side_effect = lambda namespace_id=None: [
        event for event in pauses if namespace_id in (None, event.namespace_id)
    ]
    store.pending.return_value = []
    store.ready.side_effect = lambda namespace_id=None: [
        decision for decision in decisions if namespace_id in (None, decision.namespace_id)
    ]
    host = SimpleNamespace(_permission_approvals=store, sharing_repository=Mock(),
                           _clock=lambda: datetime.now(timezone.utc),
                           _observe_permission_approval=Mock(), _schedule_permission_resume=Mock())
    await AgentManager._recover_permission_approvals(host)
    host._observe_permission_approval.assert_called_once_with(pauses[0], recovered=True)
    assert [call.args[0] for call in host._schedule_permission_resume.call_args_list] == decisions


def test_waiting_human_clue_precedes_a_new_case_within_concurrency_limit(tmp_path):
    ledger = CaseLedger(tmp_path / "cases.db")
    control = DispatchControl(ledger)
    roster = {"w": {"version": "v1"}}
    case = ledger.open("west", "web", "first", "check", "chief", roster, "operator")
    intake, = control.ready()
    ledger.accepted(intake["id"], "chief-turn")
    task = ledger.delegate("west", "chief-turn", "chief", "w", "check the logs")
    ledger.accepted(task, "worker-turn")
    ledger.ended(intake["id"], "completed", ["assigned"])
    ledger.ended(task, "completed", ["waiting for the operator"])
    ledger.open("west", "alert", "second", "check a second source", "chief", {})
    followup = ledger.assignment_followup("west", case, task, "clue", "maintenance window closed", "operator")
    control.configure("west", "admin", 0, False, 1)
    ready, = control.ready()
    assert ready["id"] == followup and ready["pinned_version"] == "v1"
