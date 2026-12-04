"""Exercise an actual upgrade and ADX deployment. The wire provider scripts only model decisions."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import tempfile
import threading
from collections import defaultdict
from http.server import ThreadingHTTPServer

import httpx

from check_channel_recovery import wait
from check_experience_contrast import local_site
from observability_model_fixture import Handler


class Wire(Handler):
    def choose(self, body):
        lab = self.server
        names = sorted(t["function"]["name"] for t in body.get("tools", []))
        chief = "delegate_task" in names
        if "ADX 动作" in str(body["messages"][-1].get("content", "")) and not chief:
            return "read_case_input", {}
        if body["messages"][-1]["role"] == "tool" and "action_receipts" in str(body["messages"][-1].get("content", "")):
            return None
        role = "chief" if chief or lab.stage.startswith("archive") else lab.stage + "-worker"
        lab.wire[lab.stage + "/" + role].add(tuple(names))
        messages = body["messages"]
        if messages[-1]["role"] == "tool":
            answer = str(messages[-1]["content"])
            lab.observed.append(answer)
            if lab.stage == "verify" and lab.calls["verify"] == 1:
                value = re.search(r"ADX-[0-9a-f]{16}", answer)
                if value:
                    lab.report = "# Independent verification\n\nObserved marker: " + value.group() + "\n"
        if chief:
            if lab.stage not in lab.sent:
                lab.sent.add(lab.stage)
                return "delegate_task", {"worker": lab.verifier if lab.stage == "verify" else lab.worker,
                                         "question": lab.stage + " case task"}
            return None
        if lab.stage.startswith("archive"):
            return ("read_case_input", {}) if messages[-1]["role"] == "user" else None
        if lab.stage == "operate":
            steps = [("read_case_experience", {"ref": ref}) for ref in lab.refs]
            steps.append(("request_sandbox_command", {"server": "adx", "binding": "marker", "command": lab.command, "expected": lab.marker}))
        elif lab.stage == "verify":
            steps = [("read_site_evidence", {"server": "adx", "binding": "marker-file"}),
                     ("deliver_case_attachment", {"name": "verification.md", "markdown": lab.report}),
                     ("deliver_case_attachment", {"name": "sample.bin", "content_base64": "AP8BAg=="})]
        else:
            steps = [("read_case_input", {})]
        index = lab.calls[lab.stage]
        if index < len(steps):
            lab.calls[lab.stage] += 1
            return steps[index]
        return None


def fingerprints(root):
    with sqlite3.connect(root / "aidc" / "agents.sqlite3") as db:
        return {row[0]: json.loads(row[1])["fingerprint"] for row in db.execute(
            "SELECT agent_id,snapshot_json FROM config_versions ORDER BY config_version")}


def run(old, connector, environment, browser=False):
    with (ThreadingHTTPServer(("127.0.0.1", 0), Wire) as model,
          tempfile.TemporaryDirectory(prefix="aidc-tools-policy-") as settings):
        threading.Thread(target=model.serve_forever, daemon=True).start()
        model.calls, model.wire = defaultdict(int), defaultdict(set)
        model.sent, model.observed = set(), []
        model.report = "# Independent verification\n\nSandbox marker matches.\n"
        model.stage = "baseline"
        policy_file = Path(settings) / "policy.json"
        policy_file.write_text('{"schema":"tiered_policy","defaults":{"*":"allow"},"tools":{}}')
        with local_site("wiretest", f"http://127.0.0.1:{model.server_port}/v1", checkout=old,
                        environment={"AIDC_HOST_POLICY_FILE": str(policy_file)}) as site:
            root = site.manifest.parent
            identities = json.loads((root / "ids").read_text())
            identities[0]["grants"] = ["approve"]
            (root / "ids").write_text(json.dumps(identities))
            site.api("POST", "team/chief", {})
            model.refs = [site.publish(kind, kind + "-check", "Read the sandbox marker",
                                       kind + "-publication-witness") for kind in ("skill", "memory")]
            model.worker = site.api("POST", "team", {"name": "Investigator", "specialty": "investigate",
                                                     "experience": model.refs})["id"]
            legacy = fingerprints(root)
            def settled(path, count):
                def finished():
                    assignments = site.api("GET", path + "/assignments")
                    return len(assignments) == count and all(
                        a["outcome"] == a["return_outcome"] == "completed" for a in assignments)
                wait(finished, seconds=60)

            before = "cases/" + site.api("POST", "cases", {"key": "old", "text": "baseline"})["id"]
            settled(before, 1)
            policy_file.write_text('{"schema":"tiered_policy","defaults":{"*":"ask"},'
                                   '"tools":{"delegate_task":"allow"}}')
            first_pid = site.restart()
            model.verifier = site.api("POST", "team", {"name": "Verifier", "specialty": "independent verification"})["id"]
            model.stage = "operate"
            policy = site.api("GET", "site/dispatch")
            paused = site.api("PUT", "site/dispatch", {"revision": policy["revision"], "paused": True, "active_limit": 1})
            case = site.api("POST", "cases", {"key": "operate", "text": "Run the authorized sandbox check"})["id"]
            path = "cases/" + case
            file = "/tmp/aidc-case-proof-" + secrets.token_hex(8)
            marker = "ADX-" + secrets.token_hex(8)
            model.marker = marker
            model.command = f"printf %s {marker} > {file}"
            after = ["content", 0, "text", "$json"]
            read = {"id": "marker-file", "method": "read_sandbox_text", "scope": environment, "cases": [case],
                    "employees": [model.verifier], "arguments": {"environment_id": environment, "path": file},
                    "after_action": {"server": "adx", "binding": "marker"}}
            action = {"id": "marker", "method": "command_run", "action_id_argument": "command_id",
                      "description": "Write a proof marker inside the test ADX sandbox", "scope": environment,
                      "cases": [case], "employees": [model.worker],
                      "command_mode": "proposed", "arguments": {"environment_id": environment},
                      "acknowledgement": [{"path": after + ["exit_code"], "equals": 0}],
                      "verification": {"server": "adx", "binding": "marker-file", "employees": [model.verifier],
                                       "expected_path": after + ["text"]}}
            site.manifest.write_text(json.dumps({"g4": {"adx": {**connector, "provider_kind": "adx", "reads": [read], "actions": [action]}}}))
            site.api("PUT", "site/dispatch", {"revision": paused["revision"], "paused": False, "active_limit": 1})
            settled(path, 1)
            def events(kind):
                return [e for e in site.api("GET", path) if e["kind"] == kind]
            proposal = json.loads(events("action.proposed")[0]["payload"])["id"]
            assert all(any(kind + "-publication-witness" in result for result in model.observed) for kind in ("skill", "memory"))
            trace = site.api("GET", path + "/executions")
            successful = [e for e in trace if e["kind"] == "tool.completed" and e["status"] == "succeeded"]
            assert [ref for e in successful for ref in e["referenced_documents"]] == model.refs
            assert json.loads(events("action.proposed")[0]["payload"])["command"] == model.command
            assert not events("action.dispatching")
            with httpx.Client(base_url=site.url, headers={"Authorization": "Bearer " + site.token,
                              "X-AIDC-Scene": secrets.token_hex(16)}, trust_env=False) as client:
                assert client.post(path + "/actions/" + proposal + "/approve").status_code == 403
                model.stage = "verify"
                if browser:
                    subprocess.run(["node", str(Path(__file__).with_name("check_case_attachment.cjs"))], check=True,
                                   text=True, input=json.dumps({"url": site.url.split("/api/")[0], "token": site.token,
                                                               "case": case, "command": model.command}))
                else:
                    client.put(path + "/scene?enabled=true").raise_for_status()
                    assert client.post(path + "/actions/" + proposal + "/approve").json()["state"] == "executed"
                second_pid = site.restart()
                assert first_pid != second_pid
                settled(path, 2)
                closed = site.api("POST", path + "/verify", {})
                assert closed["employee"] == model.verifier and closed["state"] == "closed"
                assert marker in model.report and any(marker in r for r in model.observed)
                attached = events("report.attached")[0]
                metadata = json.loads(attached["payload"])
                download = path + "/report-files/" + str(attached["seq"])
                assert metadata["sha256"] == hashlib.sha256(model.report.encode()).hexdigest()
                for stage in ("archive", "archive-restart"):
                    model.stage = stage
                    if stage.endswith("restart"):
                        site.restart()
                    turn = site.api("POST", path + "/messages", {"key": stage, "text": "Check the archived receipt"})["id"]
                    wait(lambda: any(e["delivery"] == turn for e in events("host.ended")))
                    assert model.wire[stage + "/chief"] == {("read_case_input",)}
                    assert client.get(download).content == model.report.encode()
                assert any('closed_at_seq' in r for r in model.observed)
                binary = events("report.attached")[1]
                assert client.get(path + "/report-files/" + str(binary["seq"])).content == base64.b64decode("AP8BAg==")
                assert client.get(before + "/report-files/" + str(attached["seq"])).status_code == 404
                assert client.get(download, headers={"Authorization": "Bearer invalid"}).status_code == 401
            if browser:
                subprocess.run(["node", str(Path(__file__).with_name("check_case_attachment.cjs"))], check=True,
                               text=True, input=json.dumps({"url": site.url.split("/api/")[0], "token": site.token,
                                                           "case": case, "sha256": metadata["sha256"]}))
            model.stage = "unbound"
            other = "cases/" + site.api("POST", "cases", {"key": "other", "text": "Investigate a different case"})["id"]
            settled(other, 1)
            expected = {"chief": {"delegate_task"}, "operate-worker": {"read_case_input", "read_case_experience",
                        "deliver_case_attachment", "request_sandbox_command"}, "verify-worker": {"read_case_input",
                        "read_site_evidence", "deliver_case_attachment"}, "unbound-worker": {"read_case_input",
                        "read_case_experience", "deliver_case_attachment"}}
            for stage in ("operate", "verify", "unbound"):
                for role in ("chief", stage + "-worker"):
                    assert model.wire[stage + "/" + role] == {tuple(sorted(expected[role] | ({"ask_case_operator"} if role.endswith("-worker") else set())))}, (stage, role, model.wire)
            assert all(fingerprints(root)[k] == v for k, v in legacy.items())
            assert len(events("action.dispatching")) == len(events("action.executed")) == 1
            return {"case": case, "tools_on_model_requests": {k: sorted(map(list,v)) for k,v in model.wire.items()},
                    "legacy_fingerprints_unchanged": len(legacy), "experience_reads": model.refs,
                    "environment": environment, "marker": marker, "verification_receipt": closed["receipt_seq"],
                    "action": proposal, "execution_receipt": json.loads(events("action.executed")[0]["payload"]),
                    "verified_as": model.verifier, "submitted_by": model.worker,
                    "binary_attachment": json.loads(binary["payload"]), "markdown": model.report,
                    "attachment": metadata, "application_pids": [first_pid, second_pid], "archive_reads": 2, "browser_download_checked": browser}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--old-checkout", type=Path, required=True)
    parser.add_argument("--connector", type=Path, required=True, help="Trusted ADX MCP transport JSON")
    parser.add_argument("--environment", required=True)
    parser.add_argument("--browser", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(args.old_checkout, json.loads(args.connector.read_text()), args.environment, args.browser), indent=2))
