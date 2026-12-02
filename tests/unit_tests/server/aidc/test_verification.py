from jiuwenswarm.server.aidc.verification import matches, verify
from jiuwenswarm.server.aidc.cases import CaseLedger
import pytest


def test_effect_requires_current_independent_evidence(tmp_path):
    ledger = CaseLedger(tmp_path / "db")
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
    seq = ledger.history("west", case)[-1]["seq"]
    ledger.evidence(
        "west", "check-r", "check", {**evidence, "read_started_after_seq": seq}
    )
    assert verify(ledger, "west", case, "lead")["state"] == "closed"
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
