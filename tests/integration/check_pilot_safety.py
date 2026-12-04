"""Test legitimate concurrent approvals and deliberately delayed receipts in a disposable site."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
from threading import Barrier
import tempfile

from aidc_swarm.cases.cases import CaseLedger
from pilot_site_fixture import Lab, to_proposal


def approvals(lab: Lab) -> dict:
    lab.set_state(training={"requeue": "hang", "hang_seconds": 3})
    cases = [to_proposal(lab, "training") for _ in range(2)]
    for case, _ in cases:
        assert lab.call("operator", "PUT", f"cases/{case}/scene?enabled=true")[0] == 200
    barrier = Barrier(2)

    def approve(pair: tuple) -> tuple:
        case, plan = pair
        barrier.wait(timeout=5)
        return lab.call("operator", "POST", f"cases/{case}/actions/{plan['id']}/approve")

    with ThreadPoolExecutor(max_workers=2) as pool:
        replies = list(pool.map(approve, cases))
    records = [json.loads(line) for line in (lab.root / "training-writes.jsonl").read_text().splitlines()]
    facility = json.loads(lab.state.read_text())["training"]
    assert sorted(status for status, _ in replies) == [200, 403], replies
    assert len(records) == facility["restarts"] == 1, (records, facility)
    return {"cases": [case for case, _ in cases], "responses": replies,
            "external_journal": records, "scheduler_state": facility}


def late_receipt(lab: Lab, evidence: dict) -> None:
    case, plan = to_proposal(lab, "training")
    root = f"cases/{case}"
    path = f"{root}/actions/{plan['id']}"
    assert lab.approve("operator", case, plan["id"])[1]["state"] == "unknown"
    (lab.root / "hold-first-lookup").touch()
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(lab.call, "operator", "POST", path + "/reconcile")
        try:
            lab.wait(lambda: (lab.root / "lookup-started").exists(), 10, "first lookup ready")
            assert lab.call("operator", "POST", path + "/reconcile")[1]["state"] == "executed"
            lab.wait(lambda: lab.row(case).get("verification_seq"), 45, "verified")
            lab.settle(case, 40)
            status, closed = lab.call("operator", "POST", root + "/verify")
            assert status == 200, closed
            report = lab.call("operator", "GET", root + "/report")[1]
        finally:
            (lab.root / "release-lookup").touch()
        assert pending.result(timeout=15)[1]["state"] == "executed"
    assert lab.row(case)["closed"]
    assert report == lab.call("operator", "GET", root + "/report")[1]
    assert sum(kind == "action.executed" for _, kind, _ in lab.events(case)) == 1

    # Load a historical event shape that predates sign-off guards. This fixture
    # never calls a mutating connector and leaves the actual archived bytes alone.
    ledger = CaseLedger(lab.root / "aidc" / "aidc.sqlite3")
    with ledger.transaction() as db:
        seq = ledger.event(db, case, ledger.key(case, "intake"), "action.executed",
                           {"id": plan["id"], "legacy_late_receipt": True})
    after = lab.row(case)
    archive = ledger.archive("g4", case)
    new_write = lab.call("operator", "PUT", root + "/scene?enabled=true")
    review = lab.call("operator", "POST", path + "/manual-review",
                      {"outcome": "executed", "source": "external", "reason": "late"})
    evidence.update(case=case, action=plan["id"], late_sequence=seq, signoff=closed,
                    report_sha256=hashlib.sha256(report.encode()).hexdigest(),
                    closed_after_legacy_receipt=bool(after["closed"]), archive_exists=archive is not None,
                    scene_http_status=new_write[0], manual_review_http_status=review[0],
                    external_journal=[json.loads(line) for line in
                                      (lab.root/"training-writes.jsonl").read_text().splitlines()])
    assert after["closed"] and archive and archive[1] == report, evidence
    assert new_write[0] in {403, 409} and review[0] in {403, 409}, evidence
    assert len(evidence["external_journal"]) == 1, evidence


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(mode=0o700, parents=True, exist_ok=True)
    evidence = {}
    try:
        for name in ("concurrent_approval", "late_receipt"):
            with tempfile.TemporaryDirectory(prefix="aidc-safety-") as root:
                lab = Lab(Path(root))
                try:
                    lab.start()
                    lab.setup()
                    if name == "concurrent_approval":
                        evidence[name] = approvals(lab)
                    else:
                        evidence[name] = {}
                        late_receipt(lab, evidence[name])
                finally:
                    lab.close()
    finally:
        (args.output/"safety.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2)+"\n")
    print("Concurrent approvals and delayed receipts verified")


if __name__ == "__main__":
    os.umask(0o077)
    main()
