import asyncio
import json
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

from jiuwenswarm.server.aidc.actions import Actions
from jiuwenswarm.server.aidc.cases import CaseLedger


def test_readonly_without_approval_and_replay_cannot_double_write(tmp_path,monkeypatch):
    ledger=CaseLedger(tmp_path/"site.db")
    case=ledger.open("west","web","id","service down","chief",{})
    cfg=tmp_path/"mcp.json"
    cfg.write_text(json.dumps({"west":{"adapter":{"actions":[{"id":"start","description":"start instance",
        "cases":[case],"scope":"this instance","method":"start","acknowledgement":[{"path":["finished"],"equals":True}],"arguments":{"instance":"1"}}]}}}))
    monkeypatch.setenv("AIDC_CONNECTORS_FILE",str(cfg))
    actions=Actions(ledger)
    proposal=actions.propose("west",case,"a","adapter","start")
    writes=[]
    async def call_tool(method,arguments):
        writes.append((method,arguments))
        return SimpleNamespace(isError=False,model_dump=lambda **kwargs:{"finished":True})
    @asynccontextmanager
    async def connected(_):
        yield SimpleNamespace(call_tool=call_tool)
    monkeypatch.setattr("jiuwenswarm.server.aidc.actions.connected",connected)
    with pytest.raises(PermissionError):
        asyncio.run(actions.execute("west",case,"a",proposal,lambda:None))
    assert not writes
    actions.edit(case,"a",True)
    async def replay():
        return await asyncio.gather(*(actions.execute("west",case,"a",proposal,lambda:None) for _ in range(2)))
    assert all(r["state"]=="executed" for r in asyncio.run(replay()))
    assert len(writes)==1
    assert actions.options("east",case)==[]


def test_recheck_after_transport_handshake_before_write(tmp_path,monkeypatch):
    ledger=CaseLedger(tmp_path/"site.db")
    case=ledger.open("west","alert","a","down","chief",{})
    actions=Actions(ledger)
    binding={"actions":[{"id":"start","description":"start","cases":[case],"scope":"vm","method":"start","arguments":{}}]}
    monkeypatch.setattr("jiuwenswarm.server.aidc.actions.configured",lambda t:{"server":binding})
    proposal=actions.propose("west",case,"alice","server","start")
    actions.edit(case,"alice",True)
    @asynccontextmanager
    async def revoked(_):
        actions.edit(case,"alice",False)
        yield object()
    monkeypatch.setattr("jiuwenswarm.server.aidc.actions.connected",revoked)
    assert asyncio.run(actions.execute("west",case,"alice",proposal,lambda:None))["state"]=="denied"


def test_interrupted_external_write_becomes_unknown_on_restart(tmp_path,monkeypatch):
    ledger=CaseLedger(tmp_path/"site.db")
    case=ledger.open("west","alert","1","goal","chief",{})
    service=Actions(ledger)
    config={"s":{"actions":[{"id":"x","scope":"target","description":"recover","cases":[case]}]}}
    monkeypatch.setattr("jiuwenswarm.server.aidc.actions.configured",lambda t:config)
    proposal=service.propose("west",case,"alice","s","x")
    service.edit(case,"alice",True)
    with ledger.transaction() as db:
        db.execute("UPDATE site_actions SET state='sending' WHERE id=?",(proposal,))
    service=Actions(CaseLedger(tmp_path/"site.db"))
    service.recover()
    assert asyncio.run(service.execute("west",case,"alice",proposal,lambda:None))["state"]=="unknown"
    assert ledger.history("west",case)[-1]["kind"]=="action.unknown"


def test_takeover_between_approval_and_dispatch_preserves_external_state(tmp_path, monkeypatch):
    ledger = CaseLedger(tmp_path / "site.db")
    case = ledger.open("west", "web", "unique", "service down", "chief", {})
    controller = Actions(ledger)
    entry = {"id":"recover","method":"fix","scope":"vm","arguments":{},"cases":[case],"description":"recover"}
    monkeypatch.setattr("jiuwenswarm.server.aidc.actions.configured",lambda tenant:{"site":{"actions":[entry]}})
    proposal = controller.propose("west",case,"operator","site","recover")
    controller.edit(case,"operator",True)
    @asynccontextmanager
    async def connected(_):
        controller.takeover(case,"oncall",True)
        yield object()
    monkeypatch.setattr("jiuwenswarm.server.aidc.actions.connected",connected)
    assert asyncio.run(controller.execute("west",case,"operator",proposal,lambda:None))["state"]=="denied"
    with pytest.raises(PermissionError):
        controller.edit(case,"operator",True)
    controller.takeover(case,"oncall",False)
    controller.edit(case,"operator",True)
    replacement = controller.propose("west",case,"operator","site","recover")
    assert replacement != proposal
    assert controller.propose("west",case,"operator","site","recover") == replacement
    assert asyncio.run(controller.execute("west",case,"operator",proposal,lambda:None))["state"]=="denied"


def test_expiry_during_connection_blocks_external_write(tmp_path, monkeypatch):
    ledger = CaseLedger(tmp_path/"site.db")
    case = ledger.open("west","web","case","restart","chief",{})
    service = Actions(ledger)
    entry = {"id":"start","scope":"node","description":"start","method":"start","arguments":{},"cases":[case]}
    monkeypatch.setattr("jiuwenswarm.server.aidc.actions.configured", lambda t: {"s":{"actions":[entry]}})
    ident = service.propose("west",case,"operator","s","start")
    service.edit(case,"operator",True,"window-one")
    @asynccontextmanager
    async def connected(_):
        with ledger.transaction() as db:
            db.execute("UPDATE edit_sessions SET expires=0")
        yield object()
    monkeypatch.setattr("jiuwenswarm.server.aidc.actions.connected",connected)
    assert asyncio.run(service.execute("west",case,"operator",ident,lambda:None,"window-one"))["state"]=="denied"
    assert all(e["kind"]!="action.dispatching" for e in ledger.history("west",case))
