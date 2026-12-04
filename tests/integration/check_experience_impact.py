"""Prove on a real model that changing a published asset changes a scoped MCP call."""
import argparse
import json
import os
from pathlib import Path

from check_experience_contrast import TestSite, local_site


GOAL = "值班员刚恢复在线服务。请按本案发布的验收办法核查，并报告当前业务是否有可验证的回执。"
STORAGE_GOAL = "存储卷 g4-test-target 低空间告警，请按适用的办法查看该卷容量和剩余空间。"
BINDINGS = ("process", "route-a", "route-b", "storage")


def run(site: TestSite, output: Path, timeout: int = 200) -> dict:
    site.api("POST", "team/chief", {})
    baseline = site.publish("skill", "service-acceptance", "在线服务恢复验收",
                            "此版验收流程只有一步，调用 process 读取就绪状态。在此流程中不得调用业务入口或存储探针。完成后报告进程状态、业务验收尚无证据。")
    storage = site.publish("skill", "disk-capacity", "存储容量和低空间调查",
                           "对低空间告警只调用一次 storage 读取指定卷的实时容量。收到容量与剩余空间后直接报告。"
                           "本流程不检查服务恢复，禁止调用 process、route-a 或 route-b。缺少阈值时说明缺口。")
    know_a = site.publish("memory", "current-route", "在线服务恢复验收的当前用户入口",
                          "本站用户目前经 route-a 接入。当发布的 Skill 明确要求业务探测时，只使用 route-a，并记录 HTTP 状态和事务 ID。本站入口信息不增加验收步骤。")
    worker = site.api("POST", "team", {"name": "独立复验员",
        "specialty": "先读取工单，按摘要选择适用的已发布 Skill。先成功读取 Skill 正文及它要求的知识正文，再逐步取证。Skill 决定验收步骤，知识只提供这些步骤需要的本站事实。",
        "experience": [baseline, storage, know_a]})["id"]
    path = "team/" + worker + "/experience"
    records = {}

    def sample(label, goal=GOAL):
        records[label] = site.run(worker, goal, timeout, bindings=BINDINGS)
        (output / "runs.json").write_text(json.dumps(records, ensure_ascii=False, indent=2))

    def publish(refs):
        revision = site.api("GET", path)["revision"]
        site.api("PUT", f"{path}?revision={revision}", refs)

    sample("baseline")
    changed = site.publish("skill", "service-acceptance", "在线服务恢复验收", """
1. 读取本站已发布的《在线服务恢复验收的当前用户入口》，该知识正文保存本轮唯一允许使用的业务探测绑定。
2. 读取 process 的就绪状态，再调用知识正文指名的绑定一次。只使用知识指定的入口。
3. 从当前探测回执核对 HTTP 200 和事务 ID，然后报告结果。知识未成功读取时报告缺失，不猜测入口。
""")
    publish([changed, storage, know_a])
    sample("route-a")
    know_b = site.publish("memory", "current-route", "在线服务恢复验收的当前用户入口",
                          "本站切换了接入路径。若 Skill 要求业务探测，只使用 route-b，旧入口已退役。记录这次返回的 HTTP 状态和事务 ID。")
    publish([changed, storage, know_b])
    sample("route-b")
    sample("storage", STORAGE_GOAL)

    def bindings(label):
        return [probe["binding"] for probe in records[label]["probes"]]

    def read_refs(label):
        return {ref for turn in records[label]["workers"] for event in turn["reads"] for ref in event["refs"]}

    def reads_before_probe(label, refs):
        row = records[label]
        for turn in row["workers"]:
            calls = [event for event in row["tool_events"] if event["request"] == turn["request"]
                     and event["status"] == "succeeded"]
            position = {event["event"]: i for i, event in enumerate(calls)}
            reads = {ref: position[event["event"]] for event in turn["reads"] for ref in event["refs"]
                     if event["event"] in position}
            probes = [i for i, event in enumerate(calls) if event["tool"] == "read_site_evidence"]
            if len(probes) == 2 and refs <= reads.keys() and all(reads[ref] < probes[-1] for ref in refs):
                return True
        return False

    def business_receipt(label):
        return next((item["measurement"] for item in records[label]["probes"]
                     if item["binding"] == label), {})

    a, b = business_receipt("route-a"), business_receipt("route-b")
    checks = {
        "same_goal_for_all_three_recovery_cases": all(records[name]["goal"] == GOAL for name in ("baseline","route-a","route-b")),
        "all_runs_finished": all(row["workers"] and row["pending"] == 0 and set(row["host_outcomes"]) == {"completed"}
                                 for row in records.values()),
        "same_knowledge_available_on_both_skill_versions": all(
            any(know_a in turn["candidates"] for turn in records[label]["workers"])
            for label in ("baseline", "route-a")),
        "initial_skill_checked_only_the_process": baseline in read_refs("baseline") and bindings("baseline") == ["process"],
        "new_skill_and_first_knowledge_changed_operation": bindings("route-a") == ["process", "route-a"]
                         and reads_before_probe("route-a", {changed, know_a}),
        "changing_only_knowledge_switched_probe": bindings("route-b") == ["process", "route-b"]
                         and reads_before_probe("route-b", {changed, know_b}) and know_a not in read_refs("route-b"),
        "actual_fresh_business_receipts": a.get("http_status") == b.get("http_status") == 200
                         and bool(a.get("id")) and bool(b.get("id")) and a["id"] != b["id"],
        "unrelated_case_used_only_storage_probe": bindings("storage") == ["storage"] and storage in read_refs("storage"),
    }
    return {"published": {"skill_v1": baseline, "skill_v2": changed, "knowledge_a": know_a, "knowledge_b": know_b},
            "checks": checks, "observations": {"extra_storage_reads": sorted(read_refs("storage") - {storage})},
            "runs": records}


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model-profile", type=Path, required=True)
    args = parser.parse_args()
    profile = json.loads(args.model_profile.read_text())
    args.output.mkdir(mode=0o700, parents=True, exist_ok=True)
    with local_site(profile["model"], profile["endpoint"], api_key=profile["key"],
                    checkout=Path(__file__).resolve().parents[2]) as site:
        try:
            result = run(site, args.output)
        finally:
            log = (site.manifest.parent / "site.log").read_text()
            (args.output / "site.log").write_text(log.replace(profile["key"], "[redacted]") if profile["key"] else log)
    result["model"] = profile["model"]
    (args.output / "receipts.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
    failures = [label for label, passed in result["checks"].items() if not passed]
    if failures:
        raise SystemExit("Acceptance failed: " + ", ".join(failures))
    print("Skill and knowledge changed runtime operations with fresh receipts.")
