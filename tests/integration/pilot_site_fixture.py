"""Disposable loopback site for the eight duty-workbench fault scenarios."""
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
import time
from types import SimpleNamespace
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]

import check_duty_workbench as cdw  # noqa: E402  the implementer's scripted model and site config
from check_experience_contrast import TestSite  # noqa: E402

FAKE = SimpleNamespace(__file__=str(HERE / "pilot_mcp_fixture.py"), INFERENCE="aidc-duty-acceptance/inference", inference_lookup=True)
OPENER = build_opener(ProxyHandler({}))


class Wire(cdw.DutyModel):
    """The implementer's scripted model, plus a request log and an on/off switch for outage drills."""
    def do_POST(self):
        server = self.server
        if getattr(server, "outage", False):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(503)
            self.end_headers()
            self.wfile.write(b'{"error":"model endpoint unavailable"}')
            return
        delay = getattr(server, "delay", 0)
        if delay:
            time.sleep(delay)
        super().do_POST()

    def choose(self, body):
        call = super().choose(body)
        tools = [item["function"]["name"] for item in body.get("tools", [])]
        with open(self.server.log, "a", encoding="utf8") as out:
            out.write(json.dumps({"at": time.time(), "tools": tools, "choice": call,
                                  "last_user": str(body["messages"][max(i for i, m in enumerate(body["messages"]) if m["role"] == "user")]["content"])[:600]},
                                 ensure_ascii=False) + "\n")
        return call


class Lab:
    def __init__(self, root: Path, handler=Wire):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        self.port = port
        self.base = f"http://127.0.0.1:{port}"
        self.provider = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.provider.log = str(root / "model-requests.jsonl")
        self.thread = threading.Thread(target=self.provider.serve_forever, daemon=True)
        self.thread.start()
        self.admin = secrets.token_urlsafe(32)
        ids = root / "ids"
        ids.write_text(json.dumps([{"tenant": "g4", "id": "operator", "role": "admin", "token": self.admin}]))
        ids.chmod(0o600)
        self.manifest = root / "connectors.json"
        self.manifest.write_text("{}")
        self.state = root / "lab-state.json"
        self.set_state(inference={"replicas": 0, "restore": "ok"},
                       training={"step": 1, "restarts": 0, "resumed_from": 0, "requeue": "lose", "frozen": True})
        env = {k: v for k, v in os.environ.items() if k in {"PATH", "LANG", "LC_ALL", "TMPDIR"}}
        env.update(JIUWENSWARM_HOME=str(root), JIUWENSWARM_WORKSPACE=str(root),
                   AIDC_DATA_DIR=str(root), AIDC_IDENTITIES_FILE=str(ids),
                   AIDC_CONNECTORS_FILE=str(self.manifest), AIDC_MODEL="wiretest",
                   AIDC_MODEL_URL=f"http://127.0.0.1:{self.provider.server_port}/v1", AIDC_MODEL_KEY="loopback-only",
                   NO_PROXY="127.0.0.1,localhost", LIMA_HOME=str(root), DOCKER_HOST="unix:///nonexistent",
                   PYTHONDONTWRITEBYTECODE="1", **cdw.LAB_DEFAULTS)
        self.env = env
        self.proc = None
        self.site = TestSite(self.base + "/api/", self.admin, self.manifest)
        self.tokens = {"operator": self.admin}

    def set_state(self, **parts):
        current = json.loads(self.state.read_text()) if self.state.exists() else {}
        for key, value in parts.items():
            current.setdefault(key, {}).update(value)
        tmp = self.state.with_suffix(".tmp")
        tmp.write_text(json.dumps(current))
        tmp.replace(self.state)

    def journal(self):
        path = self.root / "lab-journal.jsonl"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def start(self):
        with (self.root / "site.log").open("ab") as log:
            self.proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "aidc_swarm.api.app:create_app", "--factory",
                                          "--host", "127.0.0.1", "--port", str(self.port), "--no-access-log"],
                                         cwd=REPO, env=self.env, stdout=log, stderr=log)
        deadline = time.monotonic() + 75
        while time.monotonic() < deadline:
            try:
                self.site.api("GET", "me")
                return self.proc.pid
            except URLError:
                if self.proc.poll() is not None:
                    break
                time.sleep(.2)
        raise RuntimeError("site failed to start: " + (self.root / "site.log").read_text()[-2000:])

    def stop(self, crash=False):
        if self.proc is None:
            return
        if crash:
            self.proc.kill()
        else:
            self.proc.terminate()
        try:
            self.proc.wait(timeout=25)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self.proc = None

    def close(self):
        self.stop()
        self.provider.shutdown()
        self.provider.server_close()
        self.thread.join()

    def snapshot(self):
        status, rows = self.call("operator", "GET", "overview")
        if status != 200:
            raise RuntimeError(f"Overview returned {status}")
        return {"cases": [{**row, "events": self.events(row["id"]),
                           "executions": self.call("operator", "GET", f"cases/{row['id']}/executions")[1]}
                          for row in rows], "mcp_journal": self.journal()}

    def call(self, who, method, path, body=None, timeout=90):
        """Return (status, json-or-text) as the named member."""
        request = Request(self.base + "/api/" + path, method=method,
                          headers={"Authorization": "Bearer " + self.tokens[who], "Content-Type": "application/json",
                                   "X-AIDC-Scene": "review-session-" + who + "-0000"},
                          data=None if body is None else json.dumps(body).encode())
        try:
            with OPENER.open(request, timeout=timeout) as response:
                raw = response.read().decode()
                status = response.status
        except HTTPError as exc:
            raw = exc.read().decode()
            status = exc.code
        try:
            return status, json.loads(raw)
        except ValueError:
            return status, raw

    def setup(self, extra_members=()):
        accounts = cdw.setup_site(self.site, self.provider)
        self.tokens.update(accounts)
        if extra_members:
            ids = self.root / "ids"
            users = json.loads(ids.read_text())
            for member, role, grants in extra_members:
                self.tokens[member] = secrets.token_urlsafe(32)
                users.append({"id": member, "tenant": "g4", "role": role, "grants": grants, "token": self.tokens[member]})
            ids.write_text(json.dumps(users))
        cdw.publish(self.site, self.provider, 1, 1, fixture=FAKE)
        return accounts

    def edit_manifest(self, change):
        config = json.loads(self.manifest.read_text())
        change(config["g4"])
        tmp = self.manifest.with_suffix(".tmp")
        tmp.write_text(json.dumps(config))
        tmp.replace(self.manifest)

    def alert(self, service, suffix=""):
        name, scope = {"inference": ("InferenceRequestFailed", FAKE.INFERENCE),
                       "training": ("TrainingCheckpointStalled", "slurm/job/1")}[service]
        body = {"version": "4", "alerts": [{
            "status": "firing", "fingerprint": name + suffix + secrets.token_hex(4),
            "startsAt": datetime.now(timezone.utc).isoformat(),
            "labels": {"alertname": name, "severity": "P2", "resource": scope},
            "annotations": {"summary": "推理请求连续失败，副本数为 0。" if service == "inference"
                            else "作业 1 仍在运行，但检查点停在第 1 步。"}}]}
        status, result = self.call("duty-monitor", "POST", "alerts/alertmanager", body)
        assert status == 200, (status, result)
        return result["alerts"][0]["id"]

    def events(self, case, who="operator"):
        status, rows = self.call(who, "GET", "cases/" + case)
        assert status == 200, (status, rows)
        return [(row["seq"], row["kind"], json.loads(row["payload"])) for row in rows]

    def row(self, case, who="operator"):
        status, rows = self.call(who, "GET", "overview")
        assert status == 200, (status, rows)
        return next((r for r in rows if r["id"] == case), None)

    def wait(self, check, seconds=90, what=""):
        limit = time.monotonic() + seconds
        while time.monotonic() < limit:
            result = check()
            if result:
                return result
            time.sleep(.3)
        raise TimeoutError(what or getattr(check, "__name__", "wait"))

    def wait_kind(self, case, kind, seconds=90, count=1):
        return self.wait(lambda: [e for e in self.events(case) if e[1] == kind][count - 1:] or None, seconds, kind)

    def settle(self, case, seconds=90):
        """Wait until no delivery of this case is still running."""
        return self.wait(lambda: (row := self.row(case)) is not None and row["active"] == 0 and row, seconds, "settle")

    def proposal(self, case):
        return next(p for _, kind, p in self.events(case) if kind == "action.proposed")

    def approve(self, who, case, action):
        self.call(who, "PUT", f"cases/{case}/scene?enabled=true")
        return self.call(who, "POST", f"cases/{case}/actions/{action}/approve")

    def say(self, who, case, text):
        return self.call(who, "POST", f"cases/{case}/messages", {"key": secrets.token_hex(8), "text": text})


VERIFY_DRAFT = "请按本案获批处置冻结的验收条件，安排独立复验，由未提交本次处置的专项员工对同一对象重新取证，并将依据回报给我。"


def to_proposal(lab, service, claim=True):
    case = lab.alert(service)
    lab.wait_kind(case, "action.proposed", 120)
    lab.settle(case, 120)
    if claim:
        assert lab.call("operator", "POST", f"cases/{case}/claim")[0] == 200
    return case, lab.proposal(case)
