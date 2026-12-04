"""Generate a candidate site configuration without assigning any AIDC employee IDs."""
import argparse
import json
from pathlib import Path
import sys

parser = argparse.ArgumentParser()
parser.add_argument("--tenant", required=True)
parser.add_argument("--alert-source", default="alert")
parser.add_argument("--namespace", default="aidc-inference")
parser.add_argument("--service", default="inference")
parser.add_argument("--connector", default="customer-inference")
parser.add_argument("--station", action="store_true", help="Use the generic station roles and live projections")
args = parser.parse_args()

server = args.connector
namespace = args.namespace
scope = f"{namespace}/{args.service}"
investigator = "investigator" if args.station else "现场调查和处置提案"
verifier = "verifier" if args.station else "独立业务复验"
selector = {"source": args.alert_source,
            "labels": {"alertname": "InferenceRequestFailed", "namespace": namespace, "service": args.service}}
value_path = ["content", 0, "text", "$json"]


def read(name, method, slot, **options):
    return {"id": name, "method": method, "scope": scope, "alert_match": selector,
            "employee_slots": [slot], **options}


config = {
    "transport": "stdio",
    "command": sys.executable,
    "args": [str(Path(__file__).with_name("mcp_server.py").resolve())],
    "env_refs": ["AIDC_CUSTOMER_NAMESPACE", "AIDC_CUSTOMER_KUBECONFIG", "AIDC_CUSTOMER_DEPLOYMENT",
                 "AIDC_CUSTOMER_PROBE", "AIDC_CUSTOMER_PROMETHEUS", "NO_PROXY"],
    "reads": [
        read("workload", "workload_status", investigator),
        read("request-metrics", "request_metrics", investigator),
        read("probe-logs", "probe_logs", investigator),
        {"id":"restore-status", "scope":scope, "method":"restore_status", "alert_match":selector, "employees":[]},
        read("live-completion", "verify_completion", verifier, after_action={"server": server, "binding": "restore"}),
    ],
    "actions": [{
        "id": "restore", "scope": scope, "method": "restore_replica", "alert_match": selector,
        "employee_slots": [investigator], "agent_proposable": True, "arguments": {},
        "description": "将实验推理 Deployment 从 0 副本恢复到约定的 1 副本",
        "decision": {"basis": "仅在 Kubernetes 回执表明期望副本数为 0 时申请",
                     "prerequisite": f"由值班员审核，目标是 {scope}",
                     "benefit": "使 Pod 能重新承载生成请求",
                     "risk": "本实验命名空间会新增一个 Pod",
                     "rollback": "由现场人员按实验方案停止这一副本"},
        "action_id_argument": "action_id",
        "acknowledgement": [{"path": value_path + ["state"], "equals": "executed"},
                            {"path": value_path + ["desired_replicas"], "equals": 1}],
        "reconciliation": {"read_binding":"restore-status", "id_argument":"action_id",
                           "id_path":value_path+["action_id"], "scope_path":value_path+["target"],
                           "checks":[{"path":value_path+["state"],"equals":"executed"}],
                           "not_executed_checks":[{"path":value_path+["state"],"equals":"not_executed"}]},
        "verification": {"server": server, "binding": "live-completion", "employee_slots": [verifier],
                         "request_after_execution": True,
                         "checks": [{"path": value_path + ["success"], "equals": True},
                                    {"path": value_path + ["status"], "equals": 200}]},
    }],
}
if args.station:
    config["reads"][0]["workspace"] = {
        "kind": "resource", "title": "工作负载",
        "fields": {"命名空间": value_path + ["namespace"], "名称": value_path + ["workload"],
                   "期望副本": value_path + ["desired_replicas"], "就绪副本": value_path + ["ready_replicas"]},
    }
    config["reads"][1]["workspace"] = {
        "kind": "observation", "title": "推理请求探测",
        "fields": {"请求可用": value_path + ["series", 0, "value", 1]},
    }
    config["reads"].append(read("manual-completion", "verify_completion", verifier,
        manual_checks=[{"path": value_path + ["success"], "equals": True},
                       {"path": value_path + ["status"], "equals": 200}]))
    config["actions"][0]["automatic_guard"] = {
        "read_binding": "workload", "checks": [{"path": value_path + ["desired_replicas"], "equals": 0}],
    }
print(json.dumps({args.tenant: {server: config}}, ensure_ascii=False, indent=2))
