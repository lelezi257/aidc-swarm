"""Run a loopback private-message recovery drill through real WorkSwarm and iLink adapters."""
import argparse
import asyncio
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import aiohttp
import httpx

from check_experience_contrast import local_site
from observability_model_fixture import Handler


def wait(check, seconds=90):
    limit = time.monotonic() + seconds
    while time.monotonic() < limit:
        result = check()
        if result:
            return result
        time.sleep(.25)
    raise TimeoutError(check.__name__)


class LocalWire(Handler):
    """Script only the model selection and the remote iLink endpoint."""
    def choose(self, body):
        last = body["messages"][-1]
        if last["role"] != "user":
            return None
        names = [t["function"]["name"] for t in body.get("tools", [])]
        if "channel-check" in str(last["content"]):
            tool = next((s for s in names if s.endswith("delegate_task")), None)
            if tool:
                return tool, {"worker": self.server.worker, "question": "Read the original site observation"}
        read = next((s for s in names if s.endswith("read_case_input")), None)
        return (read, {}) if read else None

    def do_POST(self):
        if self.path != "/ilink/bot/sendmessage":
            return super().do_POST()
        packet = json.loads(self.rfile.read(int(self.headers["Content-Length"])))["msg"]
        self.server.sent.append(packet)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"ret":0}')


async def gateway(root, mode):
    from jiuwenswarm.server.aidc.gateway import IncidentRouter, prepare_gateway_state

    cfg = json.loads((root/"wire.json").read_text())
    config = prepare_gateway_state("wechat",cfg["site"])
    from agent_gateway.channel_manager.im_platforms.wechat.wechat_connect import WechatChannel, WechatConfig
    async with httpx.AsyncClient(base_url=cfg["site"], headers={"Authorization":"Bearer "+cfg["gateway"]}) as api:
        router = IncidentRouter("wechat",api)
        adapter = WechatChannel(WechatConfig(base_url=cfg["wire"],bot_token="local-wire",
                                ilink_bot_id="isolated-device",enable_streaming=False),router)
        router.adapter = adapter
        async with aiohttp.ClientSession() as http:
            adapter._http = http
            adapter._poll_task = SimpleNamespace(done=lambda:False)
            if mode == "send":
                assert await router.drain_one()
                assert not await router.drain_one()
                return
            text = cfg["case"]+" channel-check"
            if mode == "confirm":
                text = cfg["case"]+" 已收到 "+cfg["delivery"]
            raw = {"message_type":1, "message_id":mode, "from_user_id":"loopback-member",
                   "context_token":cfg["context"], "item_list":[{"type":1,"text_item":{"text":text}}]}
            await adapter._handle_wechat_message(raw)
            await adapter._handle_wechat_message(raw)
            import yaml
            local = yaml.safe_load(config.read_text())["channels"]["wechat"]
            assert config.is_relative_to((root/"gateway-state").resolve()) and config.stat().st_mode & 0o077 == 0
            assert local["last_context_token"] == cfg["context"] and local["last_user_id"] == "loopback-member"


def run():
    with ThreadingHTTPServer(("127.0.0.1",0),LocalWire) as wire:
        wire.sent = []
        thread = threading.Thread(target=wire.serve_forever,daemon=True)
        thread.start()
        try:
            base = f"http://127.0.0.1:{wire.server_port}"
            with local_site("wiretest",base+"/v1") as site:
                root = site.manifest.parent
                token = secrets.token_urlsafe(32)
                identities = root/"ids"
                members = json.loads(identities.read_text())
                members.append({"tenant":"g4","id":"gateway","role":"wechat","token":token})
                identities.write_text(json.dumps(members))
                site.api("POST","team/chief",{})
                wire.worker = site.api("POST","team",{"name":"Site reader","specialty":"check original input"})["id"]
                case = site.api("POST","cases",{"key":"wire","text":"Original operation observation"})["id"]
                path = "cases/"+case
                history = lambda: site.api("GET",path)
                wait(lambda: any(e["kind"]=="host.ended" for e in history()))
                site.api("PUT","channels/wechat/members?reply_content=true",{"key":"loopback-member","text":"operator"})
                policy = site.api("GET","site/dispatch")
                paused = site.api("PUT","site/dispatch",{"revision":policy["revision"],"paused":True,"active_limit":1})
                cfg = {"site":site.url.removesuffix("/api/"),"wire":base,"case":case,
                       "gateway":token,"context":secrets.token_urlsafe(24)}
                env = {k:v for k,v in os.environ.items() if k in {"PATH","LANG","TMPDIR"}}
                env.update(HOME=str(root),AIDC_GATEWAY_STATE_DIR=str(root/"gateway-state"),JIUWENSWARM_DATA_DIR=str(root),PYTHONPATH=str(Path.cwd()),NO_PROXY="127.0.0.1")
                def device(mode):
                    (root/"wire.json").write_text(json.dumps(cfg))
                    result = subprocess.run([sys.executable,__file__,mode,str(root)],env=env,
                                   stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=30)
                    if result.returncode:
                        detail = result.stderr.decode(errors="replace").splitlines()
                        raise RuntimeError(f"{mode} failed: " + "\n".join(detail[-5:]))
                device("receive")
                followup, = [e for e in history() if e["kind"]=="followup.queued"]
                assert not wire.sent
                site.api("PUT","site/dispatch",{"revision":paused["revision"],"paused":False,"active_limit":1})
                wait(lambda: sum(e["kind"]=="host.ended" for e in history())>=4)
                assignments = site.api("GET",path+"/assignments")
                assert len(assignments)==1 and assignments[0]["return_outcome"]=="completed"
                device("send")
                packet, = wire.sent
                assert packet["context_token"]==cfg["context"] and packet["to_user_id"]=="loopback-member"
                cfg["delivery"] = followup["delivery"]
                assert cfg["delivery"] in packet["item_list"][0]["text_item"]["text"]
                pre = [e["kind"] for e in history()]
                assert pre[-1]=="channel.submitted_unverified"
                device("confirm")
                events = history()
                counts = {k:sum(e["kind"]==k for e in events) for k in
                          ("followup.queued","delegation.queued","report.queued","channel.dispatching","channel.confirmed")}
                assert set(counts.values())=={1} and cfg["context"] not in str(events)
                calls = [e for e in site.api("GET",path+"/executions") if e["kind"]=="tool.completed"]
                assert {e["tool"] for e in calls} >= {"read_case_input","delegate_task"}
                return {"case":case,"counts":counts,"outbound_packets":len(wire.sent),
                        "worker_request":assignments[0]["request_id"],"chief_return":assignments[0]["return_request"],
                        "native_tool_events":[{"tool":e["tool"],"event":e["event"]} for e in calls],
                        "before_confirmation":pre[-1],"after_confirmation":events[-1]["kind"],
                        "scope":"Three separate gateway processes. Real WorkSwarm and WeChat adapter. "
                                "Loopback iLink endpoint, scripted model, synthetic recipient confirmation."}
        finally:
            wire.shutdown()
            thread.join()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",nargs="?",choices=["receive","send","confirm"])
    parser.add_argument("root",nargs="?",type=Path)
    args=parser.parse_args()
    if args.mode:
        asyncio.run(gateway(args.root,args.mode))
    else:
        print(json.dumps(run(),indent=2))
