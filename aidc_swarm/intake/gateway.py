"""Start a single tenant's WorkSwarm private-message adapter with explicit operator configuration."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import signal
import sys
import time

import httpx
from e2a.message import EventType, Message


def prepare_gateway_state(kind: str, site_url: str) -> Path:
    """Initialize the native adapter's private workspace before importing any channel."""
    if kind not in {"wechat", "wecom"}:
        raise ValueError("Unsupported channel")
    root = Path(os.environ.get("AIDC_GATEWAY_STATE_DIR", Path.home() / ".local/share/aidc-swarm/gateways"))
    site = hashlib.sha256(site_url.rstrip("/").encode()).hexdigest()
    workspace = (root / site / kind).resolve()
    directory = workspace / "config"
    os.umask(0o077)  # This program runs one gateway per process.
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    target = directory / "config.yaml"
    try:
        with target.open("x", encoding="utf-8") as out:
            out.write("channels: {}\n")
    except FileExistsError:
        pass
    os.environ["JIUWENSWARM_DATA_DIR"] = str(workspace)
    from agent_gateway.common.config import CONFIG_YAML_PATH
    if Path(CONFIG_YAML_PATH).resolve() != target:
        raise RuntimeError("Native gateway initialized before private configuration was selected")
    return target


class IncidentRouter:
    def __init__(self,kind,api):
        self.kind=kind
        self.api=api
        self.adapter=None

    def bot_headers(self) -> dict:
        config = getattr(self.adapter,"config",None)
        if self.kind == "wechat":
            ident = getattr(config,"ilink_bot_id",None) or getattr(config,"bot_token",None)
        else:
            ident = getattr(config,"bot_id",None)
        if not ident:
            return {}
        return {"X-AIDC-Bot":hashlib.sha256((self.kind+"|"+ident).encode()).hexdigest()}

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
        base="/api/channels/"+self.kind
        if match:
            case,body=match.groups()
        else:
            choices=await self.api.get(base+"/choices",params={"account":account,"message":str(remote_id)},headers=self.bot_headers())
            if not choices.is_success:
                return
            cases=choices.json()
            if len(cases)!=1:
                guidance=("请在消息开头指定一张工单，再写问题。\n"+"\n".join(cases)
                          if cases else "你当前没有可办理的未结工单。")
                metadata=({"wechat_user_id":account,"wechat_context_token":meta.get("wechat_context_token") or meta.get("context_token")}
                          if self.kind=="wechat" else {"reply_scope":"dm","reply_wecom_user_id":account,"wecom_user_id":account})
                if self.kind=="wechat" and not metadata["wechat_context_token"]:
                    return
                await self.adapter.send(Message(id="select-"+str(remote_id),type="event",channel_id=msg.channel_id,
                    session_id=msg.session_id,params={"content":guidance},payload={"content":guidance},
                    event_type=EventType.CHAT_FINAL,timestamp=time.time(),ok=True,metadata=metadata))
                return
            case,body=cases[0],text
        confirmation = re.fullmatch(r"已收到\s+([a-f0-9]{64})",body.strip())
        if confirmation:
            await self.api.post(base+"/confirm",headers=self.bot_headers(),params={"case_id":case,"account":account,"receipt":confirmation[1]})
            return
        route = {"session":str(msg.session_id or account),"channel_id":str(msg.channel_id or self.kind)}
        if self.kind == "wechat":
            context = meta.get("wechat_context_token") or meta.get("context_token")
            if not context:
                return
            route["context_token"] = context
        response = await self.api.post(base+"/inbound",headers=self.bot_headers(),params={"case_id":case,"account":account},
                                       json={"key":str(remote_id),"text":body,"route":route})
        if response.is_server_error:
            response.raise_for_status()

    def ready(self) -> bool:
        # The pinned gateway's start() stays alive during login and reconnects.
        if self.kind == "wechat":
            task = getattr(self.adapter,"_poll_task",None)
            return bool(task and not task.done() and getattr(self.adapter,"_http",None))
        return bool(getattr(getattr(self.adapter,"_ws_client",None),"is_connected",False))

    async def drain_one(self) -> bool:
        base = "/api/channels/" + self.kind
        headers = self.bot_headers()
        result = await self.api.post(base+"/poll",headers=headers,params={"ready":self.ready()})
        result.raise_for_status()
        item = result.json()
        if not item.get("submit"):
            return False
        if self.kind=="wecom" and item.get("duty_notice"):
            label={"escalated":"值班升级","fallback":"无人排班 · 兜底通知"}.get(item["phase"],"当班告警")
            try:
                await self.adapter._ws_client.send_message(item["account"],{"msgtype":"markdown",
                    "markdown":{"content":label+" · "+item["case"]+"，请在本站工作台核对并认领。"}})
                state="submitted"
            except Exception:
                state="unknown"
            confirmation=await self.api.post(base+"/duty/"+item["duty_notice"],params={"state":state},headers=headers)
            confirmation.raise_for_status()
            return True
        account, case, route = item["account"], item["case"], item["route"]
        params = {"account":account,"message":item["message"]}
        if self.kind=="wechat":
            metadata = {"wechat_user_id":account,"wechat_context_token":route["context_token"]}
        else:
            metadata = {"reply_scope":"dm","reply_wecom_user_id":account,"wecom_user_id":account}
        text = item.get("text") or "总控已经处理你的提问，可以登录工作台查看原案。"
        content = f"{case}\n{text}\n\n确认收到请回复：{case} 已收到 {item['delivery']}"
        outbound = Message(id=item["delivery"],type="event",channel_id=route["channel_id"],session_id=route["session"],
                           params={"content":content},payload={"content":content},event_type=EventType.CHAT_FINAL,
                           timestamp=time.time(),ok=True,metadata=metadata)
        try:
            await self.adapter.send(outbound)
        except Exception:
            # The transport may already have accepted the request.
            await self.api.post(base+"/unknown",headers=headers,params=params)
            return True
        state = await self.api.post(base+"/submitted",headers=headers,params=params)
        state.raise_for_status()
        return True

    async def run_outbox(self):
        while True:
            try:
                if await self.drain_one():
                    continue
            except (httpx.HTTPError, ValueError) as exc:
                logging.getLogger(__name__).warning("Channel outbox poll failed (%s)", type(exc).__name__)
            await asyncio.sleep(3)


async def track_login(api):
    from agent_gateway.channel_manager.im_platforms.wechat.wechat_connect import snapshot_wechat_login_ui_state
    while True:
        state=await snapshot_wechat_login_ui_state()
        try:
            # The upstream snapshot also contains tokens. Forward only the active display challenge.
            await api.post("/api/channels/wechat/login-progress",json={"phase":state["phase"],
                           "qr":state.get("qr") if state["phase"] in {"awaiting_scan","scanned"} else None})
        except httpx.HTTPError:
            pass
        await asyncio.sleep(3)


async def changed_credential(api,revision):
    while True:
        await asyncio.sleep(5)
        try:
            r=await api.get("/api/channels/wecom/config")
            if r.is_success and r.json().get("revision")!=revision:
                return
        except httpx.HTTPError:
            pass


async def main():
    kind=os.environ["AIDC_CHANNEL"]
    cfg=json.loads(os.environ.get("AIDC_CHANNEL_OPTIONS","{}"))
    base=os.environ["AIDC_SITE_URL"]
    prepare_gateway_state(kind,base)
    async with httpx.AsyncClient(base_url=base,headers={"Authorization":"Bearer "+os.environ["AIDC_GATEWAY_TOKEN"]},
                                 timeout=20) as api:
        router=IncidentRouter(kind,api)
        managed=False
        credential={}
        if kind=="wechat":
            from agent_gateway.channel_manager.im_platforms.wechat.wechat_connect import WechatChannel,WechatConfig
            cfg["credential_file"]=os.environ["AIDC_WECHAT_CREDENTIAL_FILE"]
            channel=WechatChannel(WechatConfig(enabled=True,enable_streaming=False,**cfg),router)
        elif kind=="wecom":
            from agent_gateway.channel_manager.im_platforms.wecom.wecom_connect import WecomChannel,WecomConfig
            managed=os.environ.get("AIDC_MANAGED_CHANNEL_CONFIG")=="1"
            if managed:
                while True:
                    result=await api.get("/api/channels/wecom/config")
                    result.raise_for_status()
                    credential=result.json()
                    if credential.get("revision"):
                        break
                    await asyncio.sleep(5)
            channel=WecomChannel(WecomConfig(enabled=True,bot_id=credential.get("bot_id") or os.environ["AIDC_WECOM_BOT_ID"],
                                 secret=credential.get("secret") or os.environ["AIDC_WECOM_SECRET"],send_thinking_message=False,**cfg),router)
        else:
            raise ValueError("Unsupported channel")
        router.adapter=channel
        stop=asyncio.Event()
        for sig in (signal.SIGINT,signal.SIGTERM):
            asyncio.get_running_loop().add_signal_handler(sig,stop.set)
        task=asyncio.create_task(channel.start())
        outbox=asyncio.create_task(router.run_outbox())
        wait=asyncio.create_task(stop.wait())
        config_task=(asyncio.create_task(track_login(api)) if kind=="wechat" else
                     asyncio.create_task(changed_credential(api,credential["revision"])) if managed else None)
        tasks={task,outbox,wait}
        if config_task:
            tasks.add(config_task)
        try:
            await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
            if outbox.done():
                outbox.result()
            if task.done():
                task.result()
                if not stop.is_set():
                    raise RuntimeError("Channel adapter exited before shutdown")
        finally:
            outbox.cancel()
            await channel.stop()
            wait.cancel()
            task.cancel()
            reload=bool(managed and config_task and config_task.done() and not stop.is_set())
            if config_task:config_task.cancel()
            await asyncio.gather(*tasks,return_exceptions=True)
        return reload


if __name__=="__main__":
    if asyncio.run(main()):
        os.execv(sys.executable,[sys.executable,"-m","aidc_swarm.intake.gateway"])
