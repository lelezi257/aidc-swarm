"""Carry private-message replies across a gateway restart using the pinned channel adapters."""
import asyncio
import json
import secrets
from contextlib import AsyncExitStack
from types import SimpleNamespace
from unittest.mock import AsyncMock

import aiohttp
from aiohttp import web
import httpx
import pytest

from jiuwenswarm.server.aidc.app import create_app
from jiuwenswarm.server.aidc.cases import CaseLedger
from jiuwenswarm.server.aidc.gateway import IncidentRouter


@pytest.mark.parametrize("kind", ["wechat", "wecom"])
async def test_private_reply_recovers_and_is_confirmed_by_original_member(tmp_path, monkeypatch, kind):
    actors = {role: secrets.token_urlsafe(30) for role in ("admin", "edit", "wechat", "wecom")}
    identities = tmp_path / "identities"
    identities.write_text(json.dumps([dict(tenant="west", id=k, role=k, token=v) for k,v in actors.items()]))
    monkeypatch.setenv("AIDC_IDENTITIES_FILE", str(identities))
    monkeypatch.setenv("JIUWENSWARM_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("HOME", str(tmp_path))
    ledger = CaseLedger(tmp_path / "aidc" / "aidc.sqlite3")
    case = ledger.open("west","web","incoming","test a channel","chief",{"diag":{"version":"v1"}},"edit")
    user = "test-recipient"
    context = secrets.token_urlsafe(24)
    message = SimpleNamespace(id="msg1", channel_id=kind, session_id="original-conversation",
                              params={"content":case+" Check the status"}, metadata={
                                  "wechat_user_id":user,"wechat_context_token":context,"raw_message":{"message_id":"m1"},
                                  "wecom_user_id":user,"message_id":"m1","im_chat_type":"direct"})
    route = "/api/channels/"+kind
    async with AsyncExitStack() as stack:
        def client(app, role):
            return httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url="http://test",
                                     headers={"Authorization":"Bearer "+actors[role]})
        app = create_app()
        admin = await stack.enter_async_context(client(app,"admin"))
        api = await stack.enter_async_context(client(app,kind))
        response = await admin.put(route+"/members?reply_content=true",json={"key":user,"text":"edit"})
        assert response.is_success
        first = IncidentRouter(kind,api)
        first.adapter = SimpleNamespace(config=SimpleNamespace(bot_token="local-test",bot_id="local-test"))
        await first.route_user_message(message)
        await first.route_user_message(message)
        with ledger.transaction() as db:
            row, = db.execute("SELECT * FROM im_receipts")
            encrypted, = db.execute("SELECT envelope FROM im_routes").fetchone()
            assert context.encode() not in encrypted
        pending = await api.post(route+"/poll",headers=first.bot_headers(),params={"ready":True})
        assert not pending.json()["submit"]
        delivery = row["delivery"]
        ledger.accepted(delivery,"request")
        child = ledger.delegate("west","request","chief","diag","Check disk metrics")
        ledger.ended(delivery,"completed",["I have dispatched an employee."])
        assert not (await api.post(route+"/poll",headers=first.bot_headers(),params={"ready":True})).json()["submit"]
        ledger.accepted(child,"diag-run")
        ledger.ended(child,"completed",["Current disk probe confirms recovery."])
        assert not (await api.post(route+"/poll",headers=first.bot_headers(),params={"ready":True})).json()["submit"]
        report = next(r for r in ledger.outstanding() if r["parent"] == child)
        ledger.accepted(report["id"],"chief-return")
        ledger.ended(report["id"],"completed",["Current disk probe confirms recovery."])

        # New API and gateway instances have no in-memory copy of the incoming message.
        recovered = create_app()
        api2 = await stack.enter_async_context(client(recovered,kind))
        restarted = IncidentRouter(kind,api2)
        captured = []
        if kind == "wechat":
            from agent_gateway.channel_manager.im_platforms.wechat.wechat_connect import WechatChannel, WechatConfig

            async def receive(request):
                body = (await request.json())["msg"]
                assert body["context_token"] == context
                captured.append((body["to_user_id"],body["item_list"][0]["text_item"]["text"]))
                return web.json_response({"ret":0})

            emulator = web.Application()
            emulator.router.add_post("/ilink/bot/sendmessage",receive)
            runner = web.AppRunner(emulator)
            await runner.setup()
            stack.push_async_callback(runner.cleanup)
            test_site = web.TCPSite(runner,"127.0.0.1",0)
            await test_site.start()
            base = "http://127.0.0.1:"+str(runner.addresses[0][1])
            adapter = WechatChannel(WechatConfig(enabled=True,base_url=base,bot_token="local-test",auto_login=False),
                                    restarted)
            adapter._http = await stack.enter_async_context(aiohttp.ClientSession())
            adapter._poll_task = SimpleNamespace(done=lambda:False)
        else:
            from agent_gateway.channel_manager.im_platforms.wecom.wecom_connect import WecomChannel, WecomConfig

            async def receive(user_id, body):
                captured.append((user_id,body["markdown"]["content"]))

            adapter = WecomChannel(WecomConfig(enabled=True,bot_id="local-test",secret="local-test"),restarted)
            adapter._ws_client = SimpleNamespace(is_connected=True,send_message=AsyncMock(side_effect=receive))
        isolated = await api2.post(route+"/poll",params={"ready":True},headers={"X-AIDC-Bot":"b"*64})
        assert not isolated.json()["submit"]
        restarted.adapter = adapter
        claims = await asyncio.gather(restarted.drain_one(),restarted.drain_one())
        assert sorted(claims)==[False,True]
        assert len(captured)==1 and captured[0][0]==user
        assert "Current disk probe confirms recovery." in captured[0][1] and delivery in captured[0][1]
        history = ledger.history("west",case)
        assert history[-1]["kind"]=="channel.submitted_unverified"
        assert context not in str(history)
        message.params["content"]=case+" 已收到 "+delivery
        await restarted.route_user_message(message)
        await restarted.route_user_message(message)
        events=[e["kind"] for e in ledger.history("west",case)]
        assert events.count("channel.confirmed")==events.count("followup.queued")==1
        health=await admin.get("/api/channels/health")
        assert health.json()[0]["recent"] and health.json()[0]["ready"]
