"""Customers can run this scoped connector next to their Kubernetes API."""
import json
import os
from pathlib import Path
import re
import subprocess
import time
from urllib.parse import urlencode

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from local_forward import ensure_local_forward

server = FastMCP("Customer inference site")
namespace = os.environ["AIDC_CUSTOMER_NAMESPACE"]
kubeconfig = os.environ["AIDC_CUSTOMER_KUBECONFIG"]
deployment = os.environ["AIDC_CUSTOMER_DEPLOYMENT"]
probe = os.environ["AIDC_CUSTOMER_PROBE"]
prometheus = os.environ["AIDC_CUSTOMER_PROMETHEUS"]
service_api = f"/api/v1/namespaces/{namespace}/services"


def kubectl(*args: str) -> str:
    config = Path(kubeconfig)
    record = config.with_name("field.json")
    if record.is_file():
        state = json.loads(record.read_text())
        if state.get("local_forward") and state.get("namespace") == namespace:
            ensure_local_forward(record.parent, state, config)
    result = subprocess.run(
        ["kubectl", "--kubeconfig", kubeconfig, "--namespace", namespace, "--request-timeout=9s", *args],
        capture_output=True, text=True, timeout=12, check=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip()[:400])
    return result.stdout


def as_json(*args: str) -> dict:
    return json.loads(kubectl(*args))


@server.tool(annotations=ToolAnnotations(readOnlyHint=True))
def workload_status() -> dict:
    """Read desired and actual replicas from Kubernetes."""
    value = as_json("get", "deployment", deployment, "-o", "json")
    return {"namespace": namespace, "workload": deployment, "desired_replicas": value["spec"]["replicas"],
            "ready_replicas": value["status"].get("readyReplicas", 0),
            "conditions": value["status"].get("conditions", [])}


@server.tool(annotations=ToolAnnotations(readOnlyHint=True))
def request_metrics() -> dict:
    """Read the Prometheus metric that records completion availability."""
    query = urlencode({"query": "inference_request_success"})
    result = as_json("get", "--raw", f"{service_api}/{prometheus}/proxy/api/v1/query?{query}")
    return {"series": result["data"]["result"]}


@server.tool(annotations=ToolAnnotations(readOnlyHint=True))
def probe_logs() -> dict:
    """Read recent request outcomes from the Kubernetes probe workload."""
    return {"lines": kubectl("logs", f"deployment/{probe}", "--tail=12").splitlines()}


@server.tool(annotations=ToolAnnotations(readOnlyHint=True))
def verify_completion() -> dict:
    """Send a fresh completion request from the client probe and return its observed response."""
    for attempt in range(3):
        sample = as_json("get", "--raw", f"{service_api}/{probe}/proxy/verify")
        if sample["success"] or attempt == 2:
            return sample
        time.sleep(2)


@server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True))
def restore_replica(action_id: str) -> dict:
    """Restore the agreed one-replica target on this isolated customer deployment."""
    if not re.fullmatch(r"[0-9a-f]{64}", action_id):
        raise ValueError("Invalid approval identifier")
    scale = as_json("get", "--raw", f"/apis/apps/v1/namespaces/{namespace}/deployments/{deployment}/scale")
    current = scale["spec"].get("replicas", 0)
    if current == 1:
        return {"action_id": action_id, "workload": deployment, "desired_replicas": 1, "changed": False}
    if current != 0:
        raise ValueError("Replica count no longer matches the approved recovery condition")
    patch = json.dumps([
        {"op": "test", "path": "/metadata/resourceVersion", "value": scale["metadata"]["resourceVersion"]},
        {"op": "add", "path": "/spec/replicas", "value": 1},
    ])
    saved = as_json("patch", "deployment", deployment, "--subresource=scale", "--type=json", "-p", patch, "-o", "json")
    return {"action_id": action_id, "workload": deployment, "desired_replicas": saved["spec"]["replicas"], "changed": True}


if __name__ == "__main__":
    server.run()
