"""Point the lab's Alertmanager at exactly one of the two local workspaces."""
import argparse
import json
import os
from pathlib import Path
import subprocess

parser = argparse.ArgumentParser()
parser.add_argument("site", choices=["clean", "acceptance"])
parser.add_argument("--directory", type=Path, default=Path.home() / ".local/share/aidc-swarm-customer-lab")
args = parser.parse_args()
port = {"clean": 18860, "acceptance": 18861}[args.site]
config = {
    "route": {"receiver": "swarm", "group_by": ["alertname", "namespace", "service"], "group_wait": "2s",
              "group_interval": "5s", "repeat_interval": "5m"},
    "receivers": [{"name": "swarm", "webhook_configs": [{
        "url": f"http://192.168.5.2:{port}/api/alerts/alertmanager",
        "send_resolved": True,
        "http_config": {"authorization": {"credentials_file": f"/etc/webhook/{args.site}"}},
    }]}],
}
kubeconfig = args.directory / "admin-kubeconfig.json"
environment = {**os.environ, "NO_PROXY": "127.0.0.1,localhost"}
kubectl = ["kubectl", "--kubeconfig", str(kubeconfig), "-n", "aidc-inference"]
server = subprocess.check_output([*kubectl, "config", "view", "--minify", "-o", "jsonpath={.clusters[0].cluster.server}"],
                                 text=True, env=environment)
if server != "https://127.0.0.1:16443":
    raise SystemExit("Expected the local customer lab Kubernetes endpoint")
config_map = {"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": "alertmanager"},
              "data": {"alertmanager.yml": json.dumps(config)}}
subprocess.run([*kubectl, "apply", "-f", "-"], input=json.dumps(config_map), text=True, check=True, env=environment)
subprocess.run([*kubectl, "rollout", "restart", "deployment/alertmanager"], check=True, env=environment)
subprocess.run([*kubectl, "rollout", "status", "deployment/alertmanager", "--timeout=90s"], check=True, env=environment)
