"""Local MCP fixture with the same tools as the Kubernetes and Slurm test connector.

The test controls replies using lab-state.json and checks actual MCP calls in lab-journal.jsonl.

state = {
  "inference": {"replicas": 0, "restore": "ok|lose|hang|error", "flap_after_verify": false, "verify_calls": 0},
  "training":  {"step": 1, "restarts": 0, "resumed_from": 0, "requeue": "lose|ok", "frozen": true}
}
"""
import json
import os
from pathlib import Path
import sys
import time

from mcp.server.fastmcp import FastMCP

ROOT = Path(sys.argv[1])
STATE = ROOT / "lab-state.json"
JOURNAL = ROOT / "lab-journal.jsonl"
INFERENCE = "aidc-duty-acceptance/inference"
app = FastMCP("Review stand-in lab")


def load():
    return json.loads(STATE.read_text())


def save(state):
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state))
    tmp.replace(STATE)


def log(**entry):
    with JOURNAL.open("a", encoding="utf8") as out:
        out.write(json.dumps({**entry, "at": time.time()}, ensure_ascii=False) + "\n")
        out.flush()
        os.fsync(out.fileno())


def probe(state):
    up = state["inference"]["replicas"] > 0
    if up:
        return {"status": 200, "completion_id": "chatcmpl-" + os.urandom(6).hex(), "success": True,
                "text": " a canvas of colors,", "sampled_at": time.time()}
    return {"success": False, "detail": "<urlopen error [Errno 111] Connection refused>", "sampled_at": time.time()}


@app.tool()
def inference_observe() -> dict:
    state = load()
    log(tool="inference_observe")
    replicas = state["inference"]["replicas"]
    return {"object": INFERENCE, "replicas": replicas, "available": replicas, **probe(state)}


@app.tool()
def inference_verify() -> dict:
    state = load()
    result = {"object": INFERENCE, **probe(state)}
    state["inference"]["verify_calls"] = state["inference"].get("verify_calls", 0) + 1
    if state["inference"].get("flap_after_verify") and result["success"]:
        # The service answers once and then falls over again (crash loop after restore).
        state["inference"]["replicas"] = 0
    save(state)
    log(tool="inference_verify", success=result["success"])
    return result


@app.tool()
def inference_restore(operation: str) -> dict:
    state = load()
    mode = state["inference"].get("restore", "ok")
    log(tool="inference_restore", operation=operation, mode=mode)
    if mode == "error":
        raise RuntimeError("scale request rejected by the cluster")
    state["inference"]["replicas"] = 1
    save(state)
    receipt = {"operation": operation, "target": INFERENCE, "state": "executed"}
    (ROOT / "inference-write.json").write_text(json.dumps(receipt))
    if mode == "lose":
        os._exit(0)
    if mode == "hang":
        time.sleep(float(state["inference"].get("hang_seconds", 90)))
    return receipt


@app.tool()
def inference_lookup(operation: str) -> dict:
    log(tool="inference_lookup", operation=operation)
    journal = ROOT / "inference-write.json"
    if not (ROOT / "inference-journal-online").exists() or not journal.exists():
        return {"state": "missing"}
    receipt = json.loads(journal.read_text())
    return receipt if receipt["operation"] == operation else {"state": "missing"}


def training(job, state):
    row = state["training"]
    if not row.get("frozen"):
        row["step"] += 1
        save(state)
    return {"job": int(job), "status": "RUNNING", "restarts": row["restarts"], "step": row["step"],
            "resumed_from": row["resumed_from"], "sampled_at": time.time()}


@app.tool()
def training_observe(job: int) -> dict:
    log(tool="training_observe", job=job)
    if (ROOT / "hold-observe").exists() and not (ROOT / "release-observe").exists():
        (ROOT / "observe-started").touch()
        deadline = time.monotonic() + 28
        while time.monotonic() < deadline and not (ROOT / "release-observe").exists():
            time.sleep(0.05)
    return training(job, load())


@app.tool()
def training_verify(job: int, frozen_step: int) -> dict:
    state = load()
    value = training(job, state)
    recovered = value["restarts"] == 1 and value["resumed_from"] == frozen_step and value["step"] > frozen_step
    log(tool="training_verify", job=job, recovered=recovered)
    return {**value, "observed_recovery": recovered}


@app.tool()
def training_requeue(operation: str, job: int) -> dict:
    state = load()
    row = state["training"]
    if row.get("requeue") == "reject":
        # The scheduler refuses the request. Nothing changes on site and nothing is written to the journal.
        log(tool="training_requeue", operation=operation, mode="reject")
        raise RuntimeError("scontrol: Requested operation is presently disabled")
    before = row["step"]
    row.update(restarts=row["restarts"] + 1, resumed_from=before, frozen=False)
    save(state)
    receipt = {"operation": operation, "target": f"slurm/job/{job}", "state": "executed",
               "checkpoint": before, "method": "slurm_requeue"}
    with (ROOT / "training-writes.jsonl").open("a", encoding="utf8") as stream:
        stream.write(json.dumps(receipt) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    log(tool="training_requeue", operation=operation, mode=row.get("requeue", "lose"))
    if row.get("requeue", "lose") == "lose":
        os._exit(0)
    if row.get("requeue") == "hang":
        time.sleep(float(row.get("hang_seconds", 90)))
    return receipt


@app.tool()
def training_lookup(operation: str) -> dict:
    log(tool="training_lookup", operation=operation)
    with (ROOT / "training-lookups.jsonl").open("a", encoding="utf8") as stream:
        stream.write(json.dumps({"lookup": operation}) + "\n")
    journal = ROOT / "training-writes.jsonl"
    for line in journal.read_text().splitlines() if journal.exists() else ():
        receipt = json.loads(line)
        if receipt["operation"] == operation:
            if (ROOT / "hold-first-lookup").exists():
                try:
                    (ROOT / "lookup-started").touch(exist_ok=False)
                except FileExistsError:
                    pass
                else:
                    deadline = time.monotonic() + 28
                    while not (ROOT / "release-lookup").exists() and time.monotonic() < deadline:
                        time.sleep(0.05)
            return receipt
    return {"state": "missing"}


if __name__ == "__main__":
    app.run(transport="stdio")
