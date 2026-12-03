"""Operate a fresh site over HTTP. Kill and restart it between primary and backup pages."""
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import threading
import time

import httpx

from check_channel_recovery import wait


def drill(root, receiver, notices, *, fallback=False):
    users = [(name, role, secrets.token_urlsafe(32)) for name, role in
             (("admin","admin"),("day","edit"),("backup","edit"),("monitor","alert"),("stranger","edit"))]
    (root/"ids").write_text(json.dumps([dict(id=name, role=role, tenant="review", token=token) for name,role,token in users]))
    (root/"ids").chmod(0o600)
    (root/"routes").write_text(json.dumps({"review":{x:f"http://127.0.0.1:{receiver.server_port}/page" for x in ("day","backup")}}))
    env = {**os.environ,"HOME":str(root),"JIUWENSWARM_DATA_DIR":str(root),"AIDC_IDENTITIES_FILE":str(root/"ids"),
           "AIDC_NOTIFICATION_ROUTES_FILE":str(root/"routes"),"AIDC_MODEL":"unused","AIDC_MODEL_URL":"http://127.0.0.1:1/v1","AIDC_MODEL_KEY":"local"}
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port=sock.getsockname()[1]
    with httpx.Client(base_url=f"http://127.0.0.1:{port}/api/",trust_env=False,timeout=8) as client,(root/"server.log").open("wb") as log:
        def api(name,method,path,data=None):
            token=next(key for who,_,key in users if who==name)
            return client.request(method,path,json=data,headers={"Authorization":"Bearer "+token})
        def start():
            return subprocess.Popen([sys.executable,"-m","uvicorn","aidc_swarm.api.app:create_app","--factory",
                                     "--host","127.0.0.1","--port",str(port)],env=env,stdout=log,stderr=log)
        def ready():
            try:return api("admin","GET","me").is_success
            except httpx.TransportError:return False
        proc=start()
        try:
            wait(ready)
            api("admin","POST","team/chief",{}).raise_for_status()
            api("admin","PUT","site/dispatch",{"revision":0,"paused":True,"active_limit":0}).raise_for_status()
            now=datetime.now(timezone.utc)
            shift={"starts":(now-timedelta(minutes=1)).isoformat(),"ends":(now+timedelta(hours=1)).isoformat(),
                   "primary":"day","backup":"backup","severity":"P1","timeout_minutes":1}
            if fallback:
                policy = {k:shift[k] for k in ("primary","backup","timeout_minutes")}
                assert api("stranger","POST","duty/fallback",policy).status_code == 403
                api("admin","POST","duty/fallback",policy).raise_for_status()
                assert api("admin","GET","duty/shifts").json()["shifts"] == []
            else:
                api("admin","POST","duty/shifts",shift).raise_for_status()
            def fire(key):
                alert={"status":"firing","fingerprint":key,"startsAt":now.isoformat(),"labels":{"severity":"P1","alertname":key}}
                res=api("monitor","POST","alerts/alertmanager",{"version":"4","alerts":[alert]});res.raise_for_status()
                return res.json()["alerts"][0]["id"]
            claimed, unattended=fire("有人认领"),fire("无人认领")
            assert unattended==fire("无人认领")
            wait(lambda:len(notices)==2)
            assert all(n["phase"]==("fallback" if fallback else "paged") for n in notices)
            if fallback:
                item=next(c for c in api("day","GET","overview").json() if c["id"]==claimed)
                assert item["unstaffed"] and item["duty_recipient"]=="day"
            assert api("stranger","POST",f"cases/{claimed}/claim").status_code in (403,404)
            api("day","POST",f"cases/{claimed}/claim").raise_for_status()
            proc.kill();proc.wait(timeout=10);proc=start();wait(ready)
            wait(lambda:any(n["phase"]=="escalated" for n in notices),seconds=85)
            assert [(n["case"],n["recipient"]) for n in notices]==[(claimed,"day"),(unattended,"day"),(unattended,"backup")]
            inbox=api("backup","GET","duty/inbox").json()
            assert len(inbox)==1 and inbox[0]["case_id"]==unattended
            api("backup","POST",f"cases/{unattended}/claim").raise_for_status()
            assert len({n["notice"] for n in notices})==3
            return {"scope":"HTTP site, real clock, process kill and restart, loopback webhook","cases":[claimed,unattended],
                    "timeout_seconds":60,"received":notices,"backup_inbox":inbox[0]["phase"],"backup_claimed":True}
        finally:
            proc.terminate()
            proc.wait(timeout=20)


if __name__=="__main__":
    notices=[]
    class Receiver(BaseHTTPRequestHandler):
        def do_POST(self):
            data=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            assert self.headers["Idempotency-Key"]==data["notice"]
            notices.append(data);self.send_response(204);self.end_headers()
        def log_message(self,*args): pass
    with tempfile.TemporaryDirectory() as d, ThreadingHTTPServer(("127.0.0.1",0),Receiver) as server:
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:print(json.dumps(drill(Path(d),server,notices,fallback="--fallback" in sys.argv),ensure_ascii=False,indent=2))
        finally:server.shutdown()
