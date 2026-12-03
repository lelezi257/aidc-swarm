"""Exercise the real Prometheus -> Alertmanager -> AIDC wire path in a disposable Docker project."""

import argparse
import json
import os
from pathlib import Path
import secrets
import subprocess
import tempfile
import time
from uuid import uuid4


def verify(console_image, prometheus_image, alertmanager_image, observability=False, evidence_dir=None, protected_log=False):
    project = "aidc-alert-test-" + uuid4().hex[:12]
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        # Docker bind mounts are private to these three containers.
        ids = [
            {
                "id": role,
                "tenant": "wiretest",
                "role": role,
                "token": secrets.token_urlsafe(32),
            }
            for role in ("admin", "alert")
        ]
        if protected_log:
            ids[0]["grants"] = ["source:raw-loki"]
        (root / "auth.json").write_text(json.dumps(ids))
        (root / "credential").write_text(ids[1]["token"])
        # Volume files readable by non-root image UIDs. Parent directory stays mode 0700.
        for name in ("auth.json", "credential"):
            (root / name).chmod(0o444)
        (root / "alert.yml").write_text("""route:
  receiver: site
  group_wait: 1s
  group_interval: 1s
  repeat_interval: 1m
receivers:
- name: site
  webhook_configs:
  - url: http://console:8080/api/alerts/alertmanager
    send_resolved: true
    http_config:
      authorization:
        credentials_file: /tmp/credential
""")
        (root / "prom.yml").write_text("""global:
  evaluation_interval: 1s
alerting:
  alertmanagers:
    - static_configs:
        - targets: ['alertmanager:9093']
rule_files: [/tmp/rules.yml]
""")

        def condition(firing):
            (root / "rules.yml").write_text(
                "groups:\n- name: smoke\n  rules:\n  - alert: AIDCWireTest\n"
                f"    expr: vector({int(firing)}) > 0\n    labels:\n      site: east-wing\n      resource: vol-a\n"
            )

        condition(not observability)
        services = {
            "console": {
                "image": console_image,
                "volumes": ["state:/data", "./auth.json:/tmp/auth.json:ro"],
                "environment": {
                    "AIDC_IDENTITIES_FILE": "/tmp/auth.json",
                    "AIDC_MODEL": "transport-test",
                    "AIDC_MODEL_URL": "http://127.0.0.1:1/v1",
                    "AIDC_MODEL_KEY": "fixture",
                },
            },
            "prometheus": {
                "image": prometheus_image,
                "volumes": [
                    "./rules.yml:/tmp/rules.yml:ro",
                    "./prom.yml:/tmp/prom.yml:ro",
                ],
                "command": [
                    "--config.file=/tmp/prom.yml",
                    "--storage.tsdb.path=/prometheus",
                ],
            },
            "alertmanager": {
                "image": alertmanager_image,
                "volumes": [
                    "./alert.yml:/tmp/alert.yml:ro",
                    "./credential:/tmp/credential:ro",
                ],
                "command": [
                    "--config.file=/tmp/alert.yml",
                    "--cluster.listen-address=",
                ],
            },
        }
        if observability:
            import observability_stack
            observability_stack.configure(root,services)
        (root / "compose.json").write_text(
            json.dumps({"services": services, "volumes": {"state": {}}})
        )

        def compose(*args, **kwargs):
            return subprocess.run(
                ["docker", "compose", "-p", project, "-f", "compose.json", *args],
                cwd=root,
                check=True,
                stdout=subprocess.PIPE,
                **kwargs,
            ).stdout

        def site(method, path, body=None, *, raw=False, status=False):
            script = """import sys, json, urllib.request
credentials=json.load(open('/tmp/auth.json'))[0]['token']
request=urllib.request.Request('http://127.0.0.1:8080/api/'+sys.argv[2], method=sys.argv[1], data=sys.argv[3].encode() if sys.argv[3] else None, headers={'Authorization':'Bearer '+credentials,'Content-Type':'application/json'})
if sys.argv[4]=="status":
 try:
  with urllib.request.urlopen(request,timeout=4) as response: print(response.status)
 except urllib.error.HTTPError as error: print(error.code)
else: print(urllib.request.urlopen(request,timeout=4).read().decode())
"""
            output = compose(
                    "exec",
                    "-T",
                    "console",
                    "python",
                    "-c",
                    script,
                    method,
                    path,
                    json.dumps(body) if body is not None else "",
                    "status" if status else "body",
                    stderr=subprocess.DEVNULL,
                )
            return output.decode() if raw else json.loads(output)

        def until(action):
            for _ in range(90):
                try:
                    value = action()
                    if value:
                        return value
                except subprocess.CalledProcessError:
                    pass
                time.sleep(1)
            raise TimeoutError("No expected webhook evidence within 90 seconds")

        try:
            compose("up", "-d", "console")
            until(lambda: site("POST", "team/chief"))
            if observability:
                marker = observability_stack.prepare(root,compose,site,until,protected_log)
            compose("up", "-d", "alertmanager", "prometheus")
            if observability:
                condition(True)
                compose("kill", "-s", "HUP", "prometheus")
            rows = until(lambda: site("GET", "cases"))
            assert len(rows) == 1 and "AIDCWireTest" in rows[0]["goal"]
            case = rows[0]["id"]
            observed = observability_stack.check(case,marker,site,until,protected_log) if observability else {}
            if protected_log:
                ids[0]["grants"] = []
                (root/"auth.json").chmod(0o600)
                (root/"auth.json").write_text(json.dumps(ids))
                (root/"auth.json").chmod(0o444)
                assert site("GET",observed["original_route"],status=True)==403
                report=site("GET","cases/"+case+"/report",raw=True)
                assert marker not in report and observed["public_resource"] in report
                assert marker not in json.dumps(site("GET","cases/"+case+"/assignments"))
                observed["same_link_after_revocation"]=403
            condition(False)
            compose("kill", "-s", "HUP", "prometheus")

            def resolved():
                return any(
                    "已停止报告" in json.loads(row["payload"]).get("text", "")
                    for row in site("GET", "cases/" + case)
                    if row["kind"] == "followup.queued"
                )

            until(resolved)
            assert len(site("GET", "cases")) == 1
            proof = {"case":case, "alert":"AIDCWireTest", "firing":"received", "resolved":"received in same case",
                     "model_execution":"scripted tool selections" if observability else "outside transport test", **observed}
            if evidence_dir is not None:
                output = Path(evidence_dir) / case
                output.mkdir(mode=0o700, parents=True, exist_ok=False)
                (output/"report.md").write_text(site("GET","cases/"+case+"/report",raw=True))
                (output/"executions.json").write_text(json.dumps(site("GET","cases/"+case+"/executions"),indent=2))
                (output/"receipt.json").write_text(json.dumps(proof,ensure_ascii=False,indent=2))
            print(json.dumps(proof))

        finally:
            compose("down", "--volumes", "--timeout", "3")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--console-image", default="aidc-swarm-console:latest")
    parser.add_argument(
        "--prometheus-image", default="mirror.gcr.io/prom/prometheus:v3.4.1"
    )
    parser.add_argument(
        "--alertmanager-image", default="mirror.gcr.io/prom/alertmanager:v0.28.1"
    )
    parser.add_argument("--observability", action="store_true")
    parser.add_argument("--protected-log",action="store_true",help="Keep the raw Loki line under a separate grant, then revoke it.")
    parser.add_argument("--evidence-dir",type=Path,help="Save the authenticated case report and native trace under a new case directory.")
    options = parser.parse_args()
    verify(options.console_image, options.prometheus_image, options.alertmanager_image, options.observability or options.protected_log, options.evidence_dir, options.protected_log)
