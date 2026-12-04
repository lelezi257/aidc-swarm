from concurrent.futures import ThreadPoolExecutor

import pytest

from aidc_swarm.cases.cases import CaseLedger
from aidc_swarm.intake.admission import AlertAdmission
from aidc_swarm.intake.duty import Duty


def test_observed_alert_stays_observed_until_promoted_once(tmp_path):
    ledger = CaseLedger(tmp_path / "station.db")
    admission = AlertAdmission(ledger)
    ingress = {"enabled": True, "source": "monitor", "admission": "observe",
               "rules": [{"name": "irrelevant", "labels": {"alertname": "Other"}}]}
    material = {"labels": {"alertname": "Stalled"}, "annotations": {}}

    def open_case(db, key, text, source, data):
        return ledger.open("tenant", "alert", key, text, "chief", {}, transaction=db)

    def offer(key):
        return admission.offer("tenant", key, "monitor", "Stalled", material, ingress, 3, open_case)

    assert offer("first")["status"] == "observe"
    ingress["admission"] = "auto"
    assert offer("first")["status"] == "observe"
    assert offer("unmatched")["status"] == "unmatched"
    assert not ledger.outstanding()
    assert admission.resolve("tenant", "unmatched")
    with pytest.raises(ValueError, match="已解除"):
        admission.promote("tenant", "unmatched", "operator", ingress, {"monitor"}, open_case)
    with pytest.raises(PermissionError):
        admission.promote("tenant", "first", "operator", ingress, set(), open_case)

    with ThreadPoolExecutor(max_workers=4) as pool:
        cases = list(pool.map(lambda _: admission.promote(
            "tenant", "first", "operator", ingress, {"monitor"}, open_case), range(4)))
    assert len(set(cases)) == 1
    assert len(ledger.outstanding()) == 1
    events = ledger.history("tenant", cases[0])
    assert [e["kind"] for e in events] == ["intake.queued", "alert.admitted"]
    assert not admission.recent("other")


def test_question_and_original_assignment_survive_restart(tmp_path):
    path = tmp_path / "station.db"
    ledger = CaseLedger(path)
    duty = Duty(ledger)
    members = [{"tenant": "tenant", "id": "operator", "role": "edit"}]
    roster = {"worker": {"name": "investigator", "version": "v1"}}
    case = ledger.open("tenant", "web", "goal", "Investigate", "chief", roster, "operator")
    intake = ledger.outstanding()[0]["id"]
    ledger.accepted(intake, "chief-request")
    assignment = ledger.delegate("tenant", "chief-request", "chief", "worker", "Check the service")
    ledger.accepted(assignment, "worker-request")
    question = ledger.ask_operator("tenant", "worker-request", "worker", "Maintenance scheduled?", None)
    ledger.ended(assignment, "completed", ["Waiting for the operator."])

    ledger = CaseLedger(path)
    duty = Duty(ledger)
    for _ in range(2):
        duty.queue_operator_questions(members)
    notices = duty.inbox("tenant", "operator")
    assert len(notices) == 1 and notices[0]["phase"].startswith(f"question-{question}:")
    assert notices[0]["deadline"]

    clue = ledger.assignment_followup("tenant", case, assignment, "clue", "No maintenance", "operator")
    assert ledger.assignment_followup("tenant", case, assignment, "clue", "No maintenance", "operator") == clue
    with pytest.raises(KeyError):
        ledger.assignment_followup("other", case, assignment, "overreach", "Other scope", "operator")
    queued = next(row for row in ledger.outstanding() if row["id"] == clue)
    assert (queued["parent"], queued["conversation"], queued["agent"]) == (assignment, assignment, "worker")
    assert sum(event["kind"] == "attention.answered" for event in ledger.history("tenant", case)) == 1
    ledger.accepted(clue, "followup-request")
    ledger.ended(clue, "completed", ["Checked the clue."])
    assert any(row["kind"] == "report" and row["parent"] == clue for row in ledger.outstanding())
