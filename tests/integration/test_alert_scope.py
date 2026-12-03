"""Accept authenticated alerts and verify the actual MCP operations available per incident."""
import asyncio
import json
from pathlib import Path
import secrets
import sys
from types import SimpleNamespace

from fastapi.testclient import TestClient
import pytest

from aidc_swarm.api.app import create_app
from aidc_swarm.cases.cases import CaseLedger
from aidc_swarm.site.connectors import collect
from aidc_swarm.site.site_scope import match_alert


def test_same_site_multiple_incidents_never_share_an_unmatched_resource(tmp_path, monkeypatch):
    people = [{"tenant":"west","role":role,"id":name,"token":secrets.token_urlsafe(32)}
              for role, name in [("admin","duty"),("alert","monitor-a"),("alert","other")]]
    (tmp_path/"ids.json").write_text(json.dumps(people))
    dest = tmp_path/"connectors.json"
    for key, value in {"JIUWENSWARM_DATA_DIR":str(tmp_path),"AIDC_IDENTITIES_FILE":str(tmp_path/"ids.json"),
                       "AIDC_CONNECTORS_FILE":str(dest),"AIDC_MODEL":"fixture","AIDC_MODEL_URL":"http://127.0.0.1:1/v1",
                       "AIDC_MODEL_KEY":"fixture"}.items():
        monkeypatch.setenv(key,value)
    api = TestClient(create_app(), headers={"Authorization":"Bearer "+people[0]["token"]})
    chief = api.post("/api/team/chief").json()["id"]
    worker = api.post("/api/team",json={"name":"现场工程师","specialty":"查看现场回执"}).json()["id"]
    entry = {"id":"journal","method":"lookup","arguments":{"operation":"lookup-a"},"scope":"A",
             "employees":[worker],"alert_match":{"source":"monitor-a","labels":{"site":"east-wing","resource":"A"}}}
    action = {**entry,"id":"restore","description":"恢复 A","method":"start_instance","arguments":{"target":"A"}}
    srv = {"transport":"stdio","command":sys.executable,"args":[str(Path(__file__).with_name("receipt_server.py")),str(tmp_path)],
           "reads":[entry],"actions":[action]}
    def publish():
        dest.write_text(json.dumps({"west":{"field":srv}}))
    publish()
    (tmp_path/"writes.jsonl").write_text('{"operation":"lookup-a","target":"A"}\n')
    (tmp_path/"override.json").write_text("{}")
    def fire(fingerprint, resource, source=1, note=""):
        body={"version":"4","alerts":[{"status":"firing","fingerprint":fingerprint,"startsAt":"2026-12-01T08:00:00Z",
              "labels":{"alertname":"ResourceFault","site":"east-wing","resource":resource},"annotations":{"note":note}}]}
        response=api.post("/api/alerts/alertmanager",json=body,headers={"Authorization":"Bearer "+people[source]["token"]})
        assert response.is_success
        return response.json()["alerts"][0]["id"]
    case=fire("a","A")
    assert case==fire("a","A")
    ledger=CaseLedger(tmp_path/"aidc"/"aidc.sqlite3")
    assert len(ledger.site_signatures("west",case))==2 and not ledger.site_signatures("other",case)
    def tools(case):
        return api.get("/api/cases/"+case+"/actions").json()
    assert [a["scope"] for a in tools(case)]==["A"]
    manual=api.post("/api/cases",json={"key":"manual","text":"monitor-a resource=A"}).json()["id"]
    for unmatched in [manual,fire("b","B",note="resource=A"),fire("other","A",source=2)]:
        assert tools(unmatched)==[] and not ledger.site_signatures("west",unmatched)
    def delivery(case):
        initial=next(d for d in ledger.outstanding() if d["id"]==ledger.key(case,"intake"))
        request=case+"-chief"
        ledger.accepted(initial["id"],request)
        child=ledger.delegate("west",request,chief,worker,"取证")
        ledger.accepted(child,case+"-read")
        return SimpleNamespace(namespace_id="west",request_id=case+"-read",agent_id=worker)
    active=delivery(case)
    receipt=asyncio.run(collect(ledger,active,"field","journal"))
    assert receipt["scope"]=="A" and receipt["arguments"]=={"operation":"lookup-a"}
    assert '"target": "A"' in receipt["result"]["content"][0]["text"]
    with pytest.raises(PermissionError):
        asyncio.run(collect(ledger,delivery(manual),"field","journal"))
    entry["arguments"]={"operation":"lookup-b"}
    publish()
    with pytest.raises(PermissionError):
        asyncio.run(collect(ledger,active,"field","journal"))
    assert case==fire("a","A")
    with pytest.raises(PermissionError):
        asyncio.run(collect(ledger,active,"field","journal"))
    history = api.get("/api/cases/" + case).json()
    assert len([e for e in history if e["kind"] == "site.matched"]) == 1
    assert not any(e["kind"] == "followup.queued" for e in history)
    original_task = next(json.loads(e["payload"]) for e in history if e["kind"] == "intake.queued")
    assert json.loads(original_task["text"])["alert_data"]["labels"]["resource"] == "A"

    endpoint="/api/site/alert-rules/field/reads/journal"
    def row(client):
        return next(e for e in client.get("/api/site/alert-rules").json()["bindings"] if e["kind"]=="reads")
    original=row(api)
    body={"revision":original["revision"],"rule":{"source":"other","labels":{"resource":"C"}}}
    assert api.put(endpoint,json=body,headers={"Authorization":"Bearer "+people[1]["token"]}).status_code==403
    assert api.put(endpoint,json={**body,"rule":{"source":"absent","labels":{"resource":"C"}}}).status_code==422
    assert api.put(endpoint,json=body).is_success
    assert api.put(endpoint,json={**body,"rule":None}).status_code==409
    reopened=TestClient(create_app(),headers=api.headers)
    assert row(reopened)["rule"]==body["rule"]
    automatic=fire("c","C",source=2)
    assert len(ledger.site_signatures("west",automatic))==1
    assert api.put(endpoint,json={"revision":row(api)["revision"],"rule":None}).is_success
    with pytest.raises(PermissionError):
        asyncio.run(collect(ledger,delivery(automatic),"field","journal"))
    assert api.put(endpoint,json={"revision":row(api)["revision"],"rule":None,"revert":True}).is_success
    assert row(api)["rule"]==original["rule"]
    assert not ledger.site_signatures("west",fire("new-c","C",source=2))


def test_empty_or_ambiguous_alert_rule_does_not_grant_access():
    rule={"source":"monitor","labels":{}}
    entry={"id":"read","scope":"A","alert_match":rule}
    assert match_alert({"m":{"reads":[entry]}},"monitor",{})==[]
    rule["labels"]={"resource":"A"}
    assert match_alert({"m":{"reads":[entry,entry]}},"monitor",rule["labels"])==[]


@pytest.mark.parametrize(("message","field"), [("endTime is required","endTime"),("provider detail private-fixture",None)])
def test_remote_error_is_a_failed_observation_with_a_bounded_reason(tmp_path,monkeypatch,message,field):
    from contextlib import asynccontextmanager
    ledger=CaseLedger(tmp_path/"ledger")
    case=ledger.open("west","web","read","query","chief",{"watch":{"version":"1"}})
    ledger.accepted(ledger.key(case,"intake"),"chief-r")
    child=ledger.delegate("west","chief-r","chief","watch","read")
    ledger.accepted(child,"worker-r")
    binding={"id":"metric","scope":"vol-a","method":"metric","cases":[case],"employees":["watch"]}
    monkeypatch.setattr("aidc_swarm.site.connectors.configured",lambda t:{"obs":{"reads":[binding]}})
    async def call(*args,**kwargs):
        return SimpleNamespace(isError=True,content=[SimpleNamespace(text=message)])
    @asynccontextmanager
    async def connection(_):
        yield SimpleNamespace(call_tool=call)
    monkeypatch.setattr("aidc_swarm.site.connectors.connected",connection)
    result=asyncio.run(collect(ledger,SimpleNamespace(namespace_id="west",agent_id="watch",request_id="worker-r"),
                               "obs","metric"))
    assert result["status"]=="failed" and result.get("field")==field
    row=ledger.history("west",case)[-1]
    assert row["kind"]=="evidence.failed" and message not in row["payload"]
