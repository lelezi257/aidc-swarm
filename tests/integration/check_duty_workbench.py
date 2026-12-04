"""Drive the value-stream browser against real inference and Slurm resources in the duty lab."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
import json
import os
import re
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time

import httpx

from check_channel_recovery import wait
from check_experience_contrast import local_site
import duty_live_site as lab
from observability_model_fixture import Handler


class DutyModel(Handler):
    """Pin decisions for a repeatable UI acceptance while WorkSwarm and all site tools are real."""
    def choose(self, body):
        tools = {item["function"]["name"]: item["function"] for item in body.get("tools", [])}
        messages = body["messages"]
        last_user = max(i for i, message in enumerate(messages) if message["role"] == "user")
        text = str(messages[last_user]["content"])
        called = {call["function"]["name"] for message in messages[last_user + 1:]
                  for call in message.get("tool_calls", [])}
        service = "training" if any(value in text for value in ("TrainingCheckpointStalled", "training:", "slurm/job/")) else "inference"
        delegate = next((name for name in tools if name.endswith("delegate_task")), None)
        read_case = next((name for name in tools if name.endswith("read_case_input")), None)
        if read_case and read_case not in called:
            if match := re.search(r"第 (\d+) 条回执", text):
                return read_case, {"receipt_seq": int(match[1])}
            if "解释归档证据" in text:
                return read_case, {}
        if delegate and delegate not in called:
            if "安排独立复验" in text:
                return delegate, {"worker": self.server.verifiers[service], "question": f"{service}:verify"}
            if '"workers"' in text:
                return delegate, {"worker": self.server.investigators[service], "question": f"{service}:investigate"}
        if f"{service}:investigate" in text or f"{service}:verify" in text:
            verification = f"{service}:verify" in text
            reads = [name for name in tools if name.endswith("read_case_experience")]
            steps = []
            if reads:
                steps.extend((reads[0], {"ref": ref}) for ref in self.server.experience)
            steps.append(("read_site_evidence", {"server": service, "binding": "verify" if verification else "observe"}))
            if verification:
                steps.append(("deliver_case_attachment", {"name": "verification.md",
                    "markdown": f"# 独立复验\n\n已从 {service} 的独立工具采集本案现场观测，编号请见工单回执。"}))
            else:
                steps.append(("request_site_action", {"server": service, "binding": "restore",
                    "evidence": "已通过本案现场读取取得故障对象与观测值，按冻结的站点处置方案申请恢复。"}))
            for candidate, args in steps:
                for name in tools:
                    if not name.endswith(candidate):
                        continue
                    prior = [json.loads(call["function"]["arguments"]) for message in messages[last_user + 1:]
                             for call in message.get("tool_calls", []) if call["function"]["name"] == name]
                    if args not in prior:
                        return name, args
        return None

    def answer(self, body):
        messages = body["messages"]
        last_user = max(i for i, message in enumerate(messages) if message["role"] == "user")
        text = str(messages[last_user]["content"])
        receipts = " ".join(str(row.get("content")) for row in messages[last_user + 1:] if row["role"] == "tool")
        if (match := re.search(r"第 (\d+) 条回执", text)) and "receipt_seq" in receipts:
            scope = re.search(r"aidc-duty-[a-z0-9-]+/inference|slurm/job/\d+", receipts)
            return f"证据解释：已读取回执 #{match[1]}，涉及对象 {scope[0] if scope else '待核对'}。"
        if "解释归档证据" in text and "shared_receipt" in receipts:
            return "归档证据解释：已读取签收时保存的独立复验回执。"
        return "本轮回报已入案，请核对现场证据及下一步推荐。"


@contextmanager
def alertmanager(root, site, token):
    name = "aidc-duty-alerts-" + secrets.token_hex(4)
    config = root / "alertmanager.yml"
    credential = root / "alert-credential"
    credential.write_text(token)
    credential.chmod(0o444)
    port = site.url.split(":")[2].split("/")[0]
    config.write_text(f"""route:
  receiver: duty
  group_by: ['alertname']
  group_wait: 1s
  group_interval: 1s
  repeat_interval: 1h
receivers:
- name: duty
  webhook_configs:
  - url: http://host.docker.internal:{port}/api/alerts/alertmanager
    http_config:
      authorization:
        credentials_file: /tmp/aidc-credential
""")
    config.chmod(0o444)
    lab.command("docker", "run", "-d", "--name", name, "-p", "127.0.0.1::9093",
                "-v", f"{config}:/tmp/aidc-alertmanager.yml:ro", "-v", f"{credential}:/tmp/aidc-credential:ro",
                "quay.io/prometheus/alertmanager:v0.28.1", "--config.file=/tmp/aidc-alertmanager.yml",
                "--cluster.listen-address=")
    try:
        address = lab.command("docker", "port", name, "9093/tcp")
        with httpx.Client(base_url=f"http://{address}", trust_env=False, timeout=8) as client:
            def ready():
                try:
                    return client.get("/-/ready").is_success
                except httpx.TransportError:
                    return False
            wait(ready, seconds=20)
            yield client
    finally:
        lab.command("docker", "rm", "-f", name)


LAB_DEFAULTS = {"AIDC_E2E_NAMESPACE": "aidc-duty-acceptance", "AIDC_E2E_SLURM": "aidc-duty-slurm-run",
                "AIDC_E2E_KUBE_VM": "aidc-customer-k8s"}
LAB_ENV = ("LIMA_HOME", "DOCKER_HOST", *LAB_DEFAULTS)


def lab_environment():
    return {"LIMA_HOME": os.environ.get("LIMA_HOME", str(Path.home() / ".lima")),
            "DOCKER_HOST": os.environ.get("DOCKER_HOST", f"unix://{Path.home()}/.docker/run/docker.sock"),
            **{name: os.environ.get(name, default) for name, default in LAB_DEFAULTS.items()}}


def publish(site, provider, job, frozen_step, *, fixture=lab):
    path = ["content", 0, "text", "$json"]
    field = lambda key, value: {"path": path + [key], "equals": value}
    connectors = {}
    for service, scope, alert in [("inference", fixture.INFERENCE, "InferenceRequestFailed"),
                                   ("training", f"slurm/job/{job}", "TrainingCheckpointStalled")]:
        match = {"source": "duty-monitor", "labels": {"alertname": alert, "resource": scope}}
        inv, verifier = provider.investigators[service], provider.verifiers[service]
        args = {"job": job} if service == "training" else {}
        verify_args = {**args, "frozen_step": frozen_step} if service == "training" else {}
        reads = [{"id": key, "alert_match": match, "scope": scope, "employees": [employee],
                  "method": f"{service}_{key}", "arguments": config}
                 for key, employee, config in [("observe", inv, args), ("verify", verifier, verify_args)]]
        postconditions = [field("status", 200), field("success", True), {"path": path + ["completion_id"], "nonempty": True}]
        if service == "training":
            postconditions = [field("job", job), field("observed_recovery", True)]
            reads.append({"id": "lookup", "alert_match": match, "scope": scope, "employees": [],
                          "method": "training_lookup", "arguments": {}})
        action = {"id": "restore", "alert_match": match, "scope": scope, "employees": [inv],
                  "method": "training_requeue" if service == "training" else "inference_restore",
                  "action_id_argument": "operation", "arguments": args, "agent_proposable": True,
                  "description": "从检查点重新排队" if service == "training" else "恢复推理副本到 1",
                  "decision": {"basis": f"本案 {scope} 的观测回执", "prerequisite": "目标是隔离的验收工作负载",
                               "benefit": "恢复业务进度", "cost": "仅影响本案对象", "risk": "恢复期间可能短暂停顿",
                               "inaction": "请求继续失败或训练无进展", "rollback": "按站点记录核对并通知当班人员"},
                  "acknowledgement": [field("state", "executed")],
                  "verification": {"server": service, "binding": "verify", "employees": [verifier], "checks": postconditions}}
        if service == "training":
            action["reconciliation"] = {"read_binding": "lookup", "id_argument": "operation",
                "id_path": path + ["operation"], "scope_path": path + ["target"], "checks": [field("state", "executed")]}
        connectors[service] = {"command": sys.executable, "transport": "stdio", "env_refs": LAB_ENV,
            "args": [str(Path(fixture.__file__)), str(site.manifest.parent)], "reads": reads, "actions": [action]}
    site.manifest.write_text(json.dumps({"g4": connectors}))


def setup_site(site, provider):
    identities = site.manifest.parent / "ids"
    users = json.loads(identities.read_text())
    users[0]["grants"] = ["approve"]
    accounts = {}
    for member, role, grants in [("relief", "edit", ["approve"]), ("observer", "view", []),
                                 ("duty-monitor", "alert", [])]:
        accounts[member] = secrets.token_urlsafe(32)
        users.append({"id": member, "tenant": "g4", "role": role, "grants": grants, "token": accounts[member]})
    identities.write_text(json.dumps(users))
    assert not site.api("GET", "overview")
    site.api("POST", "team/chief", {})
    provider.experience = [
        site.publish("skill", "read-the-case", "Use the incident's scoped observation and record its source.",
                     "Check case scope, use the supplied observation binding and report its timestamp."),
        site.publish("memory", "verify-business-recovery", "Verify the business outcome with a new observation.",
                     "A scheduler or rollout response alone only identifies an action. Independently verify its result."),
    ]
    provider.investigators = {}
    provider.verifiers = {}
    for service, names in [("inference", ("推理调查员", "推理独立复验员")), ("training", ("Slurm 调查员", "Slurm 独立复验员"))]:
        options = {"specialty": "Read this case's scoped tools. For verification, return fresh evidence.",
                   "experience": provider.experience}
        provider.investigators[service] = site.api("POST", "team", {"name": names[0], **options})["id"]
        provider.verifiers[service] = site.api("POST", "team", {"name": names[1], **options})["id"]
    now = datetime.now(timezone.utc)
    site.api("POST", "duty/shifts", {"primary": "operator", "backup": "relief", "severity": "P2",
             "starts": (now - timedelta(minutes=1)).isoformat(), "ends": (now + timedelta(hours=1)).isoformat(),
             "timeout_minutes": 10})
    return accounts


def run(job, artifacts):
    artifacts.mkdir(mode=0o700, parents=True, exist_ok=True)
    with ThreadingHTTPServer(("127.0.0.1", 0), DutyModel) as provider:
        serve = threading.Thread(target=provider.serve_forever, daemon=True)
        serve.start()
        try:
            with local_site("wiretest", f"http://127.0.0.1:{provider.server_port}/v1",
                            environment=lab_environment()) as site:
                try:
                    return live(site, provider, job, artifacts)
                except Exception as exc:
                    try:
                        events = [{**row, "events": site.api("GET", "cases/" + row["id"]),
                                   "executions": site.api("GET", "cases/" + row["id"] + "/executions")}
                                  for row in site.api("GET", "overview")]
                        (artifacts / "failed-events.json").write_text(json.dumps(events, ensure_ascii=False, indent=2))
                    except (OSError, ValueError) as diagnostic_error:
                        exc.add_note(f"Could not export case evidence: {diagnostic_error}")
                    raise
                finally:
                    (artifacts / "site.log").write_bytes((site.manifest.parent / "site.log").read_bytes())
        finally:
            provider.shutdown()
            serve.join()


def live(site, provider, job, artifacts):
    accounts = setup_site(site, provider)
    artifacts.mkdir(parents=True, exist_ok=True)
    baseline = lab.inference_observe()
    assert baseline["success"] and baseline["replicas"] == 1
    lab.kube("scale", "deployment/inference", "--replicas=0")
    def started():
        try:
            row = lab.training(job)
        except subprocess.CalledProcessError:
            return None
        return row if row["status"] == "RUNNING" and row["step"] > 0 else None

    wait(started, seconds=25)
    lab.slurm("touch", "/lab/stall")
    time.sleep(1)
    frozen = lab.training(job)
    time.sleep(2)
    assert lab.training(job)["step"] == frozen["step"] and frozen["restarts"] == 0
    inference_failure = wait(lambda: (row if not row["success"] and row["replicas"] == 0 else None)
                             if (row := lab.inference_observe()) else None, seconds=60)
    publish(site, provider, job, frozen["step"])
    print("Observed failed completions and a stalled Slurm checkpoint.", file=sys.stderr, flush=True)
    def firing():
        alerts = lab.proxy("prometheus", "api/v1/alerts")["data"]["alerts"]
        return next((a for a in alerts if a["state"] == "firing" and a["labels"]["alertname"] == "InferenceRequestFailed"), None)
    inference_alert = wait(firing, seconds=55)
    with alertmanager(site.manifest.parent, site, accounts["duty-monitor"]) as wire:
        start = datetime.now(timezone.utc).isoformat()
        training_alert = {"labels": {"alertname": "TrainingCheckpointStalled", "severity": "P2"},
                          "annotations": {"summary": f"作业 {job} 仍在运行，但检查点停在第 {frozen['step']} 步。"},
                          "activeAt": start}
        response = wire.post("/api/v2/alerts", json=[
            {"labels": {**item["labels"], "resource": scope}, "annotations": item["annotations"],
             "startsAt": item["activeAt"]}
            for item, scope in [(inference_alert, lab.INFERENCE), (training_alert, f"slurm/job/{job}")]
        ])
        response.raise_for_status()
        cases = wait(lambda: rows if len(rows := site.api("GET", "overview")) == 2 else None, seconds=40)
        print("Alertmanager delivered both authenticated alerts.", file=sys.stderr, flush=True)
        targets = {item: next(row["id"] for row in cases if key in row["goal"]) for item, key in
                   [("inference", "InferenceRequestFailed"), ("training", "TrainingCheckpointStalled")]}
        subprocess.run(["node", str(Path(__file__).with_name("check_duty_workbench.cjs"))],
                       input=json.dumps({"url": site.url.split("/api/")[0], "operator": site.token,
                           "relief": accounts["relief"], "observer": accounts["observer"],
                           "cases": targets, "artifacts": str(artifacts.resolve())}), text=True, check=True)
    records = {}
    for service, case in targets.items():
        history = site.api("GET", f"cases/{case}")
        events = [(e["seq"], e["kind"], json.loads(e["payload"])) for e in history]
        receipts = [{"seq": seq, "binding": data["binding"], "value": json.loads(data["result"]["content"][0]["text"])}
                    for seq, kind, data in events if kind == "evidence.collected"]
        _, _, closed = next(entry for entry in events if entry[1] == "case.closed")
        assert closed["employee"] == provider.verifiers[service]
        assert sum(kind == "action.dispatching" for _, kind, _ in events) == 1
        assert any(kind == "case.handed_off" for _, kind, _ in events)
        approval = [(seq, data) for seq, kind, data in events if kind == "action.approved"]
        assert approval and approval[0][1]["by"] == "operator"
        assert closed["accepted_by"] == "relief"
        records[service] = {"case": case, "dispatches": 1, "receipts": receipts, "signoff": closed,
            "handoff": next(data for _, kind, data in events if kind == "case.handed_off"),
            "attachments": [{key: data[key] for key in ("name", "sha256")}
                            for _, kind, data in events if kind == "report.attached"],
            "events": [{"seq": seq, "kind": kind} for seq, kind, _ in events],
            "tools": [{k: trace[k] for k in ("agent", "tool", "referenced_documents") if k in trace}
                      for trace in site.api("GET", f"cases/{case}/executions") if trace["kind"] == "tool.completed"]}
    root = site.manifest.parent
    writes = [json.loads(line) for line in (root / "training-writes.jsonl").read_text().splitlines()]
    lookups = [json.loads(line) for line in (root / "training-lookups.jsonl").read_text().splitlines()]
    assert len(writes) == len(lookups) == 1 and writes[0]["operation"] == lookups[0]["lookup"] == records["training"]["signoff"]["action"]
    assert records["inference"]["receipts"][-1]["value"]["completion_id"] != baseline["completion_id"]
    return {"baseline": baseline, "inference_failure": inference_failure, "training_frozen": frozen,
            "training_writes": writes, "training_lookups": lookups, "cases": records}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", required=True, type=int)
    parser.add_argument("--artifacts", required=True, type=Path)
    args = parser.parse_args()
    result = run(args.job, args.artifacts)
    (args.artifacts / "receipts.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print("Passed both duty-workbench workload drills.")
