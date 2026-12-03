"""Disposable Grafana/Prometheus/Loki deployment and original-data checks for an alert."""
import json
from pathlib import Path
import secrets
import subprocess


def configure(root, services):
    token = secrets.token_urlsafe(32)
    for name in ("worker","bindings.json"):
        (root/name).write_text("" if name=="worker" else "{}")
    (root/"datasources.yaml").write_text("""apiVersion: 1
datasources:
  - name: Metrics
    uid: aidc-metrics
    type: prometheus
    access: proxy
    url: http://prometheus:9090
  - name: Logs
    uid: aidc-logs
    type: loki
    access: proxy
    url: http://loki:3100
""")
    services["console"]["volumes"].append("./bindings.json:/tmp/bindings.json:ro")
    services["console"]["environment"].update(AIDC_MODEL_URL="http://model:8081/v1",
        AIDC_CONNECTORS_FILE="/tmp/bindings.json", AIDC_GRAFANA_AUTH="Bearer "+token)
    # The anonymous Viewer and scripted provider are only reachable in this temporary test network.
    services.update({
        "model":{"image":services["console"]["image"],"entrypoint":["python","/tmp/provider.py"],
                 "volumes":[str(Path(__file__).with_name("observability_model_fixture.py").resolve())+
                            ":/tmp/provider.py:ro","./worker:/tmp/worker:ro"]},
        "grafana":{"image":"mirror.gcr.io/grafana/grafana:13.3.2","environment":{"GF_AUTH_ANONYMOUS_ENABLED":"true",
                   "GF_AUTH_ANONYMOUS_ORG_ROLE":"Viewer","GF_SECURITY_ADMIN_PASSWORD":secrets.token_urlsafe(32)},
                   "volumes":["./datasources.yaml:/etc/grafana/provisioning/datasources/sources.yaml:ro"]},
        "mcp":{"image":"mirror.gcr.io/grafana/mcp-grafana:2.4.0","command":["-t","streamable-http","--allowed-hosts","mcp:8000","--enabled-tools","prometheus,loki","--disable-write"],
               "environment":{"GRAFANA_URL":"http://grafana:3000","MCP_GRAFANA_SERVER_TOKEN":token,"DO_NOT_TRACK":"1"}},
        "loki":{"image":"mirror.gcr.io/grafana/loki:3.5.1"}
    })


def prepare(root, compose, site, until, protected_log=False):
    compose("up","-d","model","grafana","mcp","loki","prometheus")
    # The caller starts Prometheus with the alert initially clear.
    worker=site("POST","team",{"name":"观测工程师","specialty":"读取告警指标和同一对象的日志。"})["id"]
    (root/"worker").write_text(worker)
    common={"scope":"east-wing/vol-a","employees":[worker],"alert_match":{
            "source":"alert","labels":{"alertname":"AIDCWireTest","site":"east-wing","resource":"vol-a"}}}
    entries=[{**common,"id":"metric","method":"query_prometheus","arguments":{"datasourceUid":"aidc-metrics",
                "expr":'ALERTS{alertname="AIDCWireTest",alertstate="firing",site="east-wing",resource="vol-a"}',
                "queryType":"instant","endTime":"now"}},
             {**common,"id":"log","method":"query_loki_logs","arguments":{"datasourceUid":"aidc-logs",
                "logql":'{site="east-wing",resource="vol-a"}',"limit":10,"startRfc3339":"now-10m"}}]
    if protected_log:
        entries[1].update(original_grant="source:raw-loki",summary_fields={
            "resource":["content",0,"text","$json","data",0,"labels","resource"]})
    (root/"bindings.json").write_text(json.dumps({"wiretest":{"grafana":{"transport":"streamable-http",
        "url":"http://mcp:8000/mcp","header_env":{"Authorization":"AIDC_GRAFANA_AUTH"},"reads":entries}}}))
    until(lambda: all(m in site("POST","connectors/grafana/discover") for m in ("query_prometheus","query_loki_logs")))
    marker = "AIDC-SLOW-READ-"+secrets.token_hex(6)
    script = """import json,sys,time,urllib.request as u
for url in ('http://grafana:3000/api/health','http://loki:3100/ready'):
 assert u.urlopen(url,timeout=3).status==200
data={'streams':[{'stream':{'site':'east-wing','resource':'vol-a'},'values':[[str(time.time_ns()),sys.argv[1]]]},
                 {'stream':{'site':'east-wing','resource':'vol-b'},'values':[[str(time.time_ns()),'UNRELATED-SITE-RECORD']]}]}
req=u.Request('http://loki:3100/loki/api/v1/push',data=json.dumps(data).encode(),headers={'Content-Type':'application/json'})
assert u.urlopen(req,timeout=3).status==204
"""
    until(lambda: compose("exec","-T","console","python","-c",script,marker,stderr=subprocess.DEVNULL) is not None)
    return marker


def check(case, marker, site, until, protected_log=False):
    def receipts():
        rows=site("GET","cases/"+case)
        result={p["binding"]:p for row in rows if row["kind"]=="evidence.collected"
                for p in [json.loads(row["payload"])]}
        if any(row["kind"]=="report.queued" for row in rows) and set(result)!={"metric","log"}:
            raise AssertionError(f"Employee returned with receipts for {list(result)}")
        return result if {"metric","log"}<=result.keys() else {}
    found=until(receipts)
    metric, = json.loads(found["metric"]["result"]["content"][0]["text"])["data"]
    assert metric["metric"] == {"__name__":"ALERTS","site":"east-wing","alertname":"AIDCWireTest",
                                "alertstate":"firing","resource":"vol-a"} and metric["value"][1]=="1"
    extra = {}
    if protected_log:
        rows=site("GET","cases/"+case)
        assert marker not in json.dumps(rows)
        log_seq=next(r["seq"] for r in rows if r["kind"]=="evidence.collected" and json.loads(r["payload"])["binding"]=="log")
        route=f"cases/{case}/evidence/{log_seq}/original"
        original=site("GET",route)
        assert found["log"]["result"]=={"resource":"vol-a"} and "arguments" not in found["log"]
        import hashlib
        assert hashlib.sha256(json.dumps(original,ensure_ascii=False).encode()).hexdigest()==found["log"]["sha256"]
        extra={"original_route":route,"public_resource":"vol-a","authorized_original_digest_verified":True}
    else:
        original=found["log"]["result"]
    logs = json.loads(original["content"][0]["text"])["data"]
    assert logs and all(r["labels"]["resource"]=="vol-a" and r["line"]==marker for r in logs)
    assert all(r["scope"]=="east-wing/vol-a" for r in found.values())
    until(lambda: any(r["kind"]=="report.queued" for r in site("GET","cases/"+case)))
    trace=site("GET","cases/"+case+"/executions")
    names=[r["tool"] for r in trace if r["kind"]=="tool.completed" and r.get("status")=="succeeded"]
    assert any(n and n.endswith("delegate_task") for n in names)
    assert sum(1 for n in names if n and n.endswith("read_site_evidence"))==2
    return {"metric_sample":metric, "worker":next(r["agent"] for r in trace if (r.get("tool") or "").endswith("read_site_evidence")),
            "log_marker":marker,"receipts":[{"method":p["method"],"scope":p["scope"],"sha256":p["sha256"]}
                                           for p in found.values()],"other_resource_log_visible":False,**extra}
