"""Replay both real lab recoveries with a real tool-calling model and explicit operator approvals."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from types import SimpleNamespace

import httpx

from check_duty_workbench import alertmanager, lab_environment, publish, setup_identities, wait
from check_experience_contrast import local_site
import duty_live_site as lab


def run(output: Path, job: int, profile: dict) -> dict:
    output.mkdir(mode=0o700, parents=True, exist_ok=True)
    outcomes = {}
    with local_site(profile["model"], profile["endpoint"], api_key=profile["key"],
                    environment=lab_environment()) as site:
        accounts = setup_identities(site)
        setup = SimpleNamespace(investigators={}, verifiers={})
        site.api("POST", "team/chief", {})
        refs = [
            site.publish("skill", "independently-verify-workload", "Check actual service recovery after a write.",
                         "Use the authorized evidence tool. Link the fresh receipt to the changed workload."),
            site.publish("memory", "lab-recovery-evidence", "Accepted lab evidence for inference and training.",
                         "Inference needs a successful new completion. The controlled Slurm fixture writes its checkpoint "
                         "every 0.4 seconds when progressing, by tests/integration/labs/duty-slurm-train.py. "
                         "Observe the actual checkpoint age and progress. Recovery needs new steps from the prior checkpoint."),
        ]
        for service, workload in (("inference", "K8s CPU inference"), ("training", "Slurm training")):
            setup.investigators[service] = site.api("POST", "team", {
                "name": workload + " investigator", "experience": refs,
                "specialty": "Investigate only " + workload + ". Read applicable Skill and knowledge, then call "
                             "read_site_evidence with server " + service + " and binding observe. "
                             "If the failure is confirmed, call request_site_action with the matching published "
                             "restore binding and the measured reason. The operator owns approval.",
            })["id"]
            setup.verifiers[service] = site.api("POST", "team", {
                "name": workload + " independent verifier", "experience": refs,
                "specialty": "Independently verify " + workload + " after the recorded execution. Read the "
                             "applicable experience and call read_site_evidence with server " + service +
                             " and binding verify. If the observable is still failing, report its actual value.",
            })["id"]
        baseline = lab.inference_observe()
        assert baseline["status"] == 200 and baseline["success"]
        lab.kube("scale", "deployment/inference", "--replicas=0")
        inference_failure = wait(lambda: (row if not row["success"] and row["replicas"] == 0 else None)
                                 if (row := lab.inference_observe()) else None, seconds=70)
        wait(lambda: lab.training(job)["step"] > 0, seconds=45)
        lab.slurm("touch", "/lab/stall")
        frozen = lab.training(job)
        publish(site, setup, job, frozen["step"])
        report = {"model": profile["model"], "baseline": baseline, "inference_failure": inference_failure,
                  "training_frozen": frozen, "cases": outcomes}
        evidence = output / "real-replay.json"

        def save():
            evidence.write_text(json.dumps(report, indent=2, ensure_ascii=False))

        def overview(case):
            return next(row for row in site.api("GET", "overview") if row["id"] == case)

        try:
            with alertmanager(site.manifest.parent, site, accounts["duty-monitor"]) as wire:
                for service, scope, name in (
                    ("inference", lab.INFERENCE, "InferenceRequestFailed"),
                    ("training", f"slurm/job/{job}", "TrainingCheckpointStalled"),
                ):
                    stamp = datetime.now(timezone.utc).isoformat()
                    wire.post("/api/v2/alerts", json=[{
                        "labels": {"alertname": name, "severity": "P2", "resource": scope},
                        "annotations": {"summary": f"{name}. Read current state on {scope}; investigate and "
                                                  "prepare any scoped repair for human approval."},
                        "startsAt": stamp,
                    }]).raise_for_status()
                    case = wait(lambda: next((row["id"] for row in site.api("GET", "overview")
                                             if name in row["goal"]), None), seconds=60)
                    route = f"cases/{case}"
                    outcomes[service] = {"case": case, "scope": scope, "status": "investigating"}
                    save()
                    print(service, case, "real model investigation started", flush=True)
                    site.api("POST", route + "/claim", {})
                    addressed = set()

                    def proposed():
                        current = overview(case)
                        question = current.get("attention")
                        if question and question["seq"] not in addressed and not addressed:
                            # The operator can independently confirm this because this script injected the lab fault.
                            addressed.add(question["seq"])
                            clue = "已核实这个测试对象不存在计划停机和冲突变更。故障由本次隔离实验注入。"
                            answer = site.api("POST", f"{route}/assignments/{question['assignment']}/messages",
                                              {"key": "lab-clue", "text": clue + "请在原调查范围复核并报告。"})
                            site.api("POST", route + "/messages", {"key": "supervise-proposal",
                                "text": clue + f"请让 {setup.investigators[service]} 基于本案授权和当前证据提出恢复方案供我审批。"})
                            outcomes[service]["operator_followup"] = {"question": question["seq"], "delivery": answer["id"]}
                            save()
                        return next(iter(current["proposals"]), None)

                    proposal = wait(proposed, seconds=240)
                    action = proposal["id"]
                    with httpx.Client(base_url=site.url, trust_env=False, timeout=50,
                                      headers={"Authorization": "Bearer " + site.token}) as client:
                        scene = client.put(route + "/scene", params={"enabled": "true"})
                        scene.raise_for_status()
                        approval = client.post(f"{route}/actions/{action}/approve",
                                               headers={"X-AIDC-Scene": scene.json()["session"]})
                        approval.raise_for_status()
                        approved = approval.json()
                    assert approved["state"] == ("unknown" if service == "training" else "executed")
                    if service == "training":
                        checked = site.api("POST", f"{route}/actions/{action}/reconcile", {})
                        assert checked["state"] == "executed"
                    # The signed-off case must have independently sampled the same object after this action.
                    site.api("POST", route + "/messages", {"key": "independent-replay",
                        "text": f"请安排独立复验。将 {scope} 交给 {setup.verifiers[service]}，"
                                "按本案冻结条件通过已授权的 verify 绑定取得新证据，并用 deliver_case_attachment 附一份简短 Markdown 复验记录。"})
                    verified = wait(lambda: overview(case).get("verification_seq"), seconds=160)
                    close = site.api("POST", route + "/verify", {})
                    assert close["receipt_seq"] == verified
                    assert close["employee"] == setup.verifiers[service]
                    events = site.api("GET", route)
                    files = [json.loads(r["payload"]) for r in events if r["kind"] == "report.attached"]
                    files = [{"name": file["name"], "sha256": file["sha256"]} for file in files
                             if file["by"] == setup.verifiers[service]]
                    assert files, "The completed independent worker did not attach its report"
                    receipt = json.loads(next(r["payload"] for r in events if r["seq"] == verified))
                    value = json.loads(receipt["result"]["content"][0]["text"])
                    if service == "inference":
                        assert value["status"] == 200 and value["success"] and value["completion_id"] != baseline["completion_id"]
                    else:
                        assert value["job"] == job and value["restarts"] == 1
                        assert value["resumed_from"] == frozen["step"] and value["step"] > frozen["step"]
                    traces = site.api("GET", route + "/executions")
                    assert any(t["tool"] == "delegate_task" for t in traces)
                    assert any(t["tool"] == "read_site_evidence" and t["agent"] == setup.verifiers[service] for t in traces)
                    outcomes[service].update(status="passed", approved=approved["state"],
                                             verification=verified, evidence=value, signoff=close, attachments=files,
                                             tools=[{k: t[k] for k in ("tool", "agent", "kind", "referenced_documents")}
                                                    for t in traces if t["kind"] == "tool.completed"])
                    save()
            return report
        finally:
            for case in outcomes.values():
                route = "cases/" + case["case"]
                case["timeline"] = [{"seq": row["seq"], "kind": row["kind"]} for row in site.api("GET", route)]
            save()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", required=True, type=int)
    parser.add_argument("--artifacts", required=True, type=Path)
    parser.add_argument("--model-profile", required=True, type=Path)
    args = parser.parse_args()
    run(args.artifacts, args.job, json.loads(args.model_profile.read_text()))
