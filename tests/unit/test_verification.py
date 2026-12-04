from aidc_swarm.actions.actions import Actions
from aidc_swarm.actions.verification import matches, verify
from aidc_swarm.cases.cases import CaseLedger
from aidc_swarm.cases.overview import overview
import pytest


def test_effect_requires_current_independent_evidence(tmp_path):
    ledger = CaseLedger(tmp_path / "db")
    Actions(ledger)
    case = ledger.open(
        "west",
        "web",
        "a",
        "recover",
        "h",
        {"svc": {"version": "v1"}, "check": {"version": "v1"}},
    )
    (initial,) = ledger.outstanding()
    ledger.accepted(initial["id"], "h1")
    required = {
        "server": "test",
        "binding": "probe",
        "employees": ["check"],
        "checks": [{"path": ["code"], "equals": 200}],
    }
    evidence = {
        "scope": "resource",
        "sha256": "digest",
        "server": "test",
        "binding": "probe",
        "result": {"code": 200},
    }
    for actor in ("svc", "check"):
        child = ledger.delegate("west", "h1", "h", actor, "collect")
        ledger.accepted(child, actor + "-r")
    ledger.evidence("west", "svc-r", "svc", evidence)
    with ledger.transaction() as db:
        ledger.event(
            db,
            case,
            initial["id"],
            "action.proposed",
            {"id": "act", "scope": "resource", "verification": required},
        )
        ledger.event(db, case, initial["id"], "action.executed", {"id": "act"})
    ledger.evidence("west", "svc-r", "svc", evidence)
    ledger.evidence("west", "check-r", "check", {**evidence, "scope": "wrong"})
    with pytest.raises(ValueError):
        verify(ledger, "west", case, "lead")
    ledger.evidence("west", "check-r", "check", evidence)
    with pytest.raises(ValueError):
        verify(ledger, "west", case, "lead")
    assert "verification_seq" not in overview(ledger, "west", "lead", True)[0]
    seq = ledger.history("west", case)[-1]["seq"]
    ledger.evidence(
        "west", "check-r", "check", {**evidence, "read_started_after_seq": seq}
    )
    assert "verification_seq" not in overview(ledger, "west", "lead", True)[0]
    with pytest.raises(ValueError, match="等待复验员完成回报"):
        verify(ledger, "west", case, "lead")
    ledger.ended(child, "completed", ["Independent verification complete"])
    ready = overview(ledger, "west", "lead", True)[0]["verification_seq"]
    result = verify(ledger, "west", case, "lead")
    assert result["state"] == "closed" and result["receipt_seq"] == ready
    assert "verification_seq" not in overview(ledger, "west", "lead", True)[0]
    assert verify(ledger, "west", case, "lead") == {"state": "closed"}
    seq, original = ledger.archive("west", case)
    assert original and f"# {case}" in original
    followup = ledger.reply("west", case, "new-message", "Why was recovery confirmed?", "second-shift")
    ledger.accepted(followup, "h2")
    intake = ledger.read_intake("west", "h2", "h")
    assert intake["archive"]["closed_at_seq"] == seq
    assert intake["archive"]["shared_receipt"]["result"] == {"code": 200}
    with pytest.raises(PermissionError):
        ledger.delegate("west", "h2", "h", "svc", "Check the live service again")
    with pytest.raises(PermissionError):
        ledger.evidence("west", "check-r", "check", evidence)
    with pytest.raises(KeyError):
        ledger.archive("another-site", case)
    assert ledger.archive("west", case)[1] == original
    assert "second-shift" not in original
    assert not matches({}, [])


@pytest.mark.parametrize(
    ("server", "binding", "scope", "check", "success", "regression"),
    [
        ("service", "request", "public/inference", "http", 200, 503),
        ("jobs", "progress", "train/job-42", "resumed", True, False),
        ("volumes", "readback", "storage/data-a", "checksum", "expected", "mismatch"),
    ],
)
def test_only_latest_matching_independent_attempt_can_close(
    tmp_path, server, binding, scope, check, success, regression,
):
    ledger = CaseLedger(tmp_path / "db")
    case = ledger.open("west", "web", "a", "recover", "chief", {"reviewer": {"version": "v1"}})
    (initial,) = ledger.outstanding()
    ledger.accepted(initial["id"], "chief-turn")
    worker = ledger.delegate("west", "chief-turn", "chief", "reviewer", "verify")
    ledger.accepted(worker, "review-turn")
    contract = {"server": server, "binding": binding, "employees": ["reviewer"],
                "checks": [{"path": [check], "equals": success}]}
    with ledger.transaction() as db:
        ledger.event(db, case, initial["id"], "action.proposed",
                     {"id": "action", "scope": scope, "verification": contract})
        start = ledger.event(db, case, initial["id"], "action.executed", {"id": "action"})
    identity = {"server": server, "binding": binding, "method": binding, "scope": scope, "sha256": "receipt"}

    def record(result=None, *, failed=False, from_seq=None, **extra):
        latest = ledger.history("west", case)[-1]["seq"]
        return ledger.evidence("west", "review-turn", "reviewer", {
            **identity, "result": result, "read_started_after_seq": latest if from_seq is None else from_seq, **extra,
        }, failed=failed)

    record({check: success})
    record(failed=True, reason="mcp_transport_error")
    with pytest.raises(ValueError, match="未取得现场回执"):
        verify(ledger, "west", case, "lead")
    record({check: success}, from_seq=start)  # A pre-existing request finished late.
    with pytest.raises(ValueError, match="未取得现场回执"):
        verify(ledger, "west", case, "lead")
    record({check: regression})
    with pytest.raises(ValueError, match="未通过本案验收条件"):
        verify(ledger, "west", case, "lead")
    record({check: success}, evidence_gap="wrong_time")
    with pytest.raises(ValueError, match="证据缺口"):
        verify(ledger, "west", case, "lead")
    record({check: success})
    expected = ledger.history("west", case)[-1]["seq"]
    record(failed=True, scope="other", reason="mcp_transport_error")
    ledger.ended(worker, "completed", ["Independent verification complete"])
    assert verify(ledger, "west", case, "lead")["receipt_seq"] == expected


def test_coordinator_can_read_only_shared_receipt_from_its_active_case(tmp_path):
    ledger = CaseLedger(tmp_path / "db")
    first = ledger.open("west", "web", "first", "Investigate", "chief", {}, "lead")
    second = ledger.open("west", "web", "second", "Investigate", "chief", {}, "lead")
    keys = [ledger.key(case, "intake") for case in (first, second)]
    for i, key in enumerate(keys):
        ledger.accepted(key, f"initial-{i}")
    receipt = {"scope": "node", "result": {"shared": "visible"}, "restricted_original": True}
    ledger.evidence("west", "initial-0", "chief", receipt)
    ledger.evidence("west", "initial-1", "chief", receipt)
    own = ledger.history("west", first)[-1]["seq"]
    other = ledger.history("west", second)[-1]["seq"]
    followup = ledger.reply("west", first, "ask", f"Explain receipt {own}", "lead")
    ledger.accepted(followup, "followup")
    view = ledger.read_shared_receipt("west", "followup", "chief", own)
    assert view["receipt_seq"] == own and view["result"] == {"shared": "visible"}
    with pytest.raises(PermissionError):
        ledger.read_shared_receipt("west", "followup", "chief", other)
    with pytest.raises(PermissionError):
        ledger.read_shared_receipt("west", "initial-0", "chief", own)
    ledger.ended(followup, "completed", ["done"])
    with pytest.raises(PermissionError):
        ledger.read_shared_receipt("west", "followup", "chief", own)
