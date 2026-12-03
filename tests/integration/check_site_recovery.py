"""Run an isolated crash, replay, backup and image rollback exercise on a Linux Docker host."""
from __future__ import annotations

import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import math
import os
from pathlib import Path
import secrets
import statistics
import subprocess
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener
from uuid import uuid4


def docker(*args):
    return subprocess.check_output(["docker", *map(str, args)], text=True).strip()


def until(check, timeout=120):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        value = check()
        if value:
            return value
        time.sleep(0.2)
    raise RuntimeError("Timed out waiting for " + check.__name__)


def run(image, prior, count):
    image = docker("image", "inspect", "-f", "{{.Id}}", image)
    prior = docker("image", "inspect", "-f", "{{.Id}}", prior)
    prefix = "aidc-g5-" + uuid4().hex[:10]
    model, console = prefix + "-model", prefix + "-site"
    tokens = {role: secrets.token_urlsafe(32) for role in ("admin", "alert", "view")}
    folder = Path(__file__).resolve().parent
    with ExitStack() as cleanup:
        work = Path(cleanup.enter_context(tempfile.TemporaryDirectory(prefix=prefix)))
        data = work / "current"
        data.mkdir(mode=0o700)
        uid, gid = map(int, docker("run","--rm","--entrypoint","python", image,"-c",
                                  "import os;print(os.getuid(),os.getgid())").split())
        def own(path):
            os.chown(path,uid,gid)
        own(data)
        identities = data / "identities.json"
        identities.write_text(json.dumps([dict(id=r,tenant="recovery",role=r,token=v) for r,v in tokens.items()]))
        identities.chmod(0o600)
        own(identities)
        docker("network","create","--internal",prefix)
        def remove(*args):
            subprocess.run(["docker",*args],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        cleanup.callback(remove,"network","rm",prefix)
        worker_file = work / "worker"
        worker_file.touch(mode=0o644)
        gate = work / "gate"
        gate.mkdir(mode=0o700)
        own(gate)
        mounts = [item for source, target in ((folder,"/fixture"),(worker_file,"/tmp/worker"))
                  for item in ("-v",str(source)+":"+target+":ro")]
        docker("run","-d","--name",model,"--network",prefix,"--network-alias","model",
               *mounts,"-v",str(gate)+":/gate","--entrypoint","python",image,"-B","/fixture/recovery_model_fixture.py")
        cleanup.callback(remove,"rm","-f",model)
        def start(name, version, state):
            docker("run","-d","--name",name,"--network",prefix,"--cpus","2","--memory","2g",
                   "-v",str(state)+":/data","-e","AIDC_MODEL=wiretest","-e","AIDC_MODEL_KEY=fixture-only",
                   "-e","AIDC_MODEL_URL=http://model:8081/v1", version)
            cleanup.callback(remove,"rm","-f",name)
            return docker("inspect","-f","{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",name)
        host = start(console,image,data)
        client = build_opener(ProxyHandler({}))
        def api(method, path, body=None, role="admin"):
            request = Request("http://"+host+":8080/api/"+path,
                              data=None if body is None else json.dumps(body).encode(),method=method,
                              headers={"Authorization":"Bearer "+tokens[role],"Content-Type":"application/json"})
            with client.open(request,timeout=15) as response:
                payload=response.read()
                return json.loads(payload) if "json" in response.headers.get("Content-Type","") else payload.decode()
        def health():
            try:
                return api("GET","me")["role"] == "admin"
            except (OSError, URLError):
                return False
        until(health)
        api("POST","team/chief",{})
        worker_file.write_text(api("POST","team",{"name":"Intake reader","specialty":"Read original intake."})["id"])
        def policy(paused, revision):
            return api("PUT","site/dispatch",dict(paused=paused,active_limit=3,revision=revision))
        try:
            api("GET","site/dispatch",role="view")
        except HTTPError as exc:
            assert exc.code == 403
        else:
            raise AssertionError("Viewer was allowed to read dispatch administration")
        held=policy(True,0)
        def send(i):
            key="g5-burst-"+str(i)
            t=time.monotonic()
            case=api("POST","alerts",dict(key=key,text=key),"alert")["id"]
            return i, case, (time.monotonic()-t)*1000
        def burst(indices):
            with ThreadPoolExecutor(max_workers=4) as pool:
                return list(pool.map(send,indices))
        t=time.monotonic()
        first=burst([i for i in range(count) for _ in range(2)])
        burst_s=time.monotonic()-t
        ids={i:case for i,case,_ in first}
        assert len(set(ids.values()))==count and all(ids[i]==case for i,case,_ in first)
        assert api("GET","site/dispatch")["queued"]==count
        # The separate duty worker appends one inbox receipt per fallback notice.
        # Measure crash recovery after those writes have also been acknowledged.
        until(lambda: all(any(e["kind"] == "duty.transport" and json.loads(e["payload"])["state"] == "inbox_only"
                              for e in api("GET", "cases/" + case)) for case in ids.values()), timeout=count+60)
        t=time.monotonic()
        docker("kill","--signal","KILL",console)
        docker("start",console)
        host=docker("inspect","-f","{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",console)
        until(health)
        for case in ids.values():
            kinds = [e["kind"] for e in api("GET", "cases/" + case)]
            assert kinds == ["intake.queued", "duty.unstaffed", "duty.fallback", "duty.transport"], kinds
        recovery_s=time.monotonic()-t
        state=api("GET","site/dispatch")
        assert (state["paused"],state["revision"],state["queued"],state["active"])==(True,held["revision"],count,0)
        replay=burst(range(count))
        assert all(ids[i]==case for i,case,_ in replay)
        peak=0
        def drained():
            nonlocal peak
            status=api("GET","site/dispatch")
            peak=max(peak,status["active"])
            assert status["active"]<=3
            return not (status["active"] or status["queued"])
        t=time.monotonic()
        policy(False,held["revision"])
        until(lambda: (gate/"worker-started").exists(),150)
        held=policy(True,2)
        # SIGTERM arrives while the native worker is still waiting on the model.
        with ThreadPoolExecutor(max_workers=1) as executor:
            stop = executor.submit(docker, "stop", "--time", "90", console)
            until(lambda: "Shutting down" in subprocess.check_output(
                ["docker","logs",console],stderr=subprocess.STDOUT,text=True),10)
            assert not stop.done()
            (gate/"release").touch(mode=0o644)
            stop.result(timeout=90)
        assert docker("inspect","-f","{{.State.ExitCode}}",console) in {"0","143"}
        docker("start", console)
        host=docker("inspect","-f","{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",console)
        until(health)
        until(lambda: api("GET","site/dispatch")["active"]==0)
        waiting=api("GET","site/dispatch")["queued"]
        before={}
        pending_reports=0
        for case in ids.values():
            events=api("GET","cases/"+case)
            reported={e["delivery"] for e in events if e["kind"]=="report.queued"}
            accepted={e["delivery"] for e in events if e["kind"]=="host.accepted"}
            pending_reports+=len(reported-accepted)
            before[case]=events
        assert 0 < pending_reports <= waiting
        t2=time.monotonic()
        docker("kill","--signal","KILL",console)
        docker("start",console)
        host=docker("inspect","-f","{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",console)
        until(health)
        assert api("GET","site/dispatch")["queued"]==waiting
        assert all(api("GET","cases/"+case)==events for case,events in before.items())
        child_recovery_s=time.monotonic()-t2
        policy(False,held["revision"])
        until(drained,240)
        drain_s=time.monotonic()-t
        requests=set()
        for case in ids.values():
            history=api("GET","cases/"+case)
            types=Counter(e["kind"] for e in history)
            expected={"intake.queued":1,"delegation.queued":1,"report.queued":1,"host.accepted":3,"host.ended":3}
            assert all(types[k]==v for k,v in expected.items()), (case,dict(types))
            ended=[json.loads(e["payload"]) for e in history if e["kind"]=="host.ended"]
            assert all(item["outcome"]=="completed" and not item["missing_report"] for item in ended),ended
            traces=api("GET","cases/"+case+"/executions")
            calls=Counter(e["tool"] for e in traces if e["kind"]=="tool.completed" and e["status"]=="succeeded")
            assert calls["delegate_task"]==1 and calls["read_case_input"]==1, dict(calls)
            requests.update(item["request_id"] for item in ended)
        assert len(requests)==3*count
        sample=ids[0]
        original=api("GET","cases/"+sample)
        original_report=api("GET","cases/"+sample+"/report")
        policy(True,4)
        docker("stop","-t","10",console)
        def snap(op, source, dest):
            # Run with the deployed Python/runtime and app UID so owner-only secrets remain usable.
            return docker("run","--rm","-v",str(work)+":/test","--entrypoint","python",image,
                          "/opt/aidc/snapshot.py",op,"/test/"+source,"/test/"+dest)
        own(work)
        t=time.monotonic()
        backed=snap("backup","current","backup")
        backup_s=time.monotonic()-t
        docker("start",console)
        host=docker("inspect","-f","{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}",console)
        until(health)
        _, late, _=send(count)
        docker("stop","-t","10",console)
        t=time.monotonic()
        restored=snap("restore","backup","restored")
        host=start(prefix+"-restored",image,work/"restored")
        until(health)
        assert api("GET","cases/"+sample)==original and api("GET","cases/"+sample+"/report")==original_report
        assert set(c["id"] for c in api("GET","cases"))==set(ids.values())
        restore_s=time.monotonic()-t
        assert api("GET","site/dispatch")["paused"]
        _,late_replayed,_=send(count)
        assert late != late_replayed and send(count)[1]==late_replayed
        docker("stop","-t","10",prefix+"-restored")
        snap("restore","backup","prior")
        t=time.monotonic()
        host=start(prefix+"-old",prior,work/"prior")
        until(health)
        assert api("GET","cases/"+sample)==original and api("GET","cases/"+sample+"/report")==original_report
        rollback_s=time.monotonic()-t
        delays=sorted(row[2] for row in first)
        return {"graceful_stop_during_worker":"worker finished; durable parent reply survived restart","cases":count,"concurrent_senders":4,"initial_submissions":len(first),"redelivery_after_kill":count,
                "unique_host_requests":len(requests),"delegations":count,"child_reports":count,
                "duplicate_cases":0,"lost_acknowledged_cases_after_process_restart":0,
                "active_limit":3,"peak_sampled_active":peak,"http_ack_p50_ms":round(statistics.median(delays),1),
                "http_ack_p95_ms":round(delays[math.ceil(len(delays)*0.95)-1],1),"burst_duration_s":round(burst_s,3),
                "kill_to_all_original_histories_s":round(recovery_s,3),
                "child_reports_queued_before_second_kill":pending_reports,
                "second_kill_to_identical_histories_s":round(child_recovery_s,3),
                "first_resume_to_empty_including_second_crash_s":round(drain_s,3),
                "cold_backup_s":round(backup_s,3),"backup":backed,"restored":restored,
                "restore_to_authenticated_history_and_report_s":round(restore_s,3),
                "old_image_start_to_authenticated_identical_history_and_report_s":round(rollback_s,3),
                "backup_boundary":{"saved_cases":count,"later_events_missing":1,"redelivery_created_new_case":True},
                "image":image,
                "previous_image":prior,
                "model":"scripted tool decisions, real WorkSwarm employee host","sample_case":sample}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image",required=True)
    parser.add_argument("--prior-image",required=True)
    parser.add_argument("--cases",type=int,default=12)
    args=parser.parse_args()
    if not 1<=args.cases<=200:
        parser.error("--cases must be between 1 and 200")
    print(json.dumps(run(args.image,args.prior_image,args.cases),indent=2))
