"""Four pilot incidents driven through the real Web/API and ADX MCP entry points."""
import argparse
import concurrent.futures
import json
import os
from pathlib import Path
import secrets
import sqlite3
import subprocess
import tempfile
import threading
import time
from http.server import ThreadingHTTPServer

import httpx

from check_experience_contrast import local_site
from observability_model_fixture import Handler


class Wire(Handler):
    def choose(self, body):
        engine = self.server
        wire = body["messages"]
        names = {tool["function"]["name"] for tool in body.get("tools", [])}
        last = wire[-1]
        task = str(last.get("content", ""))
        question = next((str(message.get("content", "")) for message in reversed(wire)
                         if message["role"] == "user"), "")
        mode = engine.mode
        if "site_connection_check" in names:
            if self.headers.get("Authorization") not in engine.accepted_keys:
                raise AssertionError("Unexpected credential for connection check")
            return "site_connection_check", {}
        if self.headers.get("Authorization") != engine.runtime_key:
            engine.wrong_keys += 1
        else:
            engine.runtime_calls += 1
        if "delegate_task" in names:
            if last["role"] == "user" and ("PILOT " in task or "独立复验员工" in task):
                target = engine.verifier if "独立复验员工" in task else engine.worker
                if mode == "diagnosis":
                    return None
                return "delegate_task", {"worker": target, "question": "pilot " + (
                    "verify" if target == engine.verifier else mode)}
            return None
        if last["role"] == "tool":
            engine.receipts.append(task)
            if "pilot verify" in question and "action_receipts" in task:
                return "read_site_evidence", {"server": "adx", "binding": "verification-file"}
            if mode == "scope" and "site_unavailable" not in str(wire):
                return "site_unavailable", {}
            if mode == "scope" and not engine.scope_read_after:
                engine.scope_read_after = True
                engine.scope_denial = task
                engine.scope_denial_seconds = time.monotonic() - engine.scope_probe_started
                return "read_case_input", {}
            return None
        if "ADX 执行回执" in task or "已结束（退出码" in task:
            engine.notifications.append(task)
            return "read_case_input", {}
        if "pilot verify" in task:
            return "read_case_input", {}
        if "pilot failing" in task:
            return "request_sandbox_command", {"server": "adx", "binding": "command",
                                               "command": engine.failing_command, "expected": engine.marker}
        if mode == "scope" and "pilot scope" in question:
            if "read_site_evidence" in names and not engine.scope_offered:
                engine.scope_offered = True
                engine.scope_started = time.monotonic()
                return "read_site_evidence", {"server": "adx", "binding": "scope-observation"}
            if engine.scope_offered and "read_site_evidence" not in names:
                engine.scope_probe_started = time.monotonic()
                return "site_unavailable", {}
        return None

    def log_message(self, *_):
        pass


def wait_for(description, check, seconds=40):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(0.08)
    raise AssertionError(f"Timed out waiting for {description}")


def run(args):
    old_key = "pilot-baseline-" + secrets.token_hex(10)
    new_key = "pilot-rotated-" + secrets.token_hex(10)
    marker = "PILOT-" + secrets.token_hex(7)
    sandbox_file = "/tmp/" + marker.lower()
    environment = args.environment
    transport = json.loads(args.connector.read_text())
    expected_path = ["content", 0, "text", "$json", "text"]
    with ThreadingHTTPServer(("127.0.0.1", 0), Wire) as model:
        model.mode = "migration"
        model.accepted_keys = {"Bearer " + old_key, "Bearer " + new_key}
        model.runtime_key = "Bearer " + old_key
        model.wrong_keys, model.receipts, model.notifications = 0, [], []
        model.runtime_calls = 0
        model.marker = marker
        model.failing_command = f"printf '%s' {marker}; exit 3"
        threading.Thread(target=model.serve_forever, daemon=True).start()
        endpoint = f"http://127.0.0.1:{model.server_port}/v1"
        # A site policy file that predates new case tools. Its explicit ask is exercised on case four.
        with tempfile.TemporaryDirectory(prefix="aidc-pilot-policy-") as settings:
            policy_file = Path(settings) / "policy.json"
            policy_file.write_text('{"schema":"tiered_policy","defaults":{"*":"ask"},"tools":{"delegate_task":"allow"}}')
            evidence = run_site(args, model, endpoint, old_key, new_key, marker, sandbox_file, environment,
                                transport, expected_path, policy_file)
    return evidence


def run_site(args, model, endpoint, old_key, new_key, marker, sandbox_file, environment,
             transport, expected_path, policy_file):
    proof = {}
    environment_vars = {"AIDC_HOST_POLICY_FILE": str(policy_file)}
    with local_site("wiretest", endpoint, api_key=old_key, checkout=args.baseline,
                    environment=environment_vars) as site:
        root = site.manifest.parent
        identity_file = root / "ids"
        identities = json.loads(identity_file.read_text())
        identities[0]["grants"] = ["approve"]
        reviewer = secrets.token_urlsafe(32)
        identities.append({"tenant": "g4", "id": "reviewer", "role": "admin",
                           "token": reviewer, "grants": ["approve"]})
        identity_file.write_text(json.dumps(identities))
        profile = site.api("POST", "models", {
            "label": "pilot local fixture", "model": "wiretest", "endpoint": endpoint, "api_key": old_key,
        })["id"]
        site.api("POST", f"models/{profile}/probe", {})
        site.api("POST", f"models/{profile}/activate", {})
        chief = site.api("POST", "team/chief", {})["id"]
        model.worker = site.api("POST", "team", {"name": "Operator", "specialty": "pilot operator"})["id"]
        model.verifier = site.api("POST", "team", {"name": "Verifier", "specialty": "pilot verifier"})["id"]
        legacy_case = None
        if not args.scope_only:
            policy = site.api("GET", "site/dispatch")
            site.api("PUT", "site/dispatch", {"revision": policy["revision"], "paused": True, "active_limit": 0})
            legacy_case = site.api("POST", "cases", {"key": "failing", "text": "PILOT failing"})["id"]
        database = root / "aidc/agents.sqlite3"
        assert old_key.encode() in database.read_bytes()
        site.restart()
        assert old_key.encode() not in database.read_bytes()
        result = site.api("POST", f"models/{profile}/credential", {"api_key": new_key})
        assert result["ok"], result
        model.runtime_key = "Bearer " + new_key
        assert all(key.encode() not in database.read_bytes() for key in (old_key, new_key))
        team = site.api("GET", "team")
        assert {person["id"] for person in team} == {chief, model.worker, model.verifier}
        proof["credential_migration"] = {"legacy_snapshot_migrated": True, "rotated_same_profile": True}
        operator_client = httpx.Client(base_url=site.url, timeout=80, trust_env=False,
                                       headers={"Authorization": "Bearer " + site.token, "X-AIDC-Scene": "pilot-operator-session"})
        reviewer_client = httpx.Client(base_url=site.url, timeout=80, trust_env=False,
                                       headers={"Authorization": "Bearer " + reviewer, "X-AIDC-Scene": "pilot-reviewer-session"})

        def paths(case, kind):
            return [e for e in site.api("GET", case) if e["kind"] == kind]

        def no_deliveries():
            return not site.api("GET", "site/dispatch")["active"] and not site.api("GET", "site/dispatch")["queued"]

        def ticket(mode, existing=None):
            model.mode = mode
            policy = site.api("GET", "site/dispatch")
            paused = site.api("PUT", "site/dispatch", {"revision": policy["revision"], "paused": True, "active_limit": 0})
            case = existing or site.api("POST", "cases", {"key": mode, "text": "PILOT " + mode})["id"]
            read = {"id": "verification-file", "method": "read_sandbox_text", "scope": environment,
                    "cases": [case], "employees": [model.verifier],
                    "arguments": {"environment_id": environment, "path": sandbox_file},
                    "after_action": {"server": "adx", "binding": "command"}}
            action = {"id": "command", "method": "command_run", "action_id_argument": "command_id",
                      "description": "Pilot approved test command", "scope": environment, "cases": [case],
                      "employees": [model.worker], "command_mode": "proposed",
                      "arguments": {"environment_id": environment},
                      "verification": {"server": "adx", "binding": "verification-file",
                                       "employees": [model.verifier], "expected_path": expected_path}}
            site.manifest.write_text(json.dumps({"g4": {"adx": {**transport, "provider_kind": "adx",
                "reads": [read], "actions": [action]}}}))
            site.api("PUT", "site/dispatch", {"revision": paused["revision"], "paused": False, "active_limit": 0})
            return "cases/" + case

        def propose(case, command, expected=marker):
            response = operator_client.post(case + "/proposals?server=adx&binding=command",
                                            json={"command": command, "expected": expected, "reason": "Pilot reassessment"})
            response.raise_for_status()
            return response.json()["id"]

        def approve(case, ident, client=reviewer_client):
            client.put(case + "/scene?enabled=true").raise_for_status()
            return client.post(case + "/actions/" + ident + "/approve")

        def browser(case, **options):
            script = Path(__file__).with_name("check_case_attachment.cjs")
            subprocess.run(["node", str(script)], check=True, text=True,
                input=json.dumps({"url": site.url.split("/api/")[0], "token": reviewer,
                                  "case": case.split("/")[1], **options}))

        if not args.scope_only:
            failing = ticket("failing", legacy_case)
            event = wait_for("employee command proposal", lambda: paths(failing, "action.proposed"))[0]
            ident = json.loads(event["payload"])["id"]
            approval_started = time.monotonic()
            browser(failing, action=ident, command=model.failing_command, state="failed", expected=marker)
            approval_elapsed = time.monotonic() - approval_started
            assert approval_elapsed <= 10, approval_elapsed
            failure = json.loads(paths(failing, "action.failed")[0]["payload"])
            assert failure["command_result"]["exit_code"] == 3
            wait_for("result reaches requesting employee", lambda: any(marker in text and "action_receipts" in text
                                                                      for text in model.receipts))
            assert paths(failing, "command_result.queued")
            assert any(marker in notice for notice in model.notifications)
            wait_for("failed turn drains", no_deliveries)
            model.mode = "verification"
            incorrect = propose(failing, f"printf %s wrong > {sandbox_file}")
            assert paths(failing, "approval.requested")
            assert approve(failing, incorrect, operator_client).status_code == 403
            for invalid in ("printf first\nprintf second", "printf a\u202Eb", "printf a\u200Bb"):
                response = operator_client.post(failing + "/proposals?server=adx&binding=command",
                    json={"command": invalid, "expected": marker, "reason": "Invalid display characters"})
                assert response.status_code == 409, response.text
            duplicate = operator_client.post(failing + "/proposals?server=adx&binding=command",
                json={"command": "printf nosend", "expected": marker, "reason": "Duplicate experiment"})
            assert duplicate.status_code in (409, 422), duplicate.text
            browser(failing, action=incorrect, command=f"printf %s wrong > {sandbox_file}", expected=marker)
            wait_for("wrong independent receipt", lambda: paths(failing, "evidence.collected"))
            assert reviewer_client.post(failing + "/verify").status_code == 409
            wait_for("incorrect result drains", no_deliveries)
            correct = propose(failing, f"printf %s {marker} > {sandbox_file}")
            assert approve(failing, correct).json()["state"] == "executed"
            wait_for("new matching independent receipt", lambda: len(paths(failing, "evidence.collected")) >= 2)
            verified = reviewer_client.post(failing + "/verify")
            verified.raise_for_status()
            assert verified.json()["employee"] == model.verifier
            proof["command_failure"] = {"case": failing, "id": ident, "exit_code": 3, "worker_received_output": True,
                                        "browser_to_terminal_seconds": round(approval_elapsed, 2),
                                        "self_approval_http": 403, "wrong_verification_http": 409,
                                        "invalid_commands_rejected": 3, "extra_pending_proposal_rejected": True,
                                        "verified_action": correct, "verifier": model.verifier}
            wait_for("command case drains", no_deliveries)

            recovery = ticket("recovery")
            wait_for("recovery intake settles", no_deliveries)
            recover_action = propose(recovery, f"sleep 4; printf %s {marker} > {sandbox_file}")
            with concurrent.futures.ThreadPoolExecutor() as pool:
                pending = pool.submit(approve, recovery, recover_action)
                wait_for("dispatch before process crash", lambda: paths(recovery, "action.dispatching"))
                time.sleep(0.9)
                site.restart(crash=True)
                try:
                    pending.result(timeout=10)
                except httpx.HTTPError:
                    pass
            assert paths(recovery, "action.unknown")
            def reconcile():
                result = reviewer_client.post(recovery + "/actions/" + recover_action + "/reconcile")
                result.raise_for_status()
                return result.json() if result.json()["state"] == "executed" else None
            wait_for("ADX command id reconciled", reconcile)
            assert len(paths(recovery, "action.dispatching")) == 1
            proof["restart_reconciliation"] = {"case": recovery, "id": recover_action,
                                                "dispatches": 1, "unknown_reconciled": True}
            wait_for("restarted case drains", no_deliveries)

            diagnosis = ticket("diagnosis")
            wait_for("diagnosis intake settles", no_deliveries)
            browser(diagnosis, diagnosis="Confirmed duplicate alert by operator.")
            report = reviewer_client.get(diagnosis + "/report")
            assert "无现场动作" in report.text
            proof["diagnosis"] = {"case": diagnosis, "archive_http": 200, "dispatched_actions": 0}
        policy_file.write_text('{"schema":"tiered_policy","defaults":{"*":"ask"},'
                               '"tools":{"read_case_evidence":"ask","read_site_evidence":"ask"}}')
        model.scope_read_after = False
        model.scope_offered = False
        model.worker = site.api("POST", "team", {"name": "Case scope operator", "specialty": "observe scope"})["id"]
        policy = site.api("GET", "site/dispatch")
        paused = site.api("PUT", "site/dispatch", {"revision": policy["revision"], "paused": True, "active_limit": 0})
        scope_id = site.api("POST", "cases", {"key": "scope", "text": "PILOT scope"})["id"]
        scope = "cases/" + scope_id
        config = {"g4": {"adx": {**transport, "provider_kind": "adx", "reads": [
            {"id": "scope-observation", "method": "read_sandbox_text", "scope": environment,
             "cases": [scope_id], "employees": [model.worker],
             "arguments": {"environment_id": environment, "path": sandbox_file}}
        ]}}}
        site.manifest.write_text(json.dumps(config))
        model.mode = "scope"
        def revoke_while_waiting():
            def pending():
                for path in (root / "aidc").glob("*.sqlite3"):
                    with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as db:
                        if db.execute("SELECT 1 FROM sqlite_master WHERE name='permission_approvals'").fetchone():
                            return db.execute("SELECT request_id FROM permission_approvals WHERE status='pending'").fetchone()
                return None
            waiting = wait_for("persisted Core pause", pending)
            tmp = site.manifest.with_suffix(".replacement")
            tmp.write_text("{}")
            tmp.replace(site.manifest)
            return waiting[0]

        with concurrent.futures.ThreadPoolExecutor() as pool:
            revoke = pool.submit(revoke_while_waiting)
            site.api("PUT", "site/dispatch", {"revision": paused["revision"], "paused": False, "active_limit": 0})
            paused_request = revoke.result(timeout=42)
        wait_for("case authorization settles", no_deliveries)
        ended = [json.loads(event["payload"]) for event in paths(scope, "host.ended")]
        trace = site.api("GET", scope + "/executions")
        debug = {"offered": model.scope_offered, "read_after": model.scope_read_after,
                 "events": [event["kind"] for event in site.api("GET", scope)],
                 "ended": [event["outcome"] for event in ended],
                 "tools": [(event.get("tool"),event.get("status")) for event in trace if event.get("tool")]}
        if not model.scope_read_after:
            print("\n".join(line for line in (root / "site.log").read_text().splitlines()
                            if any(word in line for word in ("Error", "error", "Traceback", "fingerprint")))[-7000:])
        assert model.scope_offered and model.scope_read_after, debug
        assert paths(scope, "host.denied") and not paths(scope, "evidence.collected"), debug
        change = json.loads(paths(scope, "host.scope_changed")[0]["payload"])
        assert change["request_id"] == paused_request, debug
        retry = change["retry"]
        assert any(event["delivery"] == retry and json.loads(event["payload"])["outcome"] == "completed"
                   for event in paths(scope, "host.ended")), debug
        assert not any(event["outcome"] == "failed" for event in ended), debug
        assert 0 <= model.scope_denial_seconds <= 5, model.scope_denial_seconds
        assert "[PERMISSION_DENIED]" in model.scope_denial, model.scope_denial
        scope_elapsed = time.monotonic() - model.scope_started
        assert scope_elapsed <= 30, scope_elapsed
        proof["authorization"] = {"case": scope, "paused_request": paused_request, "grant_revoked": True,
                                  "continued": True, "unavailable_tool_executed": False,
                                  "retry_delivery": retry,
                                  "unavailable_tool_reply": model.scope_denial,
                                  "denial_seconds": round(model.scope_denial_seconds, 2),
                                  "case_drained_seconds": round(scope_elapsed, 2),
                                  "completed_tools": [e.get("tool") for e in trace if e.get("kind") == "tool.completed"]}
        proof["credential_migration"]["new_key_observed_in_model_requests"] = model.wrong_keys == 0
        proof["credential_migration"]["runtime_requests_with_new_key"] = model.runtime_calls
        proof["credential_migration"]["case_opened_before_migration"] = legacy_case
        assert model.wrong_keys == 0 and model.runtime_calls > 0
    return proof


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", required=True, type=Path)
    parser.add_argument("--connector", required=True, type=Path)
    parser.add_argument("--environment", required=True)
    parser.add_argument("--scope-only", action="store_true")
    print(json.dumps(run(parser.parse_args()), indent=2, ensure_ascii=False))
