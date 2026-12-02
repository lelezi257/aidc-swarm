"""Regression checks for the operator paths that cross security or publication boundaries."""
import json
from pathlib import Path
import secrets
import sys

from fastapi.testclient import TestClient
from jiuwenswarm.server.aidc.app import create_app
from jiuwenswarm.server.aidc.scene import observation


def test_reviewed_provider_is_pinned_and_disabled_without_affecting_other_sources(tmp_path,monkeypatch):
    token=secrets.token_urlsafe(32)
    ids=tmp_path/"ids"
    ids.write_text(json.dumps([{"tenant":"west","id":"admin","role":"admin","token":token}]))
    catalog=tmp_path/"providers"
    env={"JIUWENSWARM_DATA_DIR":tmp_path,"AIDC_IDENTITIES_FILE":ids,"AIDC_PROVIDER_CATALOG_FILE":catalog}
    for k,v in env.items():monkeypatch.setenv(k,str(v))
    cfg={"transport":"stdio","command":sys.executable,"args":[str(Path(__file__).with_name("cooling_fixture.py")),str(tmp_path/"lab")],
         "reads":[{"id":"flow","method":"flow_sample","scope":"支路 B"}]}
    catalog.write_text(json.dumps({"west":{"pump":cfg,"other":cfg}}))
    client=TestClient(create_app(),headers={"Authorization":"Bearer "+token})
    def inspect(name):
        return next(x for x in client.get("/api/site/providers").json() if x["name"]==name)
    def publish(name):
        row=inspect(name)
        return {"revision":row["revision"],"version":row["version"],"active":True}
    initial=publish("pump")
    assert client.post("/api/site/providers/pump",json=initial).is_success
    assert client.post("/api/site/providers/pump",json=initial).status_code==409
    assert client.post("/api/site/providers/other",json=publish("other")).is_success
    assert len(client.get("/api/connectors").json())==2
    catalog.write_text(json.dumps({"west":{"pump":{**cfg,"args":[*cfg["args"],"changed"]},"other":cfg}}))
    assert [x["name"] for x in client.get("/api/connectors").json()]==["other"]
    assert client.post("/api/site/providers/other",json={**publish("other"),"active":False}).is_success
    assert not client.get("/api/connectors").json()


def test_only_explicit_shared_observations_are_projected():
    fields={k:[k] for k in ("site","object","value","signal","sampled_at")}
    obj=dict(site="B",object="R1",value=0,signal="flow",sampled_at="2026-12-03T08:00:00Z")
    fact=observation("west","device",{"scene_fields":fields},obj)
    assert fact=={**obj,"tenant":"west","source":"device"}
    assert observation("west","device",{"scene_fields":fields},{"site":"B"}) is None
    assert observation("west","device",{},obj) is None


def test_unnumbered_private_message_matches_only_the_senders_cases(tmp_path):
    from jiuwenswarm.server.aidc.cases import CaseLedger
    from jiuwenswarm.server.aidc.channels import ChannelBindings
    ledger=CaseLedger(tmp_path/"cases")
    channels=ChannelBindings(ledger)
    people=[dict(tenant="west",id="day",role="edit")]
    channels.bind("west","wecom","account","day")
    first=ledger.open("west","web","one","inspect site","chief",{},"day")
    ledger.open("west","web","hidden","other assignment","chief",{},"somebody")
    ledger.open("east","web","foreign","other tenant","chief",{},"day")
    assert channels.choices("west","wecom","account","m1",people)==[first]
    channels.deliver("west","wecom","account","m1",first,"follow up",people)
    next_case=ledger.open("west","web","two","inspect new object","chief",{},"day")
    assert channels.choices("west","wecom","account","m1",people)==[first]
    assert channels.choices("west","wecom","account","m2",people)==[next_case,first]


def test_independent_employee_cannot_spend_its_verification_read_before_action(tmp_path):
    from jiuwenswarm.server.aidc.cases import CaseLedger
    from jiuwenswarm.server.aidc.actions import Actions
    from jiuwenswarm.server.aidc.connectors import available
    ledger=CaseLedger(tmp_path/"cases")
    Actions(ledger)
    case=ledger.open("west","web","one","restore flow","chief",{},"day")
    cfg={"reads":[{"id":"measure","cases":[case],"employees":["verifier"],"after_action":{"server":"other","binding":"switch"}}]}
    assert not available(ledger,"field",cfg,"verifier",case,set())
    with ledger.transaction() as db:
        db.execute("INSERT INTO site_actions(id,case_id,server,binding,digest,state,requester) VALUES('op',?,'other','switch','digest','executed','day')",(case,))
    assert "measure" in available(ledger,"field",cfg,"verifier",case,set())


def test_wrong_resource_and_stale_sample_remain_evidence_gaps():
    from jiuwenswarm.server.aidc.scene import quality
    check={"observation_check":{"site":"one","object":"R","max_age_seconds":60}}
    fact={"site":"one","object":"R","sampled_at":"1970-01-01T00:01:00Z"}
    assert quality(check,fact,100) is None
    assert quality(check,fact,150)=="wrong_time"
    assert quality(check,{**fact,"site":"two"},100)=="wrong_object"
    assert quality(check,None,100)=="missing_observation"


def test_empty_and_ignored_worker_returns_stay_distinguishable(tmp_path):
    from jiuwenswarm.server.aidc.cases import CaseLedger
    for outcome in ("completed","ignored"):
        ledger=CaseLedger(tmp_path/(outcome+".db"))
        case=ledger.open("site","web","task","inspect","chief",{"tech":{"version":"v1"}})
        parent=ledger.outstanding()[0]
        ledger.accepted(parent["id"],"chief-r1")
        child=ledger.delegate("site","chief-r1","chief","tech","what was observed?")
        ledger.accepted(child,"child-r1")
        ledger.ended(child,outcome,[])
        returned=next(d for d in ledger.outstanding() if d["kind"]=="report")
        body=json.loads(returned["text"])
        assert returned["case_id"]==case and returned["agent"]=="chief"
        assert body["outcome"]==outcome and body["missing_report"] is True


def test_channel_setup_scopes_secrets_revision_and_scan_to_the_right_identity(tmp_path,monkeypatch):
    people=[{"tenant":"west","id":role,"role":role,"token":secrets.token_urlsafe(32)} for role in ("admin","wechat","wecom","edit")]
    other={"tenant":"east","id":"gateway","role":"wecom","token":secrets.token_urlsafe(32)}
    dest=tmp_path/"ids"
    dest.write_text(json.dumps([*people,other]))
    monkeypatch.setenv("JIUWENSWARM_DATA_DIR",str(tmp_path))
    monkeypatch.setenv("AIDC_IDENTITIES_FILE",str(dest))
    api=TestClient(create_app())
    auth=lambda user:{"Authorization":"Bearer "+user["token"]}
    admin,wx,wc,editor=people
    secret=secrets.token_urlsafe()
    body={"revision":0,"bot_id":"lab-only","secret":secret}
    path="/api/site/channel-setup/wecom"
    assert api.post(path,json=body,headers=auth(admin)).json()=={"revision":1}
    assert api.post(path,json=body,headers=auth(admin)).status_code==409
    assert api.get("/api/channels/wecom/config",headers=auth(wc)).json()["secret"]==secret
    assert api.get("/api/channels/wecom/config",headers=auth(other)).json()=={"revision":0}
    assert secret.encode() not in (tmp_path/"aidc/channels.sqlite3").read_bytes()
    assert api.get("/api/channels/wecom/config",headers=auth(editor)).status_code==403
    progress={"phase":"awaiting_scan","qr":{"kind":"encode","value":"loopback-test-only"}}
    assert api.post("/api/channels/wechat/login-progress",json=progress,headers=auth(wx)).is_success
    status=api.get("/api/site/channel-setup",headers=auth(admin)).json()
    assert status["wechat"]==progress and secret not in json.dumps(status)
    assert api.get("/api/site/channel-setup",headers=auth(editor)).status_code==403


def test_archived_log_download_checks_source_even_for_case_admin(tmp_path, monkeypatch):
    import hashlib
    from jiuwenswarm.server.aidc.cases import CaseLedger

    person = {"id": "admin", "role": "admin", "tenant": "west", "token": secrets.token_urlsafe(),
              "grants": ["source:lab"]}
    identities = tmp_path / "members.json"
    identities.write_text(json.dumps([person]))
    monkeypatch.setenv("JIUWENSWARM_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AIDC_IDENTITIES_FILE", str(identities))
    client = TestClient(create_app(), headers={"Authorization": "Bearer " + person["token"]})
    ledger = CaseLedger(tmp_path / "aidc" / "aidc.sqlite3")
    case = ledger.open("west", "web", "log-test", "Verify", "chief", {})
    route = f"/api/cases/{case}/report-files"
    content = b"complete log"
    digest = hashlib.sha256(content).hexdigest()
    params = {"name": "service.log", "sha256": digest, "grant": "source:lab"}
    assert client.post(route, params=params, content=content).status_code == 409
    with ledger.transaction() as db:
        ledger.event(db, case, ledger.key(case, "intake"), "case.closed", {})
    assert client.post(route, params=params, content=b"truncated").status_code == 409
    uploaded = client.post(route, params=params, content=content)
    assert uploaded.status_code == 200
    assert client.post(route, params=params, content=content).json() == uploaded.json()
    download = route + "/" + str(uploaded.json()["seq"])
    assert client.get(download).content == content
    person["grants"].clear()
    identities.write_text(json.dumps([person]))
    assert client.get(download).status_code == 403
