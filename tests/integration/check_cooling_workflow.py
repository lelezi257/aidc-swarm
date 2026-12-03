"""Verify configurable non-inference remediation with real WorkSwarm turns and MCP transport."""
import json
import secrets
import subprocess
import sys
import threading
from http.server import ThreadingHTTPServer
from pathlib import Path

import httpx
from check_channel_recovery import wait
from check_experience_contrast import local_site
from observability_model_fixture import Handler


class CoolingModel(Handler):
    """Return deterministic tool choices so this drill measures the application and site wiring."""
    def choose(self,body):
        names=[x["function"]["name"] for x in body.get("tools",[])]
        delegate=next((n for n in names if n.endswith("delegate_task")),None)
        read=next((n for n in names if n.endswith("read_site_evidence")),None)
        last=body["messages"][-1]
        if last["role"]!="user":
            return None
        text=str(last["content"])
        if delegate:
            if "review-cdu" in text:
                return delegate,{"worker":self.server.verifier,"question":"independent-cdu-flow"}
            if "intake-cdu" in text and "worker" in text:
                return delegate,{"worker":self.server.investigator,"question":"investigate-cdu-flow"}
        if read and ("investigate-cdu-flow" in text or "independent-cdu-flow" in text):
            return read,{"server":"plant","binding":"flow"}
        return None


def run(*, browser=False):
    with ThreadingHTTPServer(("127.0.0.1",0),CoolingModel) as model:
        thread=threading.Thread(target=model.serve_forever,daemon=True)
        thread.start()
        try:
            with local_site("wiretest",f"http://127.0.0.1:{model.server_port}/v1") as site:
                root=site.manifest.parent
                ids=root/"ids"
                records=json.loads(ids.read_text())
                records[0]["grants"]=["approve"]
                relief = secrets.token_urlsafe(32)
                if browser:
                    records.append({"tenant": "g4", "role": "edit", "id": "relief", "token": relief})
                ids.write_text(json.dumps(records))
                site.api("POST","team/chief",{})
                model.investigator=site.api("POST","team",{"name":"冷却调查员","specialty":"Investigate cooling flow"})["id"]
                model.verifier=site.api("POST","team",{"name":"独立流量复验员","specialty":"Independent post-change measurement"})["id"]
                policy=site.api("GET","site/dispatch")
                paused=site.api("PUT","site/dispatch",{"revision":policy["revision"],"paused":True,"active_limit":1})
                case=site.api("POST","cases",{"key":"cdu-test","text":"intake-cdu 冷却支路流量下降，调查并恢复"})["id"]
                target="CDU-LAB-B"
                path="cases/"+case
                fixture=root/"cooling.json"
                fixture.write_text(json.dumps({"resource":target,"flow_lpm":12,"pump":"primary"}))
                check=["content",0,"text","$json"]
                flow={"id":"flow","method":"flow_sample","scope":target,"employees":[model.investigator,model.verifier],
                      "cases":[case],"arguments":{},"scene_fields":{k:check+[field] for k,field in (("object","resource"),("site","site"),("sampled_at","sampled_at"),("signal","signal"),("value","flow_lpm"),("unit","unit"))}}
                action={"id":"spare-pump","method":"enable_spare","action_id_argument":"operation","arguments":{},
                        "scope":target,"description":"切至试验备用泵","cases":[case],
                        "decision":{"benefit":"恢复 40 L/min 以上","cost":"占用一台备用泵","risk":"支路流量瞬变",
                                    "inaction":"当前流量低于试验下限","rollback":"由值班员恢复原泵后重新采样"},
                        "acknowledgement":[{"path":check+["state"],"equals":"applied"}],
                        "verification":{"server":"plant","binding":"flow","employees":[model.verifier],
                                        "checks":[{"path":check+["flow_lpm"],"equals":42}]}}
                site.manifest.write_text(json.dumps({"g4":{"plant":{"transport":"stdio","command":sys.executable,
                    "args":[str(Path(__file__).with_name("cooling_fixture.py").resolve()),str(fixture)],
                    "reads":[flow],"actions":[action]}}}))
                site.api("PUT","site/dispatch",{"revision":paused["revision"],"paused":False,"active_limit":1})
                def history():return site.api("GET",path)
                def samples():return [e for e in history() if e["kind"]=="evidence.collected"]
                wait(lambda:len(samples())>=1)
                wait(lambda:any(a["return_outcome"]=="completed" for a in site.api("GET",path+"/assignments")))
                opts=site.api("GET",path+"/actions")
                assert len(opts)==1 and opts[0]["decision"]["risk"]
                if browser:
                    site.api("PUT", path+"/members/relief?level=edit", {})
                    drill = Path(__file__).with_name("check_shift_decisions.cjs")
                    subprocess.run(["node", str(drill)], check=True, text=True,
                                   input=json.dumps({"url":site.url.split("/api/")[0], "caseId":case,
                                                     "operator":site.token, "relief":relief}))
                    result = json.loads(next(e["payload"] for e in history() if e["kind"]=="case.closed"))
                    result["state"] = "closed"
                    proposal = result["action"]
                else:
                    proposal=site.api("POST",path+"/proposals?server=plant&binding=spare-pump",{})["id"]
                    session=secrets.token_hex(16)
                    with httpx.Client(base_url=site.url,headers={"Authorization":"Bearer "+site.token,"X-AIDC-Scene":session},trust_env=False) as client:
                        assert client.post(path+"/actions/"+proposal+"/approve").status_code==403
                        client.put(path+"/scene?enabled=true").raise_for_status()
                        response=client.post(path+"/actions/"+proposal+"/approve")
                        assert response.json()["state"]=="executed",response.status_code
                        assert client.post(path+"/verify").status_code==409
                    site.api("POST",path+"/messages",{"key":"cdu-recheck","text":"review-cdu 请独立测量支路流量"})
                    wait(lambda:len(samples())>=2)
                    result=site.api("POST",path+"/verify",{})
                assert result["state"]=="closed" and result["employee"]==model.verifier
                assert sum(e["kind"]=="action.executed" for e in history())==1
                receipts=[json.loads(e["payload"]) for e in samples()]
                values=[json.loads(r["result"]["content"][0]["text"])["flow_lpm"] for r in receipts]
                assert [r["observation"]["value"] for r in receipts]==values==[12,42]
                return {"case":case,"scope":"Local CDU simulator and controlled model; real WorkSwarm, HTTP authentication and stdio MCP.",
                        "flow_lpm":values,"action":proposal,"investigator":model.investigator,"verified_by":result["employee"],
                        "receipt_sequence":result["receipt_seq"],"state":result["state"]}
        finally:
            model.shutdown()
            thread.join()


if __name__=="__main__":
    print(json.dumps(run(browser="--browser" in sys.argv),indent=2))
