from copy import deepcopy

import pytest

from aidc_swarm.intake import native_channels as channels


@pytest.mark.asyncio
async def test_native_channel_uses_gateway_state_and_keeps_secrets_out_of_web(monkeypatch):
    gateway = channels.NativeChannels()
    config = {"apps":[{"app_id":"one","app_secret":"original","name":"Ops","enabled":False}]}
    methods = []
    async def call(address, method, params):
        methods.append(method)
        if method.endswith("set_conf"):
            config.update(deepcopy(params))
        return {"config":deepcopy(config)}
    monkeypatch.setattr(channels, "endpoint", lambda tenant: {"url":"ws://unit"} if tenant=="west" else None)
    monkeypatch.setattr(gateway, "invoke", call)
    read = await gateway.exchange("west","channel.feishu.get_conf",{})
    assert "original" not in str(read)
    same = deepcopy(read["config"])
    same["apps"][0]["name"]="Night shift"
    result = await gateway.exchange("west","channel.feishu.set_conf",same,read["revision"])
    assert config["apps"][0]["app_secret"] == "original" and config["apps"][0]["name"] == "Night shift"
    assert result["revision"]!=read["revision"]
    with pytest.raises(ValueError,match="变化"):
        await gateway.exchange("west","channel.feishu.set_conf",same,read["revision"])
    same["apps"][0]["app_id"]="other"
    with pytest.raises(ValueError,match="凭据"):
        await gateway.exchange("west","channel.feishu.set_conf",same,result["revision"])
    with pytest.raises(KeyError):
        await gateway.exchange("east","channel.feishu.get_conf",{})
    with pytest.raises(ValueError):
        await gateway.exchange("west","channel.whatsapp.set_conf",{})
    assert methods.count("channel.feishu.set_conf")==1
