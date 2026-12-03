"""Acceptance for the isolated lab. Requires a configured disposable 18861 site."""
from pathlib import Path

import json
import os
import argparse
import subprocess
import time
import httpx

CUSTOMER_SITE = Path(__file__).resolve().parents[2] / "examples" / "k8s-inference-site"

parser = argparse.ArgumentParser()
parser.add_argument("--lab-directory", type=Path, default=Path.home() / ".local/share/aidc-swarm-customer-lab")
root = parser.parse_args().lab_directory
token=(root/'acceptance/admin-token').read_text()
scope="aidc-inference"
connector=["kubectl","--kubeconfig",str(root/"connector-kubeconfig.json"),"-n",scope]
os.environ["NO_PROXY"]="127.0.0.1,localhost"


def kube(raw, command=connector):
    result = subprocess.check_output([*command, "get", "--raw", raw], text=True, timeout=15)
    return json.loads(result)


def wait(label, get, seconds=240):
    expiry = time.monotonic() + seconds
    while time.monotonic()<expiry:
        answer = get()
        if answer:
            print(label, flush=True)
            return answer
        time.sleep(2)
    raise RuntimeError(f'Timeout: {label}')


prom=f'/api/v1/namespaces/{scope}/services/prometheus/proxy/api/v1/query?query=inference_request_success'
probe=f'/api/v1/namespaces/{scope}/services/inference-probe/proxy/verify'
application=httpx.Client(base_url='http://127.0.0.1:18861/api/',trust_env=False,timeout=70,
                         headers={'Authorization':'Bearer '+token})


def web(method, path, data=None):
    response = application.request(method, path, json=data)
    response.raise_for_status()
    return response.json()


def healthy():
    samples = kube(prom)['data']['result']
    if not samples or samples[0]['value'][1] != '1':
        return None
    result=kube(probe)
    return result if result.get('success') else None


site = web('GET','site/readiness')
assert site['model']=='tested' and site['chief'] and site['workers']==2 and site['connectors']==1
baseline=wait('Real generation before failure',healthy)
prior={case['id'] for case in web('GET','cases')}
subprocess.run(["sh", str(CUSTOMER_SITE / "lab.sh"), "fault"],
               env={**os.environ, "AIDC_CUSTOMER_LAB_DIR": str(root)}, check=True)
case=wait('Prometheus -> Alertmanager -> AIDC case',lambda:next((c for c in web('GET','cases')
                    if c['id'] not in prior and 'InferenceRequestFailed' in c['goal']),None))
case_path='cases/'+case['id']
print('Case',case['id'],flush=True)
failure=kube(probe)
assert not failure['success']


def events(kind):
    return [e for e in web('GET',case_path) if e['kind']==kind]


def proposed():
    proposals=events('action.proposed')
    if not proposals:
        return None
    return json.loads(proposals[-1]['payload'])


proposal=wait('HyperAgent delegated and investigator proposed an approved operation',proposed,300)
assert proposal['binding']=='restore' and proposal['scope']=='aidc-inference/inference'
assert not events('action.dispatching')
assert {json.loads(e['payload'])['binding'] for e in events('evidence.collected')} >= {'workload','probe-logs','request-metrics'}
def browser(**options):
    script = Path(__file__).with_name("check_case_attachment.cjs")
    subprocess.run(["node", str(script)], check=True, text=True,
                   input=json.dumps({"url": "http://127.0.0.1:18861/", "token": token, "case": case["id"],
                                     **options}))


browser(scope=proposal["scope"])
print('Approval dispatched the fixed MCP operation',flush=True)


def verification_receipt():
    for event in events('evidence.collected'):
        payload=json.loads(event['payload'])
        if payload['binding']=='live-completion':
            result=json.loads(payload['result']['content'][0]['text'])
            if result.get('status')==200 and result.get('success'):
                return result
    if events('case.closed'):
        raise RuntimeError('Closed without the expected evidence')


verified=wait('Independent employee received new generated text',verification_receipt,300)
assert verified['completion_id'] != baseline['completion_id']
assert len(events('action.dispatching'))==1
attachments=wait('Independent employee delivered verification.md',lambda:[
    json.loads(e['payload']) for e in events('report.attached')
    if json.loads(e['payload'])['name']=='verification.md'],150)
browser(close=True)
final = json.loads(events("case.closed")[0]["payload"])
assert final["employee"] != proposal["by"]
assert final['employee']==attachments[-1]['by']
report=application.get(case_path+'/report')
report.raise_for_status()
assert case["id"] in report.text
browser(sha256=attachments[-1]["sha256"])
trace=[{k:e.get(k) for k in ('agent','tool','status')} for e in web('GET',case_path+'/executions')
       if e['kind']=='tool.completed']
print(json.dumps({'baseline':baseline,'failure':failure,'verified':verified,'case':case['id'],
                  'archive':final,'attachment':attachments[-1],'trace':trace},ensure_ascii=False),flush=True)
