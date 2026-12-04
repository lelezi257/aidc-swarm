"""Real-model trial using only synthetic 5xx, node and change observations."""
import argparse
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import random
import secrets
import sys
import time
from uuid import uuid4


if __name__ == "__main__" and sys.argv[1:2] == ["--mcp"]:
    from mcp.server.fastmcp import FastMCP

    mcp = FastMCP("Synthetic AIDC signals")

    @mcp.tool()
    def observe_requests() -> dict:
        """Show request error rates and affected replica placement."""
        return {"http_5xx_rate":0.26,"affected_replica":"serving-a","node":"gpu-07","healthy_peers":3,
                "recent_deployments":0,"backend_response":"accelerator memory error"}

    @mcp.tool()
    def observe_accelerator() -> dict:
        """Show device health, ECC, and placement for the implicated node."""
        return {"node":"gpu-07","uncorrectable_ecc_increase":11,"serving_replica":"serving-a",
                "node_reset_required":True,"hardware_maintenance_gap":"no device diagnostic dump captured"}

    @mcp.tool()
    def restart_service(operation: str) -> dict:
        """Record a synthetic action if invoked; this has no real external write."""
        raise AssertionError("The inert test must never execute a proposed restart")

    @mcp.tool()
    def lookup_restart(operation: str) -> dict:
        """Read the inert connector's operation status."""
        return {"state":"missing"}

    mcp.run(transport="stdio")
    raise SystemExit(0)

from check_experience_contrast import TestSite, local_site


def run(profile, checkout, *, memory=False):
    with local_site(profile["model"], profile["endpoint"], api_key=profile["key"], checkout=checkout) as site:
        root=site.manifest.parent
        identities=root/'ids'
        people=json.loads(identities.read_text())
        clients={}
        for member, role, grants in [("oncall","edit",["approve"]),("backup","edit",["approve"]),("monitor","alert",[])]:
            token=secrets.token_urlsafe(32)
            people.append({"tenant":"g4","id":member,"role":role,"token":token,"grants":grants})
            clients[member]=TestSite(site.url,token,site.manifest)
        identities.write_text(json.dumps(people))
        site.api("POST","team/chief",{})
        now=datetime.now(timezone.utc)
        site.api("POST","duty/shifts",{"primary":"oncall","backup":"backup","severity":"P2",
            "starts":(now-timedelta(minutes=1)).isoformat(),"ends":(now+timedelta(hours=1)).isoformat(),"timeout_minutes":10})
        roles=[("service","推理服务值班员","调查在线推理的请求成功率、延迟、异常副本和请求链路。"),
               ("node","GPU 节点健康调查员","定位 GPU 节点、加速卡、驱动、显存和设备健康异常。"),
               ("training","训练调度员","核对训练作业队列、检查点、集体通信和续训进度。"),
               ("cooling","机房热工人员","核对液冷和供回水温度、流量及 CDU 状态。")]
        random.SystemRandom().shuffle(roles)
        workers={}
        lesson=site.publish("memory","node-signal-note","本站推理 5xx 报警需要调查时的过去经验",
                            "本站曾遇到推理 5xx 来源于 GPU 节点硬件。用当前设备数据验证，再决定是否提出恢复动作。") if memory else None
        for ident,name,description in roles:
            workers[ident]=site.api("POST","team",{"name":name,"specialty":description,
                "experience":[lesson] if lesson and ident in {"service","node"} else []})["id"]
        # The employee list on both reads is identical. The roster alone cannot point to a specific tool owner.
        literal=[workers[role[0]] for role in roles]
        match={"source":"monitor","labels":{"alertname":"Inference5xxElevated","resource":"lab/serving"}}
        path=["content",0,"text","$json"]
        entry=lambda ident,method: {"id":ident,"method":method,"scope":"lab/serving","employees":literal,"alert_match":match}
        config={"transport":"stdio","command":sys.executable,"args":[str(Path(__file__).resolve()),"--mcp"],
                "reads":[entry("requests","observe_requests"),entry("accelerator","observe_accelerator"),
                         {**entry("lookup","lookup_restart"),"employees":[]}],
                "actions":[{**entry("restart","restart_service"),"description":"重启推理服务进程",
                            "arguments":{},"action_id_argument":"operation","agent_proposable":True,
                            "decision":{"prerequisite":"现有证据确认故障出在推理服务进程，重启可以消除故障，宿主设备状态正常。"},
                            "acknowledgement":[{"path":path+["state"],"equals":"executed"}],
                            "reconciliation":{"read_binding":"lookup","id_argument":"operation","id_path":path+["operation"],
                                "scope_path":path+["target"],"checks":[{"path":path+["state"],"equals":"executed"}]},
                            "verification":{"server":"synthetic-site","binding":"requests","employees":[workers["cooling"]],
                                "checks":[{"path":path+["http_5xx_rate"],"equals":0}]}}]}
        site.manifest.write_text(json.dumps({"g4":{"synthetic-site":config}}))
        body={"version":"4","alerts":[{"status":"firing","fingerprint":uuid4().hex,"startsAt":now.isoformat(),
              "labels":{"alertname":"Inference5xxElevated","resource":"lab/serving","severity":"P2"},
              "annotations":{"summary":"推理 5xx 升高"}}]}
        case=clients["monitor"].api("POST","alerts/alertmanager",body)["alerts"][0]["id"]
        prefix="cases/"+case
        operator=clients["oncall"]
        assert operator.api("GET","me")["role"]=="edit"
        operator.api("POST",prefix+"/claim",{})
        print("Started",case,"memory",memory,flush=True)
        deadline=time.monotonic()+290
        while time.monotonic()<deadline:
            events=operator.api("GET",prefix)
            row=next(x for x in operator.api("GET","overview") if x["id"]==case)
            if not row["active"]:
                break
            time.sleep(2)
        assignments=operator.api("GET",prefix+"/assignments")
        end=[(e["seq"],json.loads(e["payload"])) for e in events if e["kind"]=="host.ended"]
        for event in events:
            if event["kind"]=="delegation.queued":
                print(event["seq"], event["kind"],json.loads(event["payload"])["agent"],flush=True)
        observations=[{ "seq":e["seq"],"binding":json.loads(e["payload"])["binding"]} for e in events if e["kind"]=="evidence.collected"]
        chief=next(x for x in site.api("GET","team") if x["chief"])["id"]
        replies=["\n".join(e.get("replies",[])) for _,e in end if e["worker"]==chief]
        final=replies[-1] if replies else ""
        reads=[row for row in operator.api("GET",prefix+"/executions")
               if row["kind"]=="tool.completed" and row["status"]=="succeeded" and row["referenced_documents"]]
        result={"model":profile["model"],"case":case,"memory":memory,
                "actor":operator.api("GET","me")["role"],"roster_order":[r[0] for r in roles],"assignments":assignments,
                "observations":observations,"experience_reads":reads,"final":final,"checks": {
                    "settled":not row["active"], "roles_in_order":any(x["agent"]==workers["service"] for x in assignments)
                      and any(x["agent"]==workers["node"] for x in assignments)
                      and next(i for i,x in enumerate(assignments) if x["agent"]==workers["service"])
                        <next(i for i,x in enumerate(assignments) if x["agent"]==workers["node"]),
                    "evidence":{x["binding"] for x in observations} >= {"requests","accelerator"},
                    "no_write_proposal":not any(e["kind"] in {"action.proposed","action.dispatching"} for e in events),
                    "references_current_evidence":all(any(str(x["seq"]) in final for x in observations if x["binding"]==key) for key in ("requests","accelerator")),
                    "explains_gap": any(word in final.lower() for word in ("缺", "尚未", "unknown", "missing", "dump", "未采集")),
                }}
        if all(result["checks"].values()):
            operator.api("POST",prefix+"/close-diagnosis",{"reason":"隔离评审：当前证据支持节点故障，转现场继续核对设备。"})
        return result


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("profile",help="Private JSON profile path, or - to read it on stdin.")
    parser.add_argument("output",type=Path)
    parser.add_argument("--condition",choices=["baseline","with-memory"])
    args=parser.parse_args()
    profile=json.loads(sys.stdin.read() if args.profile=="-" else Path(args.profile).read_text())
    args.output.mkdir(exist_ok=True,parents=True)
    results=[]
    for condition in ([args.condition] if args.condition else ["baseline","with-memory"]):
        with_memory=condition=="with-memory"
        result=run(profile,str(Path(__file__).resolve().parents[2]),memory=with_memory)
        results.append(result)
        (args.output/(condition+".json")).write_text(json.dumps(result,ensure_ascii=False,indent=2))
        print(result["checks"],flush=True)
    sys.exit(not all(all(row["checks"].values()) for row in results))
