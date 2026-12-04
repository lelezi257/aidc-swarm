"""Bounded test MCP connector for the disposable inference namespace and Slurm container."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

NAMESPACE = os.getenv("AIDC_E2E_NAMESPACE", "aidc-duty-acceptance")
SLURM = os.getenv("AIDC_E2E_SLURM", "aidc-duty-slurm-run")
INFERENCE = NAMESPACE + "/inference"
app = FastMCP("Duty workbench lab")


def command(*args):
    return subprocess.check_output(args, text=True, timeout=20).strip()


def kube(*args, admin=False):
    scope = () if admin else ("--as", f"system:serviceaccount:{NAMESPACE}:aidc-connector")
    return command("limactl", "shell", os.getenv("AIDC_E2E_KUBE_VM", "aidc-customer-k8s"), "--", "sudo", "k3s", "kubectl",
                   "-n", NAMESPACE, *scope, *args)


def proxy(service, endpoint):
    return json.loads(kube("get", "--raw", f"/api/v1/namespaces/{NAMESPACE}/services/{service}/proxy/{endpoint}"))


def slurm(*args):
    return command("docker", "exec", SLURM, *args)


def training(job):
    if not re.fullmatch(r"[1-9][0-9]{0,7}", str(job)):
        raise ValueError("Invalid lab job ID")
    status = slurm("scontrol", "show", "job", "-o", str(job))
    if "JobName=aidc-train" not in status:
        raise ValueError("Only the dedicated lab job is allowed")
    fields = dict(part.split("=", 1) for part in status.split() if "=" in part)
    checkpoint = json.loads(slurm("cat", "/lab/checkpoint.json"))
    resumed = json.loads(slurm("cat", "/lab/resumed.json"))
    checkpoint_mtime = int(slurm("stat", "-c", "%Y", "/lab/checkpoint.json"))
    sampled_at = time.time()
    return {"job": int(job), "status": fields["JobState"], "restarts": int(fields["Restarts"]),
            "step": checkpoint["step"], "resumed_from": resumed["resumed_from"], "sampled_at": sampled_at,
            "checkpoint_written_at": checkpoint_mtime,
            "checkpoint_age_seconds": round(max(0, sampled_at - checkpoint_mtime), 2)}


@app.tool()
def inference_observe() -> dict:
    """Read actual replica state and issue an end-user CPU completion."""
    deployment = json.loads(kube("get", "deployment", "inference", "-o", "json"))
    return {"object": INFERENCE, "replicas": deployment["spec"]["replicas"],
            "available": deployment.get("status", {}).get("availableReplicas", 0),
            **proxy("inference-probe", "verify")}


@app.tool(annotations=ToolAnnotations(readOnlyHint=True))
def workload_status() -> dict:
    """Read replica readiness for the isolated inference deployment."""
    value = json.loads(kube("get", "deployment", "inference", "-o", "json"))
    return {"namespace": NAMESPACE, "workload": "inference", "desired_replicas": value["spec"]["replicas"],
            "ready_replicas": value["status"].get("readyReplicas", 0)}


@app.tool()
def inference_verify() -> dict:
    """Issue a fresh completion against the approved inference deployment."""
    return {"object": INFERENCE, **proxy("inference-probe", "verify")}


@app.tool()
def inference_restore(operation: str) -> dict:
    """Restore one replica in the disposable namespace."""
    kube("scale", "deployment/inference", "--replicas=1")
    return {"operation": operation, "target": INFERENCE, "state": "executed"}


@app.tool()
def training_observe(job: int) -> dict:
    """Get the Slurm job and a fresh read of its persisted checkpoint."""
    return training(job)


@app.tool()
def training_verify(job: int, frozen_step: int) -> dict:
    """Verify scheduler restart and that training advances from the same checkpoint."""
    deadline = time.monotonic() + 20
    while True:
        value = training(job)
        recovered = (value["status"] == "RUNNING" and value["restarts"] == 1
                     and value["resumed_from"] == frozen_step and value["step"] > frozen_step)
        if recovered or time.monotonic() >= deadline:
            return {**value, "observed_recovery": recovered}
        time.sleep(.5)


@app.tool()
def training_requeue(operation: str, job: int) -> dict:
    """Use real Slurm requeue once. Commit the action receipt before simulating a lost connection."""
    before = training(job)
    slurm("scontrol", "requeue", str(job))
    receipt = {"operation": operation, "target": f"slurm/job/{job}", "state": "executed",
               "checkpoint": before["step"], "method": "slurm_requeue"}
    root = Path(sys.argv[1])
    with (root / "training-writes.jsonl").open("a", encoding="utf8") as stream:
        stream.write(json.dumps(receipt) + "\n")
        stream.flush()
        os.fsync(stream.fileno())
    if (root / "hold-training-receipt").is_file():
        (root / "training-write-committed").touch()
        # The controller kills this test Swarm after the durable write and before it can receive an MCP response.
        time.sleep(25)
    os._exit(0)


@app.tool()
def training_lookup(operation: str) -> dict:
    """Look up the original external action ID. This tool cannot requeue jobs."""
    root = Path(sys.argv[1])
    with (root / "training-lookups.jsonl").open("a", encoding="utf8") as stream:
        stream.write(json.dumps({"lookup": operation}) + "\n")
    journal = root / "training-writes.jsonl"
    for line in journal.read_text().splitlines() if journal.exists() else ():
        receipt = json.loads(line)
        if receipt["operation"] == operation:
            return receipt
    return {"state": "missing"}


if __name__ == "__main__":
    app.run(transport="stdio")
