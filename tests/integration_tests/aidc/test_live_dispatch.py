"""Opt-in acceptance on a dedicated AIDC site with a real tool-capable model."""
import os
import time
import uuid

import httpx
import pytest


@pytest.mark.skipif(not os.getenv("AIDC_E2E_URL"), reason="requires a dedicated live AIDC site")
def test_hyperagent_selects_workers_and_receives_both_reports():
    with httpx.Client(base_url=os.environ["AIDC_E2E_URL"],timeout=45,
                      headers={"Authorization":"Bearer "+os.environ["AIDC_E2E_ADMIN_TOKEN"]}) as client:
        def request(method, path, data=None):
            result=client.request(method,path,json=data)
            assert result.is_success, (path,result.status_code)
            return result.json()

        request("POST","/api/team/chief",{})
        existing=request("GET","/api/team")
        for name, specialty in [("队列调查员","核对任务中提供的队列深度，解释单点测量能否证明排队。"),
                                ("时延调查员","核对实测时延，指出业务影响及还需什么独立测量。")]:
            if not any(w["name"]==name for w in existing):
                request("POST","/api/team",{"name":name,"specialty":specialty})
        case=request("POST","/api/cases",{"key":uuid.uuid4().hex,"text":
            "合成存储慢读：队列深度从 2 到 14，请求 P95 从 12 ms 到 80 ms。"
            "请分别委托合适的专项员工核对队列与时延，等到两人报告后归纳。"})
        path="/api/cases/"+case["id"]
        deadline=time.monotonic()+300
        while time.monotonic()<deadline:
            events=request("GET",path)
            if sum(e["kind"]=="host.ended" for e in events)>=5:
                break
            time.sleep(2)
        traces=request("GET",path+"/executions")
        calls=[e for e in traces if e["kind"]=="tool.completed" and e["status"]=="succeeded"]
        assert len({e["call"] for e in calls if e["tool"]=="delegate_task"})>=2
        assert len({e["agent"] for e in calls if e["tool"]=="read_case_input"})>=2
        assert sum(e["kind"]=="report.queued" for e in events)>=2
        assert len({e["request"] for e in traces if e["kind"]=="execution.final"})>=5
