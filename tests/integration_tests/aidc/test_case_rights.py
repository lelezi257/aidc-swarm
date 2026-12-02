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
