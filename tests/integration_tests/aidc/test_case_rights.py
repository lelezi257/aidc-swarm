"""Case rights belong to a site and follow the current member role after sharing changes."""
import json
import secrets

from fastapi.testclient import TestClient

from jiuwenswarm.server.aidc.app import create_app
from jiuwenswarm.server.aidc.cases import CaseLedger


def test_same_site_admin_and_case_owner_permissions(tmp_path, monkeypatch):
    accounts = [("west","admin","site-admin"), ("east","admin","east-admin"),
                ("west","edit","owner"), ("west","edit","engineer"), ("west","view","observer")]
    people = [dict(tenant=t,role=r,id=i,token=secrets.token_urlsafe(32)) for t,r,i in accounts]
    identities = tmp_path/"identities.json"
    identities.write_text(json.dumps(people))
    monkeypatch.setenv("AIDC_IDENTITIES_FILE",str(identities))
    monkeypatch.setenv("JIUWENSWARM_DATA_DIR",str(tmp_path))
    app = create_app()
    ledger = CaseLedger(tmp_path/"aidc"/"aidc.sqlite3")
    case = ledger.open("west","web","input","inspect device","chief",{},"owner")
    base = "/api/cases/"+case
    clients = {p["id"]:TestClient(app,headers={"Authorization":"Bearer "+p["token"]}) for p in people}
    admin,other,owner,engineer,observer = clients.values()
    assert admin.get(base+"/access").json()["manage"] is False
    assert other.get(base+"/access").status_code == 404
    assert other.put(base+"/takeover?enabled=true").status_code == 404
    assert other.put(base+"/scene?enabled=false").status_code == 404
    assert [e["kind"] for e in ledger.history("west",case)] == ["intake.queued"]
    assert owner.get(base+"/access").json()["manage"]
    assert owner.put(base+"/members/engineer?level=edit").is_success
    assert engineer.get(base+"/access").json()["edit"]
    assert owner.put(base+"/members/engineer?level=view").is_success
    assert not engineer.get(base+"/access").json()["edit"]
    assert engineer.post(base+"/messages",json={"key":"m","text":"test"}).status_code==403
    assert owner.put(base+"/members/observer?level=edit").is_success
    assert not observer.get(base+"/access").json()["edit"]
    assert owner.put(base+"/members/engineer?level=none").is_success
    assert engineer.get(base+"/assignments").status_code==404
    assert engineer.get(base+"/report").status_code==404

    offer = owner.post(base+"/handoff",json={"key":"engineer","text":"Verify disk latency"}).json()
    seq = offer["offer_seq"]
    assert engineer.get(base+"/access").json()["owner"] == "owner"
    assert engineer.get("/api/overview").json()[0]["handoff"]
    assert owner.post(f"{base}/handoff/{seq}?accept=true").status_code == 409
    assert other.post(f"{base}/handoff/{seq}?accept=true").status_code == 404
    assert owner.put(base+"/members/engineer?level=none").is_success
    assert engineer.post(f"{base}/handoff/{seq}?accept=true").status_code == 404
    new = owner.post(base+"/handoff",json={"key":"engineer","text":"Review fresh evidence"}).json()["offer_seq"]
    assert engineer.post(f"{base}/handoff/{seq}?accept=true").status_code == 409
    assert engineer.post(f"{base}/handoff/{new}?accept=true").json()["owner"] == "engineer"
    assert not owner.get(base+"/access").json()["manage"]
    assert engineer.get(base+"/access").json()["manage"]



def test_resource_publication_keeps_memory_and_rejects_stale_editor(tmp_path, monkeypatch):
    person=dict(id="maintainer",role="admin",tenant="west",token=secrets.token_urlsafe(32))
    identities=tmp_path/"ids"
    identities.write_text(json.dumps([person]))
    monkeypatch.setenv("AIDC_IDENTITIES_FILE",str(identities))
    monkeypatch.setenv("JIUWENSWARM_DATA_DIR",str(tmp_path))
    monkeypatch.setenv("AIDC_MODEL","fixture")
    monkeypatch.setenv("AIDC_MODEL_KEY","not-a-production-key")
    monkeypatch.setenv("AIDC_MODEL_URL","http://127.0.0.1:1/v1")
    api=TestClient(create_app(),headers={"Authorization":"Bearer "+person["token"]})
    def publish(kind, body):
        response=api.post("/api/library",json=dict(kind=kind,name="procedure",summary="when indicated",
                                                  source="test incident",body=body))
        assert response.is_success
        return response.json()["ref"]
    first=publish("skill","Check the process")
    second=publish("skill","Verify a current response")
    memory=publish("memory","The last incident was tied to instance A.")
    worker=api.post("/api/team",json=dict(name="Verifier",specialty="Read source evidence",
                                          experience=[first,memory])).json()["id"]
    path="/api/team/"+worker+"/experience"
    old=api.get(path).json()
    assert set(old["refs"])=={first,memory}
    new=api.put(path,params={"revision":old["revision"]},json=[second,memory])
    assert new.is_success, new.text
    assert set(new.json()["refs"])=={second,memory} and new.json()["version"]!=old["version"]
    assert api.put(path,params={"revision":old["revision"]},json=[first]).status_code==409
    assert api.get(path).json()==new.json()
    assert "+Verify a current response" in api.get("/api/library/"+second,params={"previous":first}).json()["changes"]
