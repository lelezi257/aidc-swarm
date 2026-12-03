"""Tenant-scoped access to the native WorkSwarm gateway's channel settings."""
import asyncio
import hashlib
import hmac
import json
from aidc_swarm.config import deployment_path
import os
from pathlib import Path
import secrets
from urllib.parse import urlsplit
from uuid import uuid4

from websockets.asyncio.client import connect

CHANNELS = frozenset(("xiaoyi", "feishu", "dingtalk", "telegram", "discord", "slack"))
SECRET_FIELDS = frozenset(("ak", "sk", "bot_token", "app_token", "app_secret", "client_secret",
                           "encrypt_key", "verification_token"))
FIELDS = {
    "xiaoyi": "apps name is_default enabled ak sk agent_id api_id enable_streaming",
    "feishu": "apps name is_default enabled enable_streaming app_id app_secret encrypt_key verification_token chat_id allow_from group_digital_avatar my_user_id bot_name enable_memory",
    "dingtalk": "apps name is_default enabled client_id client_secret robot_code allow_from persistent_agent_id allow_from_invalid",
    "slack": "enabled bot_token app_token allow_from allowed_channel_ids default_channel_id reply_in_thread",
    "telegram": "enabled bot_token allow_from parse_mode group_chat_mode",
    "discord": "enabled bot_token application_id guild_id channel_id block_dm allow_from",
}
KEEP_SECRET = "••••••••"


def endpoint(tenant):
    source = deployment_path("channel_gateways")
    if not source:
        return None
    return json.loads(Path(source).read_text()).get(tenant)


def _public(kind, value):
    fields = FIELDS[kind].split()
    public = {}
    for key, val in value.items():
        if key not in fields:
            continue
        if key == "apps":
            public[key] = [_public(kind, app) for app in val]
        elif key in SECRET_FIELDS:
            public[key] = KEEP_SECRET if val else ""
        else:
            public[key] = val
    return public


def _restore_secret(kind, draft, saved):
    fields = FIELDS[kind].split()
    clean = {}
    for key, val in draft.items():
        if key not in fields or key in ("persistent_agent_id", "allow_from_invalid"):
            raise ValueError("渠道配置含不可编辑字段")
        if key == "apps":
            identity = {"feishu":"app_id", "dingtalk":"client_id", "xiaoyi":"agent_id"}[kind]
            prior = {str(app.get(identity)):app for app in saved.get("apps", [])}
            ids = [str(app.get(identity, "")) for app in val]
            if len(set(ids)) != len(ids):
                raise ValueError("渠道账号标识重复")
            clean[key] = [_restore_secret(kind, app, prior.get(ident, {})) for app, ident in zip(val, ids)]
        elif key in SECRET_FIELDS and val == KEEP_SECRET:
            if not saved.get(key):
                raise ValueError("变更账号后请重新输入凭据")
            clean[key] = saved[key]
        else:
            clean[key] = val
    return clean


class NativeChannels:
    def __init__(self):
        self._key = secrets.token_bytes(32)
        self._locks = {}

    def version(self, settings):
        data = json.dumps(settings, sort_keys=True, separators=(",", ":")).encode()
        return hmac.new(self._key, data, hashlib.sha256).hexdigest()

    async def invoke(self, address, method, params):
        url = address["url"]
        parsed = urlsplit(url)
        if parsed.scheme not in ("ws", "wss") or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("渠道网关地址配置无效")
        auth = address.get("token_env")
        headers = {"Authorization":"Bearer " + os.environ[auth]} if auth else None
        async with asyncio.timeout(20), connect(url, additional_headers=headers, proxy=None, max_size=2**20) as socket:
            ident = uuid4().hex
            await socket.send(json.dumps({"type":"req", "id":ident, "method":method, "params":params}))
            async for raw in socket:
                reply = json.loads(raw)
                if reply.get("id") != ident or reply.get("type") != "res":
                    continue
                if not reply.get("ok"):
                    raise RuntimeError("原生渠道网关拒绝了此配置操作")
                return reply.get("payload") or {}
        raise RuntimeError("原生渠道网关连接提前关闭")

    async def exchange(self, tenant, method, payload, version=None):
        address = endpoint(tenant)
        if not address:
            raise KeyError("本站未连接 WorkSwarm 渠道网关")
        if method == "channel.get":
            result = await self.invoke(address, method, {})
            return {"channels":[{"channel_id":r["channel_id"]} for r in result.get("channels", [])
                                if isinstance(r, dict) and r.get("channel_id") in CHANNELS]}
        parts = method.split(".")
        if len(parts)!=3 or parts[0]!="channel" or parts[1] not in CHANNELS or parts[2] not in ("get_conf","set_conf"):
            raise ValueError("不支持的渠道配置操作")
        _,kind,op = parts
        async with self._locks.setdefault((tenant,kind), asyncio.Lock()):
            get = f"channel.{kind}.get_conf"
            current = (await self.invoke(address, get, {})).get("config") or {}
            if op == "set_conf":
                if self.version(current) != version:
                    raise ValueError("渠道配置已变化，请重新打开配置页")
                draft = _restore_secret(kind, payload, current)
                await self.invoke(address, method, draft)
                current = (await self.invoke(address, get, {})).get("config") or {}
            return {"revision":self.version(current), "config":_public(kind,current)}
