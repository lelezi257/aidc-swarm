"""Start and operate a Kubernetes inference example in its own labelled namespace."""
import argparse
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
import time

import yaml

from local_forward import ensure_local_forward

ROOT = Path(__file__).parent
LABEL = "aidc-swarm-lab"


def run(args, *, stdin=None):
    return subprocess.check_output(args, input=stdin, text=True, timeout=125)


def cli():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True, help="Dedicated directory for this example")
    parser.add_argument("--kubeconfig", type=Path, required=True)
    parser.add_argument("--context", required=True)
    actions = parser.add_subparsers(dest="action", required=True)
    prepare = actions.add_parser("prepare")
    prepare.add_argument("--tenant", required=True)
    prepare.add_argument("--identities", type=Path, required=True)
    prepare.add_argument("--receiver", required=True, help="Swarm Alertmanager webhook as reachable from the cluster")
    for action in ("up", "status", "stop-replica", "break-probe", "restore-probe"):
        actions.add_parser(action)
    return parser.parse_args()


def prepare(args, base):
    args.data.mkdir(mode=0o700, parents=True, exist_ok=False)
    identities = json.loads(args.identities.read_text())
    alert = next(p for p in identities if p["tenant"] == args.tenant and p["role"] == "alert")
    namespace = "aidc-station-" + secrets.token_hex(5)
    candidate = "customer-inference"
    state = {"namespace": namespace, "context": args.context, "tenant": args.tenant, "candidate": candidate,
             "owner": secrets.token_hex(8)}
    (args.data / "field.json").write_text(json.dumps(state), encoding="utf-8")
    (args.data / "token").write_text(alert["token"], encoding="utf-8")
    catalog = run([sys.executable, str(ROOT / "catalog.py"), "--tenant", args.tenant, "--namespace", namespace,
                   "--connector", candidate, "--alert-source", alert["id"], "--station"])
    (args.data / "catalog.json").write_text(catalog, encoding="utf-8")
    receiver = {"route": {"receiver": "aidc", "group_by": ["alertname", "namespace", "service"],
                          "group_wait": "2s", "group_interval": "5s"},
                "receivers": [{"name": "aidc", "webhook_configs": [{"url": args.receiver, "send_resolved": True,
                   "http_config": {"authorization": {"credentials_file": "/etc/webhook/token"}}}]}]}
    (args.data / "alertmanager.yml").write_text(yaml.safe_dump(receiver), encoding="utf-8")
    print(f"准备完成：{namespace} · {candidate}。启动 Swarm 时使用 {args.data / 'catalog.json'}。")


def start(args, base, kube, state):
    namespace = state["namespace"]
    (args.data / "inference.rules.yml").write_text(
        (ROOT / "inference.rules.yml").read_text().replace("aidc-inference", namespace), encoding="utf-8")
    manifest = {"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": namespace,
                "labels": {LABEL: state["owner"]}}}
    prior = run([*base, "get", "namespace", namespace, "--ignore-not-found", "-o", "json"])
    if prior:
        check_owner(prior, state)
    else:
        run([*base, "create", "-f", "-"], stdin=json.dumps(manifest))
    for name, parts in (("inference-probe", [ROOT / "probe.py"]),
                        ("prometheus", [ROOT / "prometheus.yml", args.data / "inference.rules.yml"]),
                        ("alertmanager", [args.data / "alertmanager.yml"])):
        rendered = run([*kube, "create", "configmap", name, *[f"--from-file={p}" for p in parts],
                        "--dry-run=client", "-o", "yaml"])
        run([*kube, "apply", "-f", "-"], stdin=rendered)
    material = run([*kube, "create", "secret", "generic", "aidc-webhook", f"--from-file=token={args.data / 'token'}",
                    "--dry-run=client", "-o", "yaml"])
    run([*kube, "apply", "-f", "-"], stdin=material)
    run([*kube, "apply", "-f", str(ROOT / "site.yaml")])
    cfg = json.loads(run([*base, "config", "view", "--minify", "--raw", "--flatten", "-o", "json"]))
    token = run([*kube, "create", "token", "aidc-connector", "--duration=24h"]).strip()
    cfg["users"] = [{"name": "aidc-connector", "user": {"token": token}}]
    cfg["contexts"][0]["context"].update(user="aidc-connector", namespace=namespace)
    (args.data / "connector.json").write_text(json.dumps(cfg), encoding="utf-8")
    for name in ("inference", "inference-probe", "prometheus", "alertmanager"):
        print(run([*kube, "rollout", "status", "deployment/" + name, "--timeout=110s"]), end="")
    wait_for_inference(kube, namespace)


def wait_for_inference(kube, namespace):
    route = f"/api/v1/namespaces/{namespace}/services/inference-probe/proxy/verify"
    for _ in range(20):
        try:
            receipt = json.loads(run([*kube, "get", "--raw", route, "--request-timeout=7s"]))
            if receipt.get("success") and receipt.get("status") == 200:
                print("业务基线验证通过：" + str(receipt.get("completion_id")))
                return
        except subprocess.CalledProcessError:
            pass
        time.sleep(2)
    raise SystemExit("组件已有就绪回执，真实生成请求仍未通过，请检查推理和探针日志")


def check_owner(raw, state):
    if json.loads(raw)["metadata"].get("labels", {}).get(LABEL) != state["owner"]:
        raise SystemExit("命名空间归属核对失败")


def main():
    args = cli()
    args.data = args.data.resolve()
    os.umask(0o077)
    base = ["kubectl", "--kubeconfig", str(args.kubeconfig), "--context", args.context]
    if args.action == "prepare":
        prepare(args, base)
        return
    state = json.loads((args.data / "field.json").read_text())
    namespace = state["namespace"]
    if state["context"] != args.context or not re.fullmatch(r"aidc-station-[0-9a-f]{10}", namespace):
        raise SystemExit("上下文或命名空间与专用实验记录不符")
    api_server = state.get("api_server")
    if api_server:
        if not re.fullmatch(r"https://127\.0\.0\.1:[1-9][0-9]{0,4}", api_server):
            raise SystemExit("实验 API 转发须使用本机 HTTPS 地址")
        base.extend(("--server", api_server))
    ensure_local_forward(args.data, state, args.kubeconfig, args.context)
    kube = [*base, "-n", namespace]
    if args.action == "up":
        start(args, base, kube, state)
        return
    check_owner(run([*base, "--request-timeout=8s", "get", "namespace", namespace, "-o", "json"]), state)
    if args.action == "status":
        read = [*kube, "--request-timeout=8s"]
        print(run([*read, "get", "deployment", "inference", "inference-probe"]), end="")
        print(run([*read, "get", "--raw", f"/api/v1/namespaces/{namespace}/services/inference-probe/proxy/verify"]))
    elif args.action == "stop-replica":
        print(run([*kube, "scale", "deployment/inference", "--current-replicas=1", "--replicas=0"]), end="")
    else:
        path = "/v1/invalid-completion" if args.action == "break-probe" else "/v1/completions"
        print(run([*kube, "set", "env", "deployment/inference-probe", "INFERENCE_URL=http://inference:8080" + path]), end="")
        print(run([*kube, "rollout", "status", "deployment/inference-probe", "--timeout=85s"]), end="")


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        raise SystemExit(f"现场命令失败（退出码 {exc.returncode}），请查看上方 Kubernetes 的错误信息。") from None
    except subprocess.TimeoutExpired:
        raise SystemExit("现场命令超时，请检查本机到实验集群的连接。") from None
    except RuntimeError as exc:
        raise SystemExit(str(exc)) from None
