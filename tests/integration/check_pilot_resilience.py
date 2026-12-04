"""Re-run the independent loopback review fixtures against the current pilot workflow."""
import argparse
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import tempfile
import time

from pilot_site_fixture import Lab, VERIFY_DRAFT, to_proposal

SCENARIOS = ("lost_receipt", "refused", "cross_case", "stale", "expiry", "handoff", "restart", "outage")


def check(lab, scenario, output, browser=False):
    case, plan = to_proposal(lab, "training" if scenario in {"refused", "cross_case", "handoff"} else "inference")
    root = f"cases/{case}"
    pid = plan["id"]
    action = f"{root}/actions/{pid}"
    if scenario == "cross_case":
        assert lab.approve("operator",case,pid)[1]["state"] == "unknown"
        lab.set_state(training={"step":1,"frozen":True})
        other, next_plan = to_proposal(lab, "training")
        result = lab.approve("operator",other,next_plan["id"])
        assert result[0] == 403 and "现场对象" in result[1]["detail"], result
        assert sum(x["tool"]=="training_requeue" for x in lab.journal()) == 1
    if scenario == "lost_receipt":
        lab.set_state(inference={"restore":"lose"})
        assert lab.approve("operator",case,pid)[1]["state"] == "unknown"
        assert lab.call("operator","POST",action+"/reconcile")[1]["state"] == "unknown"
        assert lab.call("operator","PUT",root+"/members/relief?level=edit")[0] == 200
        assert lab.call("operator","PUT",root+"/members/junior?level=edit")[0] == 200
        body={"outcome":"unknown","source":"fake journal has no reply","reason":"核对原动作记录，需要现场继续确认"}
        assert lab.call("junior","POST",action+"/manual-review",body)[0] == 403
        assert lab.call("relief","POST",action+"/manual-review",body)[1]["state"] == "unknown"
        assert lab.call("relief","POST",root+"/verify")[0] == 409
        source=next(x for x in lab.journal() if x["tool"]=="inference_restore")
        assert source["operation"] == pid
        assert lab.call("relief","POST",action+"/manual-review",{**body,"outcome":"executed"})[0] == 409
        assert lab.call("relief","POST",action+"/manual-review",{**body,"outcome":"not_executed"})[0] == 409
        (lab.root / "inference-journal-online").touch()
        if browser:
            script=Path(__file__).with_name("check_pilot_resilience.cjs")
            subprocess.run(["node", str(script)], input=json.dumps({
                "url":lab.base, "credential":lab.tokens["relief"], "caseId":case, "actionId":pid,
                "source":body["source"], "reason":body["reason"], "output":str(output),
            }), text=True, check=True)
            assert sum(x["tool"]=="inference_restore" for x in lab.journal()) == 1
            return
        assert lab.call("relief","POST",action+"/reconcile")[1]["state"] == "executed"
        lab.wait(lambda: lab.row(case).get("verification_seq"),60,"automatic verification after reconciliation")
        lab.settle(case,60)
        assert lab.call("relief","POST",root+"/verify")[0] == 200
        report=lab.call("relief","GET",root+"/report")[1]
        assert "已取得执行回执" in report and "仍待核查" in report and pid in report and "复验通过" in report
        assert sum(x["tool"]=="inference_restore" for x in lab.journal()) == 1
    if scenario == "refused":
        lab.set_state(training={"requeue":"reject"})
        assert lab.approve("operator",case,pid)[1]["state"] == "unknown"
        assert lab.call("operator","POST",action+"/reconcile")[1]["state"] == "unknown"
        journal=lab.root/"training-writes.jsonl"
        terminal={"operation":pid,"target":"slurm/job/1","state":"not_executed"}
        journal.write_text(json.dumps({**terminal,"target":"slurm/job/2"})+"\n")
        assert lab.call("operator","POST",action+"/reconcile")[1]["state"] == "unknown"
        journal.write_text(json.dumps(terminal)+"\n")
        assert lab.call("operator","POST",action+"/reconcile")[1]["state"] == "not_executed"
        assert lab.call("operator","POST",root+"/proposals?server=training&binding=restore")[0] == 409
        renewed=lab.call("operator","POST",root+"/proposals?server=training&binding=restore",{"reason":"核对原编号未执行，提交新的现场条件"})
        assert renewed[0] == 200 and renewed[1]["id"] != pid
        assert lab.call("operator","POST",action+"/approve")[1]["state"] == "not_executed"
    if scenario == "stale":
        lab.set_state(inference={"flap_after_verify":True})
        assert lab.approve("operator",case,pid)[1]["state"] == "executed"
        lab.wait(lambda: lab.row(case).get("verification_seq"),60,"automatic first verification")
        lab.settle(case,60)
        assert lab.say("operator",case,VERIFY_DRAFT)[0] == 200
        lab.wait(lambda: lab.row(case).get("verification",{}).get("state")=="failed",60,"latest failed")
        assert not lab.row(case).get("verification_seq")
        assert lab.call("operator","POST",root+"/verify")[0] == 409
        assert "复验未通过" in lab.call("operator","GET",root+"/report")[1]
    if scenario == "expiry":
        with sqlite3.connect(lab.root/"aidc/aidc.sqlite3") as db:
            db.execute("UPDATE site_actions SET valid_until=? WHERE id=?",(time.time()-1,pid))
        lab.wait(lambda: lab.row(case).get("expired_action")==pid,10,"visible expired proposal")
        assert lab.approve("operator",case,pid)[1]["state"]=="expired"
    if scenario == "handoff":
        assert lab.approve("operator",case,pid)[1]["state"] == "unknown"
        assert lab.call("operator","POST",root+"/handoff",{"key":"junior","text":"核查原动作"})[0] == 403
        assert lab.call("operator","POST",root+"/handoff",{"key":"relief","text":"核查原动作"})[0] == 200
        ids=lab.root/"ids"
        people=json.loads(ids.read_text())
        for person in people:
            if person["id"]=="relief":person["role"]="view"
        ids.write_text(json.dumps(people))
        lab.wait(lambda: not lab.row(case)["handoff"],10,"revoked recipient frees case")
        assert lab.row(case)["owner"] == "operator" and lab.row(case)["next_owner"] == "operator"
        for person in people:
            if person["id"]=="relief":person["role"]="edit"
        ids.write_text(json.dumps(people))
        assert lab.call("operator","POST",root+"/handoff",{"key":"relief","text":"核查原动作"})[0] == 200
        with sqlite3.connect(lab.root/"aidc/aidc.sqlite3") as db:
            db.execute("UPDATE shift_offers SET expires=? WHERE case_id=?", (time.time()-1,case))
        lab.wait(lambda: not lab.row(case)["handoff"],10,"expired offer frees case")
        assert lab.row(case)["next_owner"] == "operator"


def recover(lab, scenario):
    if scenario == "restart":
        lab.provider.delay=6
        case=lab.alert("inference")
        lab.wait_kind(case,"host.accepted",60,count=2)
        lab.stop(crash=True)
        lab.provider.delay=0
        lab.start()
        lab.wait_kind(case,"host.recovered",40)
        lab.wait_kind(case,"action.proposed",60)
        lab.settle(case,60)
        assert sum(x["tool"]=="inference_restore" for x in lab.journal()) == 0
    else:
        lab.provider.outage=True
        case=lab.alert("inference")
        lab.wait_kind(case,"host.interrupted",85)
        row=lab.row(case)
        assert row.get("interrupted_seq")
        path=f"cases/{case}/investigations/{row['interrupted_seq']}/retry"
        lab.provider.outage=False
        first=lab.call("operator","POST",path)
        second=lab.call("operator","POST",path)
        assert first[0]==200 and first==second
        lab.wait_kind(case,"action.proposed",70)
        lab.settle(case,60)
        assert not lab.row(case).get("interrupted_seq")
    return case


def run(scenario: str, output: Path, browser: bool = False) -> None:
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="aidc-pilot-site-") as temp:
        lab = Lab(Path(temp))
        try:
            print("Starting isolated Swarm and seeding the fault", flush=True)
            lab.start()
            lab.setup(extra_members=[("junior", "edit", [])])
            if scenario == "refused":
                lab.edit_manifest(lambda config: config["training"]["actions"][0]["reconciliation"].update(
                    not_executed_checks=[{"path": ["content", 0, "text", "$json", "state"], "equals": "not_executed"}]))
            if scenario in {"restart", "outage"}:
                recover(lab, scenario)
            else:
                check(lab, scenario, output, browser)
        finally:
            try:
                if lab.proc is not None and lab.proc.poll() is None:
                    (output / "events.json").write_text(json.dumps(lab.snapshot(), ensure_ascii=False, indent=2))
            except (OSError, RuntimeError, ValueError) as exc:
                print(f"Could not export the timeline: {exc}", flush=True)
            finally:
                lab.close()
            for name in ("site.log", "model-requests.jsonl", "lab-journal.jsonl"):
                if (lab.root / name).exists():
                    (output / name).write_bytes((lab.root / name).read_bytes())
    print(scenario, "PASS", flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--browser", action="store_true", help="Use the relief user's Web controls for lost_receipt.")
    parser.add_argument("scenario", choices=SCENARIOS)
    args = parser.parse_args()
    run(args.scenario, args.output, args.browser)
