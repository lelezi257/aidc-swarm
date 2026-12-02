"""Use the product HTTP routes, real MCP stdio and independently recorded external writes."""
import json
from pathlib import Path
import secrets
import sys

import pytest
from fastapi.testclient import TestClient

from jiuwenswarm.server.aidc.app import create_app
from jiuwenswarm.server.aidc.cases import CaseLedger


@pytest.mark.parametrize("lose_connection", [False, True], ids=["unknown-envelope", "lost-transport"])
def test_recover_missing_acknowledgement_by_original_command(tmp_path, monkeypatch, lose_connection):
    if lose_connection:
        (tmp_path / "lose-connection").touch()
    people = [{"tenant":"site","role":role,"id":role,"token":secrets.token_urlsafe(32),
               "grants":["approve"] if role == "admin" else []} for role in ("admin","edit")]
    (tmp_path / "ids").write_text(json.dumps(people))
    config = tmp_path / "connectors.json"
    monkeypatch.setenv("AIDC_IDENTITIES_FILE", str(tmp_path / "ids"))
    monkeypatch.setenv("JIUWENSWARM_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("AIDC_CONNECTORS_FILE", str(config))
    app = create_app()
    ledger = CaseLedger(tmp_path / "aidc" / "aidc.sqlite3")
    case = ledger.open("site","web","alert-1","Restore instance A","chief",{},"edit")
    api = TestClient(app, headers={"Authorization":"Bearer "+people[0]["token"]})
    base = "/api/cases/"+case
    check = {"path":["content",0,"text","$json","state"],"equals":"executed"}
    action = {"id":"restore","scope":"A","description":"启动 A","method":"start_instance","arguments":{"target":"A"},
              "cases":[case],"action_id_argument":"operation","acknowledgement":[check],"reconciliation":{
                  "read_binding":"journal","id_argument":"operation","id_path":["content",0,"text","$json","operation"],
                  "scope_path":["content",0,"text","$json","target"],"checks":[check]}}
    source = {"command":sys.executable,"args":[str(Path(__file__).with_name("receipt_server.py")),str(tmp_path)],
              "transport":"stdio","reads":[{"id":"journal","method":"lookup","scope":"A","cases":[case],
                                         "arguments":{},"employees":[]}],"actions":[action]}
    config.write_text(json.dumps({"site":{"test":source}}))
    assert api.put(base+"/scene?enabled=true",headers={"Authorization":"Bearer "+people[1]["token"]}).status_code==403
    session = api.put(base+"/scene?enabled=true").json()["session"]
    proposal = api.post(base+"/proposals?server=test&binding=restore").json()["id"]
    path = base + "/actions/" + proposal
    assert api.post(path+"/approve").status_code == 403
    api.headers["X-AIDC-Scene"] = session
    assert api.post(path+"/approve").json()["state"] == "unknown"
    assert api.post(path+"/approve").json()["state"] == "unknown"
    assert api.post(base+"/verify").status_code==409
    for override in ({"operation":"other"},{"target":"B"},{"state":"pending"},{}):
        (tmp_path/"override.json").write_text(json.dumps(override))
        response = api.post(path+"/reconcile")
        assert response.json()["state"] == ("unknown" if override else "executed")
    assert api.post(path+"/reconcile").json()["state"]=="executed"
    assert api.post(path+"/approve").json()["state"]=="executed"
    assert api.post(base+"/verify").status_code==409
    assert [json.loads(line) for line in (tmp_path/"writes.jsonl").read_text().splitlines()] == [
        {"operation":proposal,"target":"A"}]
    events = api.get(base).json()
    assert sum(e["kind"]=="action.checked" for e in events)==4
    assert sum(e["kind"]=="action.executed" for e in events)==1
    report = api.get(base+"/report")
    assert report.is_success
    assert "尚无按本案验收条件确认结案" in report.text and "已取得执行回执" in report.text
    for e in events:
        if e["kind"]=="action.checked":
            assert f"#event-{e['seq']}" in report.text
