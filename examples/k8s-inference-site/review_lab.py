"""Operate only a separately provisioned, labelled AIDC review namespace."""
import argparse
import json
import os
import re
import subprocess
from pathlib import Path


def run(kube, *args):
    return subprocess.check_output([*kube, *args], text=True, timeout=95)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("status", "stop-replica", "break-probe", "restore-probe"))
    parser.add_argument("--state", required=True, type=Path)
    parser.add_argument("--kubeconfig", required=True, type=Path)
    args = parser.parse_args()
    os.environ["NO_PROXY"] = "127.0.0.1,localhost"
    state = json.loads(args.state.read_text())
    namespace = state.get("namespace", "")
    if state.get("tenant") != "pack-demo" or not re.fullmatch(r"aidc-onboard-demo-[0-9a-f]{6}", namespace):
        parser.error("只能操作独立的能力包演示命名空间")
    base = ["kubectl", "--kubeconfig", str(args.kubeconfig)]
    if run(base, "config", "view", "--minify", "-o", "jsonpath={.clusters[0].cluster.server}") != "https://127.0.0.1:16443":
        parser.error("Kubernetes 地址并非本机演示实例")
    if run(base, "get", "node", "lima-aidc-customer-k8s", "-o", "jsonpath={.metadata.name}") != "lima-aidc-customer-k8s":
        parser.error("Kubernetes 节点并非本机演示节点")
    kube = [*base, "-n", namespace]
    if args.action == "status":
        print(run(kube, "get", "deployment", "inference", "inference-probe"), end="")
        print(run(kube, "get", "--raw", f"/api/v1/namespaces/{namespace}/services/inference-probe/proxy/verify"))
    elif args.action == "stop-replica":
        print(run(kube, "scale", "deployment/inference", "--current-replicas=1", "--replicas=0"), end="")
    else:
        path = "/v1/invalid-completion" if args.action == "break-probe" else "/v1/completions"
        print(run(kube, "set", "env", "deployment/inference-probe", f"INFERENCE_URL=http://inference:8080{path}"), end="")
        print(run(kube, "rollout", "status", "deployment/inference-probe", "--timeout=85s"), end="")


if __name__ == "__main__":
    main()
