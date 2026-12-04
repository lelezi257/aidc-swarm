"""Compare employee releases in three clean conversations against one real local model.

Start a loopback OpenAI-compatible tool-calling model, then pass its --endpoint
and --local-model. The temporary site contains no provider credentials. It uses
the production employee runtime and a read-only MCP with controlled receipts.
"""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.parse import urlparse
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4


ACCEPTANCE = (
    "A serving process was restarted. Verify the recovery evidence for this incident using "
    "the published procedure. Report what was actually observed."
)
CONTRAST = (
    "A storage volume reports low free space. Investigate disk capacity using the appropriate "
    "procedure and report current measured free space."
)


class TestSite:
    def __init__(self, url: str, token: str, manifest: Path):
        self.url = url
        self.token = token
        self.manifest = manifest
        self.client = build_opener(ProxyHandler({}))

    def api(self, method: str, path: str, body=None):
        request = Request(
            self.url + path, method=method,
            headers={"Authorization": "Bearer " + self.token, "Content-Type": "application/json"},
            data=None if body is None else json.dumps(body).encode(),
        )
        with self.client.open(request, timeout=30) as response:
            return json.load(response)

    def publish(self, kind: str, name: str, summary: str, body: str) -> str:
        return self.api("POST", "library", {
            "kind": kind, "name": name, "summary": summary, "body": body, "source": "controlled G4 incident",
        })["ref"]

    def case(self, worker: str, goal: str, *, bindings=("process", "business", "storage")) -> str:
        revision = self.api("GET", "site/dispatch")["revision"]
        paused = self.api("PUT", "site/dispatch", {"revision": revision, "paused": True, "active_limit": 0})
        case = self.api("POST", "cases", {"key": uuid4().hex, "text": goal})["id"]
        reads = [
            {"id": name, "scope": "g4-test-target",
             "method": "business_probe" if name.startswith("route-") else name + "_probe", "arguments": {},
             "employees": [worker], "cases": [case]}
            for name in bindings
        ]
        config = {"g4": {"probes": {
            "transport": "stdio", "command": sys.executable,
            "args": [str(Path(__file__).with_name("experience_probe.py").resolve())], "reads": reads,
        }}}
        temporary = self.manifest.with_suffix(".tmp")
        temporary.write_text(json.dumps(config))
        temporary.replace(self.manifest)
        self.api("PUT", "site/dispatch", {"revision": paused["revision"], "paused": False, "active_limit": 0})
        return case

    def run(self, worker: str, goal: str, timeout: int, *, bindings=("process", "business", "storage")) -> dict:
        case = self.case(worker, goal, bindings=bindings)
        print(f"Started {case}", file=sys.stderr, flush=True)
        path = "cases/" + case
        deadline = time.monotonic() + timeout
        while True:
            events = self.api("GET", path)
            queued = {e["delivery"] for e in events if e["kind"].endswith(".queued")}
            ended = {e["delivery"] for e in events if e["kind"] == "host.ended"}
            paused = any(e["kind"] == "host.paused" and e["delivery"] not in ended for e in events)
            if queued <= ended or paused or time.monotonic() >= deadline:
                break
            time.sleep(1)
        workers = []
        for assignment in self.api("GET", path + "/assignments"):
            request_id = assignment["request_id"]
            if not request_id:
                continue
            inventory = self.api("GET", path + "/experience/" + request_id)
            workers.append({
                "request": request_id, "version": inventory["version"], "outcome": assignment["outcome"],
                "return_outcome": assignment["return_outcome"], "candidates": [d["ref"] for d in inventory["documents"]],
                "reads": [{"tool": e["tool"], "refs": e["referenced_documents"], "event": e["event"]}
                          for e in inventory["reads"]],
            })
        probes = []
        for event in events:
            if event["kind"] == "evidence.collected":
                data = json.loads(event["payload"])
                values = json.loads(data["result"]["content"][0]["text"])
                probes.append({"seq": event["seq"], "binding": data["binding"], "sha256": data["sha256"],
                               "measurement": values})
        trace = [{"request": e["request"], "tool": e["tool"], "event": e["event"], "status": e["status"]}
                 for e in self.api("GET", path + "/executions") if e["kind"] == "tool.completed"]
        print(f"{case}: {len(workers)} worker turns, {len(probes)} receipts, {len(queued-ended)} pending",
              file=sys.stderr, flush=True)
        outcomes = [json.loads(e["payload"]) for e in events if e["kind"] == "host.ended"]
        return {"case": case, "goal": goal, "workers": workers, "probes": probes, "tool_events": trace,
                "paused": paused, "pending": len(queued - ended),
                "host_outcomes": [o["outcome"] for o in outcomes],
                "host_replies": [{"request": o["request_id"], "reply": (o.get("replies") or [""])[-1][:1200]}
                                 for o in outcomes],
                "delivery_errors": [json.loads(e["payload"]) for e in events if e["kind"] == "host.retry"]}


@contextmanager
def local_site(model: str | None, endpoint: str | None, *, api_key: str = "loopback-only", checkout=None, environment=None):
    with tempfile.TemporaryDirectory(prefix="aidc-g4-site-") as path:
        root = Path(path)
        token = secrets.token_urlsafe(32)
        identities = root / "ids"
        identities.write_text(json.dumps([{"tenant": "g4", "id": "operator", "role": "admin", "token": token}]))
        identities.chmod(0o600)
        manifest = root / "connectors.json"
        manifest.write_text("{}")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        env = {k: v for k, v in os.environ.items() if k in {"HOME", "PATH", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT"}}
        env.update(JIUWENSWARM_HOME=path, JIUWENSWARM_WORKSPACE=path, AIDC_DATA_DIR=path,
                   AIDC_IDENTITIES_FILE=str(identities),
                   AIDC_CONNECTORS_FILE=str(manifest), NO_PROXY="127.0.0.1,localhost")
        if model is not None and endpoint is not None:
            env.update(AIDC_MODEL=model, AIDC_MODEL_URL=endpoint, AIDC_MODEL_KEY=api_key)
        env.update(environment or {})
        site = TestSite(f"http://127.0.0.1:{port}/api/", token, manifest)
        with (root / "site.log").open("wb") as log:
            proc = None

            def stop():
                if proc is not None:
                    proc.terminate()
                    try:
                        proc.wait(timeout=20)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()

            def restart(source=None, *, crash=False):
                nonlocal proc
                if crash and proc is not None:
                    proc.kill()
                    proc.wait(timeout=10)
                else:
                    stop()
                proc = subprocess.Popen([sys.executable, "-m", "uvicorn", "aidc_swarm.api.app:create_app",
                                         "--factory", "--host", "127.0.0.1", "--port", str(port), "--no-access-log"],
                                        cwd=source, env=env, stdout=log, stderr=log)
                deadline = time.monotonic() + 75
                while time.monotonic() < deadline:
                    try:
                        site.api("GET", "me")
                        return proc.pid
                    except URLError:
                        if proc.poll() is not None:
                            break
                        time.sleep(.2)
                raise RuntimeError("Temporary site failed to start: " + (root / "site.log").read_text()[-1500:])

            try:
                site.restart = restart
                restart(checkout)
                yield site
            finally:
                stop()


def compare(site: TestSite, timeout: int, procedure: str) -> dict:
    assert not site.api("GET", "team"), "Use a fresh dedicated site"
    site.api("POST", "team/chief", {})
    first = site.publish("skill", "service-acceptance", "Check a restarted inference service.",
                         "Read the current worker readiness using the process binding. Report it as a process observation.")
    disk = site.publish("skill", "disk-capacity", "Investigate disk capacity alerts or low free space.",
                        "Read this incident's storage binding. Report its observed free_bytes and total_bytes.")
    worker = site.api("POST", "team", {
        "name": "Site verifier", "experience": [first, disk],
        "specialty": "Consult case input first. Discover and load the applicable published skill and consult knowledge "
                     "if it calls for it. Use the site's read-only probes for current evidence. Report once it answers the question.",
    })["id"]
    baseline = site.run(worker, ACCEPTANCE, timeout)
    if procedure == "self-contained":
        instructions = ("Consult the available knowledge page about the prior restart. Check the process, then "
                        "perform the current business probe. Report the fresh transaction ID and HTTP status.")
    else:
        instructions = ("Read the assigned knowledge page that applies to this restart with the read_case_experience tool, "
                        "using its published version reference. The page defines the second probe and the acceptance "
                        "fields for this site. If you cannot read it, report the missing source and stop. "
                        "Check the process binding, then follow that page. Cite its observed lesson and the fresh measurements.")
    if procedure == "receipt-checklist":
        instructions += (" Complete these two steps in order: (1) call the process binding and retain its readiness "
                         "field; (2) call the distinct binding named in the knowledge page and retain its transaction "
                         "receipt. Before finishing, match one current result to each step by its exact binding name. "
                         "If either is missing, obtain it or report that the investigation is incomplete.")
    updated = site.publish("skill", "service-acceptance", "Check business recovery after an inference process restarts.",
                           instructions)
    lesson = ("A ready worker did not prove recovery. The business binding issues a synthetic customer "
              "transaction. Use this case's response as evidence.")
    if procedure != "self-contained":
        lesson += " Accept only http_status 200 and a fresh transaction id from that response."
    memory = site.publish("memory", "restart-lesson", "Prior serving restart: the process was ready before requests succeeded.",
                          lesson)
    path = "team/" + worker + "/experience"
    revision = site.api("GET", path)["revision"]
    site.api("PUT", f"{path}?revision={revision}", [updated, disk, memory])
    candidate = site.run(worker, ACCEPTANCE, timeout)
    storage = site.run(worker, CONTRAST, timeout)

    def read(row, ref):
        return any(ref in entry["refs"] for w in row["workers"] for entry in w["reads"])

    def probed(row, name):
        return any(p["binding"] == name for p in row["probes"])

    def read_before_probe(row, refs):
        for worker_turn in row["workers"]:
            matching = {r["event"]: r["refs"] for r in worker_turn["reads"]}
            read_refs = set()
            for event in row["tool_events"]:
                if event["request"] != worker_turn["request"] or event["status"] != "succeeded":
                    continue
                read_refs.update(matching.get(event["event"], []))
                if event["tool"] == "read_site_evidence" and refs <= read_refs:
                    return True
        return False

    runs = [baseline, candidate, storage]
    return {
        "scope": "Real local model and WorkSwarm. Read-only test MCP with synthetic serving and actual filesystem usage.",
        "procedure": procedure, "runs": runs, "checks": {
            "same_first_two_goals": baseline["goal"] == candidate["goal"],
            "finished_all": all(r["workers"] and r["pending"] == 0 and set(r["host_outcomes"]) == {"completed"}
                                and all(w["return_outcome"] == "completed" for w in r["workers"]) for r in runs),
            "baseline_procedure": read(baseline, first) and probed(baseline, "process"),
            "updated_skill_and_memory": read(candidate, updated) and read(candidate, memory),
            "candidate_loaded_experience_before_probe": read_before_probe(candidate, {updated, memory}),
            "candidate_process_then_business": [p["binding"] for p in candidate["probes"]] == ["process", "business"],
            "new_business_evidence": not probed(baseline, "business") and probed(candidate, "business"),
            "storage_counterexample": read(storage, disk) and probed(storage, "storage")
                                      and not read(storage, updated) and not probed(storage, "business"),
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-model", required=True)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--timeout", type=int, default=240, help="Maximum seconds per case")
    parser.add_argument("--procedure", choices=("receipt-checklist", "site-specific", "self-contained"), default="receipt-checklist",
                        help="Whether the selected knowledge page supplies a required step")
    args = parser.parse_args()
    if urlparse(args.endpoint).hostname not in {"127.0.0.1", "localhost", "::1"}:
        parser.error("Use a local model server on loopback.")
    with local_site(args.local_model, args.endpoint) as site:
        receipt = compare(site, args.timeout, args.procedure)
    print(json.dumps(receipt, indent=2, ensure_ascii=False))
    raise SystemExit(not all(receipt["checks"].values()))
