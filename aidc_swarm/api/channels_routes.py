from __future__ import annotations
from typing import Literal
from aidc_swarm.intake.native_channels import NativeChannels, endpoint
from fastapi import Depends, FastAPI, HTTPException, Request
from aidc_swarm.api.schemas import BotConfig, ChannelInput, Input, LoginProgress


def register(app, *, channels, duty, gateway_scope, im_setup, members, principal, roles):
    native = NativeChannels()

    @app.get("/api/site/native-channels")
    def native_channel_status(t=Depends(roles("admin"))):
        return {"configured":bool(endpoint(t))}

    @app.post("/api/site/native-channels/{method}")
    async def native_channel_request(method: str, body: dict, t=Depends(roles("admin"))):
        try:
            return await native.exchange(t,method,body.get("params") or {},body.get("revision"))
        except KeyError as exc:
            raise HTTPException(404,"本站的渠道网关配置不完整") from exc
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc
        except Exception as exc:
            raise HTTPException(502,"原生渠道网关调用失败："+type(exc).__name__) from exc

    @app.get("/api/site/channel-setup")
    def channel_setup_status(t=Depends(roles("admin"))):
        return {"wecom":im_setup.credential(t),"wechat":im_setup.qr(t)}

    @app.post("/api/site/channel-setup/wecom")
    def set_bot(body:BotConfig,t=Depends(roles("admin"))):
        try:
            return im_setup.configure(t,body.revision,body.bot_id,body.secret.get_secret_value())
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc

    @app.get("/api/channels/wecom/config")
    def gateway_config(t=Depends(roles("wecom"))):
        return im_setup.credential(t,private=True)

    @app.post("/api/channels/wechat/login-progress")
    def login_progress(body:LoginProgress,t=Depends(roles("wechat"))):
        im_setup.qr(t,body.model_dump())
        return {"accepted":True}

    @app.get("/api/channels")
    def channel_bindings(t=Depends(roles("admin"))):
        return channels.list(t)

    @app.put("/api/channels/{channel}/members")
    def link(channel: str,body: Input,reply_content: bool = False,t=Depends(roles("admin"))):
        if not any(m["tenant"]==t and m["id"]==body.text and m["role"] in {"admin","edit","view"} for m in members()):
            raise HTTPException(404)
        try:
            channels.bind(t,channel,body.key,body.text,reply_content)
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from exc
        return {"bound":True}

    @app.delete("/api/channels/{channel}/members")
    def unlink(channel: str,account: str,t=Depends(roles("admin"))):
        channels.bind(t,channel,account,None)
        return {"bound":False}

    @app.get("/api/channels/{channel}/choices")
    def channel_choices(channel:str, account:str, message:str, person=Depends(principal)):
        if channel not in {"wecom","wechat"} or person["role"]!=channel:
            raise HTTPException(403)
        try:
            return channels.choices(person["tenant"],channel,account,message,members())
        except PermissionError as exc:
            raise HTTPException(403,str(exc)) from exc

    @app.post("/api/channels/{channel}/inbound")
    def channel_inbound(channel: str,account: str,case_id: str,body: ChannelInput,request: Request,person=Depends(principal)):
        if channel not in {"wechat","wecom"} or person["role"]!=channel:
            raise HTTPException(403)
        try:
            route = None
            gateway = gateway_scope(request,person)
            if body.route:
                if not gateway:
                    raise HTTPException(422, "缺少回信机器人的标识")
                route = {"session":body.route.session,"channel_id":body.route.channel_id}
                if channel == "wechat":
                    if not body.route.context_token or not body.route.context_token.get_secret_value():
                        raise HTTPException(422, "微信缺少原对话的回信凭据")
                    route["context_token"] = body.route.context_token.get_secret_value()
            key=channels.deliver(person["tenant"],channel,account,body.key,case_id,body.text,members(),route,gateway)
        except PermissionError as exc:
            raise HTTPException(403,str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc
        return {"delivery":key,"state":"accepted"}

    @app.get("/api/channels/health")
    def channel_health(t=Depends(roles("admin"))):
        return channels.health(t)

    @app.post("/api/channels/{channel}/poll")
    def poll_channel(channel: str, ready: bool, request: Request, person=Depends(principal)):
        if channel not in {"wechat","wecom"} or person["role"] != channel:
            raise HTTPException(403)
        identity=gateway_scope(request,person)
        result=channels.poll(person["tenant"],channel,ready,members(),identity)
        if channel=="wecom" and ready and identity and not result.get("submit"):
            return duty.claim_wecom(person["tenant"],identity,members()) or result
        return result

    @app.post("/api/channels/wecom/duty/{notice}")
    def wecom_page(notice:str,state:Literal["submitted","unknown"],request:Request,person=Depends(principal)):
        if person["role"]!="wecom":
            raise HTTPException(403)
        try:
            return duty.wecom_result(person["tenant"],gateway_scope(request,person),notice,state)
        except KeyError as exc:
            raise HTTPException(404) from exc

    @app.post("/api/channels/{channel}/confirm")
    def confirm_channel(channel: str, account: str, case_id: str, receipt: str, request: Request, person=Depends(principal)):
        if channel not in {"wechat","wecom"} or person["role"] != channel:
            raise HTTPException(403)
        try:
            return channels.confirm(person["tenant"],channel,account,case_id,receipt,members(),gateway_scope(request,person))
        except PermissionError as exc:
            raise HTTPException(403,str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc

    @app.post("/api/channels/{channel}/{op}")
    def delivery_status(channel: str,op: str,account: str,message: str,request: Request,person=Depends(principal)):
        if channel not in {"wechat","wecom"} or op not in {"claim","submitted","unknown"} or person["role"]!=channel:
            raise HTTPException(403)
        try:
            return channels.outbound(person["tenant"],channel,account,message,members(),op,gateway_scope(request,person))
        except PermissionError as exc:
            raise HTTPException(403,str(exc)) from exc
