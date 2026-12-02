"""Start a single tenant's WorkSwarm private-message adapter with explicit operator configuration."""
from __future__ import annotations

import asyncio
import json
import os
import re
import signal
import time

import httpx
from e2a.message import EventType, Message


class IncidentRouter:
    def __init__(self,kind,api):
        self.kind=kind
        self.api=api
        self.adapter=None

    async def route_user_message(self,msg):
        meta=msg.metadata or {}
        if self.kind=="wecom" and meta.get("im_chat_type")!="direct":
            return
        account=meta.get("wechat_user_id") if self.kind=="wechat" else meta.get("wecom_user_id")
        remote_id=(meta.get("raw_message") or {}).get("message_id") if self.kind=="wechat" else meta.get("message_id")
        text=(msg.params or {}).get("content")
        if not isinstance(text,str) or not remote_id or not account:
            return
        match=re.match(r"^\s*(OPS-[a-f0-9]{32})\s+(.+)$",text,re.S)
        if not match:
            return
        case,body=match.groups()
        base="/api/channels/"+self.kind
        reply=await self.api.post(base+"/inbound",params={"case_id":case,"account":account},
                                  json={"key":str(remote_id),"text":body})
        if not reply.is_success:
            return
        params={"account":account,"message":str(remote_id)}
        for _ in range(90):
            state=await self.api.post(base+"/claim",params=params)
            if not state.is_success:
                return
            result=state.json()
            if result.get("submit"):
                break
            if result.get("status")!="waiting":
                return
            await asyncio.sleep(2)
        else:
            return
        summary=f"HyperAgent 已处理 {case} 的提问。请在站点登录后查看原案。"
        outbound=Message(id=msg.id,type="event",channel_id=msg.channel_id,session_id=msg.session_id,
                         params={"content":summary},payload={"content":summary},event_type=EventType.CHAT_FINAL,
                         timestamp=time.time(),ok=True,metadata=meta)
        await self.adapter.send(outbound)
        await self.api.post(base+"/submitted",params=params)


async def main():
    kind=os.environ["AIDC_CHANNEL"]
    cfg=json.loads(os.environ.get("AIDC_CHANNEL_OPTIONS","{}"))
    base=os.environ["AIDC_SITE_URL"]
    async with httpx.AsyncClient(base_url=base,headers={"Authorization":"Bearer "+os.environ["AIDC_GATEWAY_TOKEN"]},
                                 timeout=20) as api:
        router=IncidentRouter(kind,api)
        if kind=="wechat":
            from agent_gateway.channel_manager.im_platforms.wechat.wechat_connect import WechatChannel,WechatConfig
            cfg["credential_file"]=os.environ["AIDC_WECHAT_CREDENTIAL_FILE"]
            channel=WechatChannel(WechatConfig(enabled=True,enable_streaming=False,**cfg),router)
        elif kind=="wecom":
            from agent_gateway.channel_manager.im_platforms.wecom.wecom_connect import WecomChannel,WecomConfig
            channel=WecomChannel(WecomConfig(enabled=True,bot_id=os.environ["AIDC_WECOM_BOT_ID"],
                                 secret=os.environ["AIDC_WECOM_SECRET"],send_thinking_message=False,**cfg),router)
        else:
            raise ValueError("Unsupported channel")
        router.adapter=channel
        stop=asyncio.Event()
        for sig in (signal.SIGINT,signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(sig,stop.set)
        task=asyncio.create_task(channel.start())
        wait=asyncio.create_task(stop.wait())
        try:
            await asyncio.wait({task,wait},return_when=asyncio.FIRST_COMPLETED)
            if task.done():
                task.result()
                await stop.wait()
        finally:
            await channel.stop()
            wait.cancel()
            task.cancel()
            await asyncio.gather(task,wait,return_exceptions=True)


if __name__=="__main__":
    asyncio.run(main())
