"""Exercise durable first page, escalation, external delivery and cancellation."""
import asyncio
from datetime import datetime, timedelta, timezone

from aiohttp import web
import pytest

from aidc_swarm.cases.cases import CaseLedger
from aidc_swarm.intake.duty import Duty, Shift


@pytest.mark.parametrize("claimed",[False,True])
async def test_page_recover_escalate(tmp_path, claimed):
    members=[{"tenant":"lab","id":who,"role":"edit"} for who in ("day","lead")]
    ledger=CaseLedger(tmp_path/"cases.db")
    duty=Duty(ledger)
    start=datetime.now(timezone.utc)
    now=int(start.timestamp())
    shift=Shift(starts=start-timedelta(minutes=2),ends=start+timedelta(hours=1),primary="day",backup="lead",severity="P1",timeout_minutes=1)
    duty.schedule("lab",shift,members)
    with pytest.raises(ValueError):
        duty.schedule("lab",shift,members)
    def open_alert():
        return ledger.open("lab","alert","incident","high temperature","chief",{},
            on_open=lambda db,c:duty.opened(db,"lab",c,"P1",members,now))
    case=open_alert()
    assert open_alert()==case
    sent=[]
    async def receive(request):
        msg=await request.json()
        assert request.headers["Idempotency-Key"]==msg["notice"]
        sent.append(msg)
        return web.json_response({"ok":True})
    app=web.Application()
    app.router.add_post("/pages",receive)
    async with _receiver(app) as url:
        routes={"lab":{"day":url,"lead":url}}
        await duty.send_one(members,routes)
        if claimed:
            ledger.claim("lab",case,"day")
        duty=Duty(CaseLedger(ledger.path))
        duty.recover()
        duty.advance(members,now+59)
        assert duty.inbox("lab","lead")==[]
        duty.advance(members,now+61)
        duty.advance(members,now+62)
        await asyncio.gather(duty.send_one(members,routes),duty.send_one(members,routes))
    assert [msg["recipient"] for msg in sent]==(["day"] if claimed else ["day","lead"])
    assert all(msg["case"]==case for msg in sent)
    assert duty.inbox("other","day")==[]
    assert duty.inbox("lab","day")[0]["state"]=="submitted"


from contextlib import asynccontextmanager

@asynccontextmanager
async def _receiver(app):
    runner=web.AppRunner(app)
    await runner.setup()
    site=web.TCPSite(runner,"127.0.0.1",0)
    await site.start()
    try:
        yield "http://127.0.0.1:"+str(runner.addresses[0][1])+"/pages"
    finally:
        await runner.cleanup()


async def test_wecom_page_resolves_member_binding_and_pins_sending_gateway(tmp_path):
    from aidc_swarm.intake.channels import ChannelBindings
    ledger=CaseLedger(tmp_path/"cases")
    duty=Duty(ledger)
    channels=ChannelBindings(ledger)
    users=[dict(tenant="lab",role="edit",id=u) for u in ("day","lead")]
    now=datetime.now(timezone.utc)
    duty.schedule("lab",Shift(starts=now-timedelta(minutes=2),ends=now+timedelta(hours=1),
                  primary="day",backup="lead",timeout_minutes=1),users)
    channels.bind("lab","wecom","account-a","day")
    case=ledger.open("lab","alert","a","inspect","chief",{},on_open=lambda db,c:duty.opened(db,"lab",c,"P1",users))
    await duty.send_one(users,{})
    assert duty.inbox("lab","day")[0]["state"]=="awaiting_wecom"
    item=duty.claim_wecom("lab","bot-a",users)
    assert (item["account"],item["case"])==("account-a",case)
    assert duty.claim_wecom("lab","bot-a",users) is None
    with pytest.raises(KeyError):
        duty.wecom_result("lab","bot-b",item["duty_notice"],"submitted")
    assert duty.wecom_result("lab","bot-a",item["duty_notice"],"submitted")["state"]=="submitted"
    assert duty.inbox("lab","day")[0]["state"]=="submitted"


async def test_wecom_gateway_sends_primary_page_to_bound_private_recipient(tmp_path,monkeypatch):
    import json
    import secrets
    from types import SimpleNamespace
    import httpx
    from aidc_swarm.api.app import create_app
    from aidc_swarm.intake.gateway import IncidentRouter
    from aidc_swarm.intake.channels import ChannelBindings
    people=[dict(tenant="review",id=name,role=role,token=secrets.token_urlsafe(32)) for name,role in
            (("bot","wecom"),("day","edit"),("backup","edit"))]
    p=tmp_path/"identity"
    p.write_text(json.dumps(people))
    monkeypatch.setenv("JIUWENSWARM_DATA_DIR",str(tmp_path))
    monkeypatch.setenv("AIDC_IDENTITIES_FILE",str(p))
    app=create_app()
    ledger=CaseLedger(tmp_path/"aidc/aidc.sqlite3")
    duty=Duty(ledger)
    ChannelBindings(ledger).bind("review","wecom","account-a","day")
    now=datetime.now(timezone.utc)
    duty.schedule("review",Shift(starts=now-timedelta(minutes=1),ends=now+timedelta(hours=1),primary="day",backup="backup",timeout_minutes=1),people)
    case=ledger.open("review","alert","p1","test","chief",{},on_open=lambda db,c:duty.opened(db,"review",c,"P1",people))
    await duty.send_one(people,{})
    sent=[]
    async def record(who,body): sent.append((who,body))
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test",headers={"Authorization":"Bearer "+people[0]["token"]}) as api:
        router=IncidentRouter("wecom",api)
        router.adapter=SimpleNamespace(config=SimpleNamespace(bot_id="site-bot"),_ws_client=SimpleNamespace(is_connected=True,send_message=record))
        assert await router.drain_one()
        assert not await router.drain_one()
    assert len(sent)==1 and sent[0][0]=="account-a" and case in sent[0][1]["markdown"]["content"]
    assert duty.inbox("review","day")[0]["state"]=="submitted"


@pytest.mark.parametrize("configured", [False, True])
async def test_unstaffed_alert_reaches_fallback_and_then_backup(tmp_path, configured):
    from aidc_swarm.intake.duty import Fallback

    ledger = CaseLedger(tmp_path / "cases.db")
    duty = Duty(ledger)
    members = [{"tenant": "lab", "id": who, "role": role}
               for who, role in [("alice", "admin"), ("bob", "admin"), ("lee", "edit")]]
    if configured:
        duty.set_fallback("lab", Fallback(primary="lee", backup="bob", timeout_minutes=1), members)
    primary = "lee" if configured else "alice"
    now = 5000
    case = ledger.open("lab", "alert", "p1", "Cooling alert", "chief", {},
                       on_open=lambda db, c: duty.opened(db, "lab", c, "P1", members, now))
    assert [n["phase"] for n in duty.inbox("lab", primary)] == ["fallback"]
    received = []

    async def receive(request):
        received.append((await request.json())["case"])
        return web.Response(status=204)

    app = web.Application()
    app.router.add_post("/pages", receive)
    async with _receiver(app) as url:
        routes = {"lab": {primary: url, "bob": url}}
        await duty.send_one(members, routes)
        recovered = Duty(ledger)
        for _ in range(2):
            recovered.advance(members, now + 600)
            await recovered.send_one(members, routes)
    assert received == [case, case]
    assert [n["phase"] for n in duty.inbox("lab", "bob")] == ["escalated"]


async def test_operator_question_keeps_inbox_when_external_delivery_fails(tmp_path):
    ledger = CaseLedger(tmp_path / "questions.db")
    duty = Duty(ledger)
    members = [{"tenant": "lab", "id": "day", "role": "edit"}]
    case = ledger.open("lab", "web", "new", "Investigate", "chief", {"worker": {}}, "day")
    ledger.accepted(ledger.outstanding()[0]["id"], "chief-turn")
    task = ledger.delegate("lab", "chief-turn", "chief", "worker", "Read the current status")
    ledger.accepted(task, "worker-turn")
    seq = ledger.ask_operator("lab", "worker-turn", "worker", "Was this stop scheduled?", None)
    deliveries = []

    async def receive(request):
        deliveries.append(await request.json())
        return web.Response(status=503)

    receiver = web.Application()
    receiver.router.add_post("/pages", receive)
    async with _receiver(receiver) as url:
        duty.queue_operator_questions(members)
        await duty.send_one(members, {"lab": {"day": url}})
        duty = Duty(CaseLedger(ledger.path))
        duty.recover()
        duty.queue_operator_questions(members)
        await duty.send_one(members, {"lab": {"day": url}})
    assert len(deliveries) == 1
    assert deliveries[0]["phase"].startswith(f"question-{seq}:")
    notice, = duty.inbox("lab", "day")
    assert notice["state"] == "failed" and notice["case_id"] == case
