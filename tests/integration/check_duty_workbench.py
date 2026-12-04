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
        if "site_connection_check" in tools:
            return "site_connection_check", {}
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
            if "已在原任务核对值班线索" in text:
                return delegate, {"worker": self.server.investigators["inference"], "question": "inference:propose"}
            if "安排独立复验" in text:
                return delegate, {"worker": self.server.verifiers[service], "question": f"{service}:verify"}
            if '"workers"' in text:
                return delegate, {"worker": self.server.investigators[service], "question": f"{service}:investigate"}
        if "值班线索：确认没有计划停机" in text and "read_site_evidence" in tools:
            assert "request_site_action" not in tools and "request_sandbox_command" not in tools
            if "read_site_evidence" not in called:
                return "read_site_evidence", {"server": "inference", "binding": "observe"}
        if any(f"{service}:{phase}" in text for phase in ("investigate", "verify", "propose")):
            verification = f"{service}:verify" in text
            reads = [name for name in tools if name.endswith("read_case_experience")]
            steps = []
            if reads:
                steps.extend((reads[0], {"ref": ref}) for ref in self.server.experience)
            if "inference:propose" not in text:
                steps.append(("read_site_evidence", {"server": service, "binding": "verify" if verification else "observe"}))
            if verification:
                steps.append(("deliver_case_attachment", {"name": "verification.md",
                    "markdown": f"# 独立复验\n\n已从 {service} 的独立工具采集本案现场观测，编号请见工单回执。"}))
            elif getattr(self.server, "continuity", False) and service == "inference" and "inference:investigate" in text:
                steps.append(("ask_case_operator", {"question": "请确认当前是否有计划停机。"}))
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
        if "值班线索：确认没有计划停机" in text and any(
                call["function"]["name"] == "read_site_evidence"
                for message in messages[last_user + 1:] for call in message.get("tool_calls", [])):
            return "已在原任务核对值班线索。"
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
  repeat_interval: 3s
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
RECEIPT_PATH = ["content", 0, "text", "$json"]
LAB_ENV = ("LIMA_HOME", "DOCKER_HOST", *LAB_DEFAULTS)


def lab_environment():
    return {"LIMA_HOME": os.environ.get("LIMA_HOME", str(Path.home() / ".lima")),
            "DOCKER_HOST": os.environ.get("DOCKER_HOST", f"unix://{Path.home()}/.docker/run/docker.sock"),
            **{name: os.environ.get(name, default) for name, default in LAB_DEFAULTS.items()}}


def publish(site, provider, job, frozen_step, *, fixture=lab):
    path = RECEIPT_PATH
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
        if service == "inference" and hasattr(fixture, "inference_lookup"):
            reads.append({"id": "lookup", "alert_match": match, "scope": scope, "employees": [],
                          "method": "inference_lookup", "arguments": {}})
        action = {"id": "restore", "alert_match": match, "scope": scope, "employees": [inv],
                  "method": "training_requeue" if service == "training" else "inference_restore",
                  "action_id_argument": "operation", "arguments": args, "agent_proposable": True,
                  "description": "从检查点重新排队" if service == "training" else "恢复推理副本到 1",
                  "decision": {"basis": f"本案 {scope} 的观测回执", "prerequisite": "目标是隔离的验收工作负载",
                               "benefit": "恢复业务进度", "cost": "仅影响本案对象", "risk": "恢复期间可能短暂停顿",
                               "inaction": "请求继续失败或训练无进展", "rollback": "按站点记录核对并通知当班人员"},
                  "acknowledgement": [field("state", "executed")],
                  "verification": {"server": service, "binding": "verify", "employees": [verifier], "checks": postconditions}}
        if any(item["id"] == "lookup" for item in reads):
            action["reconciliation"] = {"read_binding": "lookup", "id_argument": "operation",
                "id_path": path + ["operation"], "scope_path": path + ["target"], "checks": [field("state", "executed")]}
        connectors[service] = {"command": sys.executable, "transport": "stdio", "env_refs": LAB_ENV,
            "args": [str(Path(fixture.__file__)), str(site.manifest.parent)], "reads": reads, "actions": [action]}
    site.manifest.write_text(json.dumps({"g4": connectors}))


def setup_identities(site):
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
    assert not site.api("GET", "team")
    return accounts


def setup_workers(site, provider):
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


def setup_site(site, provider):
    """Prepare the shared fixture used by the existing isolated fault scenarios."""
    accounts = setup_identities(site)
    site.api("POST", "team/chief", {})
    setup_workers(site, provider)
    now = datetime.now(timezone.utc)
    site.api("POST", "duty/shifts", {"primary": "operator", "backup": "relief", "severity": "P2",
             "starts": (now - timedelta(minutes=1)).isoformat(), "ends": (now + timedelta(hours=1)).isoformat(),
             "timeout_minutes": 10})
    return accounts



def run(job, artifacts, *, takeover_drill=False):
    artifacts.mkdir(mode=0o700, parents=True, exist_ok=True)
    with ThreadingHTTPServer(("127.0.0.1", 0), DutyModel) as provider:
        serve = threading.Thread(target=provider.serve_forever, daemon=True)
        serve.start()
        try:
            catalog = artifacts / "connector-catalog.json"
            catalog.write_text(json.dumps({"g4": {"workload-observation": {
                "transport": "stdio", "command": sys.executable, "args": [lab.__file__, str(artifacts)],
                "env_refs": LAB_ENV, "reads": [
                    {"id": "inference-status", "method": "workload_status", "scope": lab.INFERENCE,
                     "workspace": {"kind": "resource", "title": "测试推理工作负载",
                                   "fields": {"就绪副本": RECEIPT_PATH + ["ready_replicas"]}}},
                    {"id": "training-status", "method": "training_observe", "scope": f"slurm/job/{job}",
                     "arguments": {"job": job},
                     "workspace": {"kind": "resource", "title": "测试续训作业",
                                   "fields": {"检查点步数": RECEIPT_PATH + ["step"]}}},
                ],
            }}}))
            with local_site(None, None, environment={**lab_environment(),
                            "AIDC_PROVIDER_CATALOG_FILE": str(catalog)}) as site:
                try:
                    return live(site, provider, job, artifacts, takeover_drill=takeover_drill)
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


def live(site, provider, job, artifacts, *, takeover_drill=False):
    provider.continuity = True
    accounts = setup_identities(site)
    artifacts.mkdir(parents=True, exist_ok=True)
    browser_input = {"url": site.url.removesuffix("/api/"), "operator": site.token, "relief": accounts["relief"],
                     "observer": accounts["observer"], "artifacts": str(artifacts.resolve()), "takeover_drill": takeover_drill,
                     "model_endpoint": f"http://127.0.0.1:{provider.server_port}/v1"}

    def browse(mode, **data):
        with subprocess.Popen(["node", str(Path(__file__).with_name("check_duty_workbench.cjs"))],
                              stdin=subprocess.PIPE, text=True) as browser:
            browser.stdin.write(json.dumps({**browser_input, "mode": mode, **data}))
            browser.stdin.close()
            acknowledgements = {}
            deadline = time.monotonic() + 510
            while browser.poll() is None:
                if time.monotonic() > deadline:
                    browser.kill()
                    raise TimeoutError(f"Browser stage {mode} did not complete")
                committed = site.manifest.parent / "training-write-committed"
                if takeover_drill and committed.is_file() and not (artifacts / "training-written.ready").exists():
                    (artifacts / "training-written.ready").touch()
                for stage in ("inference-pending-clue", "training-unknown-action"):
                    if stage not in acknowledgements and (artifacts / (stage + ".restart")).is_file():
                        if stage == "training-unknown-action" and not committed.is_file():
                            continue
                        if stage == "training-unknown-action":
                            assert any(row.get("unsettled") and not row.get("unknown_action")
                                       for row in site.api("GET", "overview")), "Crash must precede the lost-receipt result"
                        pid = site.restart(crash=True)
                        acknowledgements[stage] = pid
                        (artifacts / (stage + ".restarted")).write_text(str(pid))
                time.sleep(.2)
            if browser.returncode:
                raise subprocess.CalledProcessError(browser.returncode, "check_duty_workbench.cjs")
        return acknowledgements

    browse("configure")
    setup_workers(site, provider)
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
        def send(item, scope):
            response = wire.post("/api/v2/alerts", json=[
                {"labels": {**item["labels"], "resource": scope}, "annotations": item["annotations"],
                 "startsAt": item["activeAt"]}
            ])
            response.raise_for_status()

        send(inference_alert, lab.INFERENCE)
        first = wait(lambda: next(iter(site.api("GET", "site/alert-admissions")), None), seconds=35)
        assert first["mode"] == "observe" and first["case_id"] is None and not site.api("GET", "overview")
        assert first["rule"] == "推理请求失败"
        send(inference_alert, lab.INFERENCE)
        time.sleep(4)
        assert [row["id"] for row in site.api("GET", "site/alert-admissions")] == [first["id"]]
        assert not site.api("GET", "overview")
        browse("promote")
        inference_case, = site.api("GET", "overview")
        browse("enable-auto")
        # Another retry of the already-promoted lifetime must keep its original routing.
        send(inference_alert, lab.INFERENCE)
        send(training_alert, f"slurm/job/{job}")
        unmatched = {"labels": {"alertname": "UnmatchedAcceptanceSignal"}, "annotations": {}, "activeAt": start}
        send(unmatched, lab.INFERENCE)
        admissions = wait(lambda: rows if len(rows := site.api("GET", "site/alert-admissions")) == 3 else None, seconds=40)
        assert next(row for row in admissions if row["title"].endswith("UnmatchedAcceptanceSignal"))["mode"] == "unmatched"
        cases = wait(lambda: rows if len(rows := site.api("GET", "overview")) == 2 else None, seconds=40)
        targets = {"inference": inference_case["id"],
                   "training": next(row["id"] for row in cases if "TrainingCheckpointStalled" in row["goal"])}
        print("Alertmanager delivered observation, automatic and unmatched decisions.", file=sys.stderr, flush=True)
        (site.manifest.parent / "hold-training-receipt").touch()
        restarts = browse("workloads", cases=targets)
        assert set(restarts) == {"inference-pending-clue", "training-unknown-action"}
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
        takeover = None
        if takeover_drill and service == "training":
            changed, expired, started, unknown, taken, checked, resumed = (
                next((seq, data) for seq, kind, data in events if kind == target and condition(data))
                for target, condition in [
                    ("case.replanned", lambda d: bool(d["expired_actions"])), ("action.expired", lambda d: True),
                    ("action.dispatching", lambda d: True), ("action.unknown", lambda d: True),
                    ("site.takeover", lambda d: d["enabled"]), ("action.checked", lambda d: True),
                    ("site.takeover", lambda d: not d["enabled"]),
                ])
            assert expired[0] < changed[0] < started[0] < taken[0] < unknown[0] < checked[0] < resumed[0]
            assert checked[1]["id"] == unknown[1]["id"] == started[1]["id"] == closed["action"]
            assert expired[1]["id"] in changed[1]["expired_actions"] and expired[1]["id"] != closed["action"]
            takeover = {"old_proposal": expired[1]["id"], "action": closed["action"], "replan_seq": changed[0],
                        "dispatch_seq": started[0], "unknown_seq": unknown[0], "takeover_seq": taken[0],
                        "lookup_seq": checked[0], "release_seq": resumed[0]}
        records[service] = {"case": case, **({"takeover": takeover} if takeover else {}), "dispatches": 1, "receipts": receipts, "signoff": closed,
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
    investigation = records["inference"]["events"]
    assert sum(event["kind"] == "attention.requested" for event in investigation) == 1
    assert sum(event["kind"] == "attention.answered" for event in investigation) == 1
    assert sum(event["kind"] == "assignment_followup.queued" for event in investigation) == 1
    return {"baseline": baseline, "inference_failure": inference_failure, "training_frozen": frozen,
            "admissions": admissions, "site_restarts": restarts,
            "training_writes": writes, "training_lookups": lookups, "cases": records}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--job", required=True, type=int)
    parser.add_argument("--artifacts", required=True, type=Path)
    parser.add_argument("--takeover-drill", action="store_true")
    args = parser.parse_args()
    result = run(args.job, args.artifacts, takeover_drill=args.takeover_drill)
    (args.artifacts / "receipts.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print("Passed both duty-workbench workload drills.")
