"""Test one signed Gitea discussion or an actual ADX command against a fresh AIDC station."""
import argparse
import asyncio
from contextlib import contextmanager
import hashlib
import hmac
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
from urllib.error import HTTPError

import httpx

from aidc_swarm.site.connectors import connected
from check_channel_recovery import wait
from check_experience_contrast import TestSite, local_site
from check_regression_station import sandbox, write_json
from observability_model_fixture import Handler


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GITEA_IMAGE = "ghcr.io/go-gitea/gitea:28.4.0-rootless"
MARKER = "Continuity assignment marker."
WEB_CLUE = "WEB-CLUE: verify the current observation."
GITEA_CLUE = "GITEA-CLUE: continue with the original assignment."


class ContinuityModel(Handler):
    """Pin model choices and check that the actual request includes original conversation history."""

    @staticmethod
    def turn(body: dict) -> tuple[str, list, dict]:
        messages = body["messages"]
        latest = max(i for i, message in enumerate(messages) if message["role"] == "user")
        calls = {call["function"]["name"] for message in messages[latest + 1:]
                 for call in message.get("tool_calls", [])}
        tools = {item["function"]["name"]: item for item in body.get("tools", []) if item["function"]["name"] not in calls}
        return str(messages[latest]["content"]), messages[:latest], tools

    def choose(self, body: dict):
        text, _, tools = self.turn(body)
        if "delegate_task" in tools and '"workers"' in text and self.server.worker:
            return "delegate_task", {"worker":self.server.worker, "question": MARKER}
        if MARKER in text and "request_sandbox_command" in tools:
            return "request_sandbox_command", {"server":"adx", "binding":"background-check"}
        if "CLUE:" in text and "read_site_evidence" in tools:
            assert "request_sandbox_command" not in tools and "request_site_action" not in tools
            return "read_site_evidence", {"server":"adx", "binding":"sandbox_info"}
        return None

    def answer(self, body: dict) -> str:
        text, past, _ = self.turn(body)
        if text.startswith(("GITEA-CLUE:", "WEB-CLUE:")):
            assert any(MARKER in str(row["content"]) for row in past), "Original worker history missing"
            return f"原会话已处理 {text}"
        if "ADX 动作" in text and "已结束" in text:
            assert any(MARKER in str(row["content"]) for row in past), "ADX returned to the wrong conversation"
            return "原会话收到 ADX 结束回执。"
        return "本轮回报已入案。"


@contextmanager
def model():
    with ThreadingHTTPServer(("127.0.0.1",0), ContinuityModel) as server:
        server.worker = None
        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join()


def member(site: TestSite, member_id: str, role: str, grants: tuple[str, ...] = ()) -> TestSite:
    file = site.manifest.parent / "ids"
    people = json.loads(file.read_text())
    identity = next((person for person in people if person["id"] == member_id), None)
    if identity is None:
        identity = {"tenant":"g4", "id":member_id, "token":secrets.token_urlsafe(32)}
        people.append(identity)
    identity.update(role=role, grants=list(grants))
    tmp = file.with_suffix(".new")
    with tmp.open("w") as out:
        json.dump(people,out)
    tmp.replace(file)
    return TestSite(site.url,identity["token"],site.manifest)


def setup(site: TestSite, provider) -> str:
    site.api("POST","team/chief",{})
    provider.worker = site.api("POST","team",{
        "name":"Continuity Specialist", "specialty":"Gather approved evidence and reply in the original conversation.",
    })["id"]
    return provider.worker


def web(site: TestSite, case: str, output: Path, mode: str, **extra) -> dict:
    result = subprocess.run(["node", str(HERE / "check_task_continuity.cjs")], check=True, text=True,
                            stdout=subprocess.PIPE, timeout=60, input=json.dumps({
        "url":site.url.removesuffix("/api/"),"token":site.token,"id":case,"output":str(output),
        "mode":mode,"screenshot":extra.pop("screenshot",mode),**extra,
    }))
    return json.loads(result.stdout.strip()) if result.stdout.strip() else {}


def events(site: TestSite, case: str) -> list[dict]:
    return [{**row,"payload":json.loads(row["payload"])} for row in site.api("GET",f"cases/{case}")]


def turns(site: TestSite, case: str) -> dict:
    rows = events(site,case)
    with sqlite3.connect(f"file:{site.manifest.parent / 'aidc' / 'aidc.sqlite3'}?mode=ro", uri=True) as db:
        worker_turns = list(db.execute("SELECT id,agent,conversation,request_id,parent,kind,terminal FROM deliveries "
                                       "WHERE case_id=? AND kind IN ('delegation','assignment_followup','command_result') "
                                       "ORDER BY rowid",(case,)))
    return {"events":rows,"worker_turns":[dict(zip(("delivery","employee","conversation","host_request","parent",
                                                   "kind","outcome"), row)) for row in worker_turns]}


def check_turn(site: TestSite, case: str, assignment: str, clue: str) -> dict | None:
    rows = events(site,case)
    clue_event = next((row for row in rows if row["kind"]=="assignment_followup.queued"
                       and row["payload"]["text"]==clue),None)
    if clue_event is None:
        return None
    delivery = clue_event["delivery"]
    reply = next((row for row in rows if row["kind"]=="host.ended" and row["delivery"]==delivery),None)
    if reply is None:
        return None
    accepted = next(row for row in rows if row["kind"]=="host.accepted" and row["delivery"]==delivery)
    assert clue_event["payload"]["assignment"]==assignment
    assert reply["payload"]["outcome"]=="completed" and f"原会话已处理 {clue}" in str(reply["payload"]["replies"])
    related = {row["delivery"]:row for row in turns(site,case)["worker_turns"]}
    original,target = related[assignment],related[delivery]
    assert target["parent"]==assignment and target["employee"]==original["employee"]
    assert target["conversation"]==original["conversation"] and target["host_request"]!=original["host_request"]
    return {**target,"received":clue_event["seq"],"accepted":accepted["seq"],"processed":reply["seq"],
            "source":clue_event["payload"]["source_event"]}


def status_error(expected: int, method: str, site: TestSite, path: str, body: dict) -> None:
    try:
        site.api(method,path,body)
    except HTTPError as exc:
        assert exc.code==expected,str(exc)
    else:
        raise AssertionError(f"Expected status {expected} on {path}")


async def adx_read(connector: dict, method: str, arguments: dict) -> dict:
    async with connected(connector) as client:
        result = await client.call_tool(method,arguments=arguments)
        assert not result.isError,result.content
        return result.structuredContent or json.loads(result.content[0].text)


def adx_case(profile: dict, output: Path) -> dict:
    with sandbox(profile,output) as (connector,scope),model() as provider:
        endpoint = f"http://127.0.0.1:{provider.server_port}/v1"
        with local_site("wiretest",endpoint,checkout=ROOT) as site:
            try:
                member(site,"operator","admin",("approve",))
                viewer = member(site,"observer","view")
                worker = setup(site,provider)
                pause = site.api("GET","site/dispatch")
                pause = site.api("PUT","site/dispatch",{"revision":pause["revision"],"paused":True,"active_limit":0})
                case = site.api("POST","cases",{"key":"adx-live","text":"Check a bounded diagnostic in the laboratory."})["id"]
                connector["reads"][0].update(cases=[case],employees=[worker])
                connector["actions"] = [{"id":"background-check","scope":scope,"method":"command_run",
                    "description":"在 ADX 沙箱中执行受控 75 秒诊断", "action_id_argument":"command_id",
                    "arguments":{"environment_id":scope,"background_receipt":True,"timeout_seconds":120,
                                 "command":"printf 'started\\n' >> /tmp/aidc-background-starts; sleep 75; printf 'ADX-DIAGNOSTIC-DONE\\n'"},
                    "cases":[case],"employees":[worker]}]
                write_json(site.manifest,{"g4":{"adx":connector}})
                site.api("PUT","site/dispatch",{"revision":pause["revision"],"paused":False,"active_limit":0})
                props = wait(lambda: [e for e in events(site,case) if e["kind"]=="action.proposed"])
                action = props[0]["payload"]["id"]
                assignment, = site.api("GET",f"cases/{case}/assignments")
                site.api("PUT",f"cases/{case}/members/observer?level=view")
                status_error(403,"POST",viewer,f"cases/{case}/assignments/{assignment['id']}/messages",
                             {"key":"not-authorized","text":"unapproved"})
                web(site,case,output,"approve",action=action)
                before = asyncio.run(adx_read(connector,"command_status",{"environment_id":scope,"command_id":action}))
                assert before["status"]=="RUNNING"
                pid = site.restart(crash=True)
                started = next(e for e in events(site,case) if e["kind"]=="action.background_started")
                assert started["payload"]["assignment"]==assignment["id"]
                sent = web(site,case,output,"clue",assignment=assignment["id"],clue=WEB_CLUE,
                           screenshot="clue-sent-after-restart")
                follow = wait(lambda:check_turn(site,case,assignment["id"],WEB_CLUE),seconds=40)
                assert follow["delivery"]==sent["id"]
                while_running = asyncio.run(adx_read(connector,"command_status",{"environment_id":scope,"command_id":action}))
                assert while_running["status"]=="RUNNING"
                start_marker = asyncio.run(adx_read(connector,"read_sandbox_text",{"environment_id":scope,
                                            "path":"/tmp/aidc-background-starts"}))
                assert start_marker["text"].splitlines()==["started"]
                web(site,case,output,"view",event="action.background_started",label=action,
                    trace="原会话已处理",request=follow["host_request"],screenshot="worker-answered-before-adx-exit")
                ended = wait(lambda:next((e for e in events(site,case) if e["kind"]=="action.executed"),None),seconds=115)
                assert ended["payload"]["command_result"]["stdout"].strip()=="ADX-DIAGNOSTIC-DONE"
                assert started["seq"]<follow["received"]<follow["accepted"]<follow["processed"]<ended["seq"]
                result = wait(lambda:next((e for e in events(site,case) if e["kind"]=="host.ended" and
                                           "原会话收到 ADX 结束回执" in str(e["payload"]["replies"])),None))
                recorded = turns(site,case)
                assert sum(e["kind"]=="action.dispatching" for e in recorded["events"])==1
                result_turn = next(row for row in recorded["worker_turns"] if row["delivery"]==result["delivery"])
                assert result_turn["conversation"]==follow["conversation"] and result_turn["parent"]==assignment["id"]
                count = asyncio.run(adx_read(connector,"read_sandbox_text",{"environment_id":scope,
                                                                         "path":"/tmp/aidc-background-starts"}))
                assert count["text"].splitlines()==["started"]
                write_json(output/"case-timeline.json",recorded)
                return {"case":case,"assignment":assignment["id"],"command":action,"sandbox":scope,
                        "startup_seq":started["seq"],"followup":follow,"exit_seq":ended["seq"],
                        "terminal_reply":result_turn,"restarted_pid":pid,"before":before["status"],
                        "after_worker_reply":while_running["status"],
                        "started_marker_after_worker_reply":start_marker["text"].strip(),
                        "sandbox_launch_count":len(count["text"].splitlines()),
                        "viewer_http_status":403}
            finally:
                (output/"site.log").write_bytes((site.manifest.parent/"site.log").read_bytes())


@contextmanager
def gitea():
    name = "aidc-continuity-gitea-" + secrets.token_hex(5)
    subprocess.run(["docker","run","--rm","-d","--name",name,"-p","127.0.0.1::3000",
                    "-e","GITEA__security__INSTALL_LOCK=true",
                    "-e","GITEA__database__DB_TYPE=sqlite3",
                    "-e","GITEA__webhook__ALLOWED_HOST_LIST=host.docker.internal,private,loopback",GITEA_IMAGE],
                   check=True,stdout=subprocess.DEVNULL)
    try:
        port = subprocess.check_output(["docker","port",name,"3000/tcp"],text=True).strip().rsplit(":",1)[1]
        url = f"http://127.0.0.1:{port}"
        with httpx.Client(base_url=url,trust_env=False,timeout=10) as client:
            def ready():
                try:
                    return client.get("/api/v1/version").status_code==200
                except httpx.TransportError:
                    return False
            wait(ready,seconds=55)
            password = secrets.token_urlsafe(24)
            for user in ("operator","guest"):
                subprocess.run(["docker","exec",name,"gitea","admin","user","create","--username",user,
                                "--password",password,"--email",user+"@example.test","--must-change-password=false",
                                *(["--admin"] if user=="operator" else [])],check=True,stdout=subprocess.DEVNULL)
            yield url,password
    finally:
        subprocess.run(["docker","rm","-f","-v",name],stdout=subprocess.DEVNULL,check=True)


@contextmanager
def bridge(env: dict, output: Path):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1",0))
        port = sock.getsockname()[1]
    with (output/"bridge.log").open("wb") as log:
        process = subprocess.Popen([sys.executable,"-m","uvicorn","bridge:app","--host","127.0.0.1","--port",str(port),
                                    "--no-access-log"],cwd=ROOT/"examples/gitea-ticket-bridge",
                                   env={**os.environ,**env},stdout=log,stderr=log)
        try:
            def ready():
                try:
                    return httpx.get(f"http://127.0.0.1:{port}/openapi.json",trust_env=False,timeout=2).status_code==200
                except httpx.TransportError:
                    return False
            wait(ready,seconds=25)
            yield port
        finally:
            process.terminate()
            process.wait(timeout=15)


def gitea_case(output: Path) -> dict:
    with tempfile.TemporaryDirectory(prefix="aidc-ticket-config-") as directory,model() as provider,gitea() as (url,pwd):
        route = Path(directory)/"routes.json"
        write_json(route,{})
        status_secret = secrets.token_urlsafe(32)
        webhook_secret = secrets.token_urlsafe(32)
        env = {"AIDC_TICKET_ROUTES_FILE":str(route),"TICKET_TEST_STATUS":status_secret}
        with local_site("wiretest",f"http://127.0.0.1:{provider.server_port}/v1",checkout=ROOT,environment=env) as site:
            try:
                setup(site,provider)
                relay = member(site,"gitea","alert")
                member(site,"gitea-reviewer","edit")
                with httpx.Client(base_url=url,auth=("operator",pwd),timeout=12,trust_env=False) as api:
                    token = api.post("/api/v1/users/operator/tokens",json={
                        "name":"status-test","scopes":["write:issue","write:repository"]})
                    token.raise_for_status()
                    actor = api.get("/api/v1/user").json()["id"]
                    repo = "operator/continuity-test"
                    path = "/api/v1/repos/"+repo
                    api.post("/api/v1/user/repos",json={"name":"continuity-test", "auto_init":True}).raise_for_status()
                    with bridge({"GITEA_URL":url,"GITEA_REPOSITORY":repo,"GITEA_API_TOKEN":token.json()["sha1"],
                                 "GITEA_WEBHOOK_SECRET":webhook_secret,"AIDC_TICKET_TOKEN":relay.token,
                                 "AIDC_STATUS_TOKEN":status_secret,"AIDC_SITE_URL":site.url.removesuffix("/api/")},output) as port:
                        write_json(route,{"g4":{"gitea":{"url":f"http://127.0.0.1:{port}/status",
                                                        "credential_env":"TICKET_TEST_STATUS",
                                                        "actors":{str(actor):"gitea-reviewer"}}}})
                        hook = api.post(path+"/hooks",json={"type":"gitea","active":True,"events":["issues","issue_comment"],
                            "config":{"url":f"http://host.docker.internal:{port}/gitea","secret":webhook_secret,
                                      "content_type":"json"}})
                        hook.raise_for_status()
                        issue = api.post(path+"/issues",json={"title":"Check the main laboratory observation"}).raise_for_status().json()
                        case = wait(lambda:next((row["id"] for row in site.api("GET","overview")),None),seconds=45)
                        site.api("POST",f"cases/{case}/claim",{})
                        site.api("PUT",f"cases/{case}/members/gitea-reviewer?level=edit")
                        assignment = wait(lambda:next((row for row in site.api("GET",f"cases/{case}/assignments")
                                                       if row["outcome"]=="completed"),None))
                        web(site,case,output,"bind",issue=str(issue["number"]),assignment=assignment["id"])
                        web(site,case,output,"clue",clue=WEB_CLUE,assignment=assignment["id"],screenshot="web-followup")
                        web_turn = wait(lambda:check_turn(site,case,assignment["id"],WEB_CLUE))
                        pid = site.restart(crash=True)
                        comments = path + f"/issues/{issue['number']}/comments"
                        comment = api.post(comments,json={"body":GITEA_CLUE}).raise_for_status().json()
                        external = wait(lambda:check_turn(site,case,assignment["id"],GITEA_CLUE))
                        assert web_turn["conversation"]==external["conversation"]
                        web(site,case,output,"view",event="assignment_followup.queued",label=GITEA_CLUE,
                            trace="原会话已处理 "+GITEA_CLUE,request=external["host_request"],screenshot="gitea-followup")
                        # Replay the verified provider comment under a new delivery ID to simulate redelivery.
                        payload = {"repository":{"full_name":repo},"action":"created","issue":{"number":issue["number"]},
                                   "comment":{"id":comment["id"],"body":GITEA_CLUE},"sender":{"id":actor}}
                        raw = json.dumps(payload).encode()
                        signature = hmac.new(webhook_secret.encode(),raw,hashlib.sha256).hexdigest()
                        duplicate = httpx.post(f"http://127.0.0.1:{port}/gitea",content=raw,trust_env=False,headers={
                            "X-Gitea-Signature":signature,"X-Gitea-Delivery":"controlled-retry","X-Gitea-Event":"issue_comment"})
                        assert duplicate.raise_for_status().json()["delivery"]==external["delivery"]
                        guest_message = "Guest comment retained as evidence."
                        with httpx.Client(base_url=url,auth=("guest",pwd),trust_env=False) as guest:
                            guest.post(comments,json={"body":guest_message}).raise_for_status()
                        guest_row = wait(lambda:next((row for row in events(site,case) if row["kind"]=="ticket.evidence"
                                                    and row["payload"]["text"]==guest_message),None))
                        similar = api.post(path+"/issues",json={"title":"Check the main laboratory observation"}).raise_for_status().json()
                        other = wait(lambda:next((row["id"] for row in site.api("GET","overview") if row["id"]!=case),None))
                        status_error(409,"POST",site,f"cases/{other}/external-ticket",
                                     {"source":"gitea","external_id":str(issue["number"]),
                                      "assignment":wait(lambda: site.api("GET",f"cases/{other}/assignments"))[0]["id"]})
                        status_error(404,"POST",site,f"cases/{other}/assignments/{assignment['id']}/messages",
                                     {"key":"wrong-case","text":"cross-case"})
                        referred = site.api("POST","cases",{"key":"explicit-resume","text":"Manual continuity investigation."})["id"]
                        site.api("PUT",f"cases/{referred}/members/gitea-reviewer?level=edit")
                        anchor = wait(lambda:next((row for row in site.api("GET",f"cases/{referred}/assignments")
                                                  if row["outcome"]=="completed"),None))
                        reference_clue = "GITEA-CLUE: link a new issue with an exact assignment reference."
                        linked_issue = api.post(path+"/issues",json={"title":reference_clue,
                            "body":f"<!-- aidc-resume: {referred}/{anchor['id']} -->"}).raise_for_status().json()
                        reference_turn = wait(lambda:check_turn(site,referred,anchor["id"],reference_clue))
                        assert site.api("GET",f"cases/{referred}/external-ticket")["external_id"]==str(linked_issue["number"])
                        assert {row["id"] for row in site.api("GET","overview")}=={case,other,referred}
                        revoked_text = "Mapped participant no longer has edit access."
                        member(site,"gitea-reviewer","view")
                        api.post(comments,json={"body":revoked_text}).raise_for_status()
                        revoked_row = wait(lambda:next((row for row in events(site,case) if row["kind"]=="ticket.evidence"
                                                      and row["payload"]["text"]==revoked_text),None))
                        seen = wait(lambda:next((c for c in api.get(comments).raise_for_status().json()
                                                if "AIDC Swarm "+case in c["body"]),None))
                        member(site,"gitea-reviewer","edit")
                        def case_idle():
                            history = events(site,case)
                            queued = {row["delivery"] for row in history if row["kind"].endswith(".queued")}
                            finished = {row["delivery"] for row in history if row["kind"]=="host.ended"}
                            return queued <= finished
                        wait(case_idle)
                        archive = site.api("POST",f"cases/{case}/close-diagnosis",
                                           {"reason":"只读取证完成，保留原外部工单关联。"})
                        assert archive["state"]=="closed"
                        archive_clue = "Continue by reading the archived evidence."
                        api.post(comments,json={"body":archive_clue}).raise_for_status()
                        archive_turn = wait(lambda:next((row for row in events(site,case) if row["kind"]=="followup.queued"
                                                        and row["payload"]["text"]==archive_clue),None))
                        archived_result = wait(lambda:next((row for row in events(site,case) if row["kind"]=="host.ended"
                                                            and row["delivery"]==archive_turn["delivery"]),None))
                        assert archived_result["payload"]["outcome"]=="completed"
                        recorded = turns(site,case)
                        assert [row["kind"] for row in recorded["worker_turns"]].count("assignment_followup")==2
                        write_json(output/"case-timeline.json",recorded)
                        return {"case":case,"assignment":assignment["id"],"gitea_issue":issue["number"],
                                "gitea_comment":comment["id"],"web":web_turn,"gitea":external,
                                "similar_issue":similar["number"],"similar_case":other,"received_duplicate":duplicate.json()["delivery"],
                                "guest_evidence_seq":guest_row["seq"],"revoked_evidence_seq":revoked_row["seq"],
                                "status_comment":seen["id"],"restarted_pid":pid,
                                "explicit_reference":{"case":referred,"issue":linked_issue["number"],"turn":reference_turn},
                                "archived_followup_seq":archive_turn["seq"]}
            finally:
                (output/"site.log").write_bytes((site.manifest.parent/"site.log").read_bytes())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case",choices=("gitea-continuity","adx-live-followup"))
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--adx-profile",type=Path)
    args = parser.parse_args()
    args.output.mkdir(mode=0o700,parents=True,exist_ok=True)
    if args.case=="adx-live-followup" and not args.adx_profile:
        parser.error("--adx-profile is required for adx-live-followup")
    summary = (adx_case(json.loads(args.adx_profile.read_text()),args.output)
               if args.case=="adx-live-followup" else gitea_case(args.output))
    write_json(args.output/"continuity.json",summary)


if __name__=="__main__":
    main()
