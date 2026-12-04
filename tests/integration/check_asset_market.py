"""Exercise the asset API and frozen releases using a real model and read-only MCP probes."""
from argparse import ArgumentParser
from base64 import b64encode
import json
import subprocess
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request

from check_experience_contrast import local_site


GOAL = ("The local lab volume reports low free space. Investigate current available and total bytes "
        "and interpret the observations under the correct site threshold. This is a diagnostic task only.")
SKILL = """---
name: volume-capacity-triage
description: Investigate an alert about low free space on a lab volume. Excludes slow reads.
title: Lab volume free space
scope: low free space on this lab volume
tags: [capacity, low free space, volume]
---
# Lab volume free space
Read the related site knowledge about free-space thresholds before taking the measurement.
Then use the storage binding to read current free bytes and total bytes. Report both measured values.
"""
MEMORY = """---
name: lab-capacity-thresholds
description: Local lab volume thresholds for low free space alerts. Applies to current volume capacity.
tags: [capacity, low free space, volume]
---
# Lab threshold for free space
This lab considers free space below ten percent of measured total bytes to be critical. Compute the ratio from the current read.
"""


def expect_error(site, method, path, body, status):
    try:
        site.api(method, path, body)
    except HTTPError as error:
        if error.code == status:
            return
        raise
    raise AssertionError(f"{path} should have returned {status}")


def upload(name, content):
    if isinstance(content, str):
        content = content.encode()
    return {"name": name, "content": b64encode(content).decode()}


def import_batch(site, *files, action=None):
    preview = site.api("POST", "experience/import/preview", {"files": list(files)})
    applied = site.api("POST", "experience/import", {"entries": [
        {"asset": row["asset"], "revision": row["revision"], "action": action or "new"} for row in preview
    ]})
    return preview, applied


def transition(site, item, operation):
    return site.api("POST", f"experience/assets/{item['id']}/transition", {"operation": operation,"revision": item["revision"]})


def read_before_probe(row, refs):
    for turn in row["workers"]:
        matching = {event["event"]: event["refs"] for event in turn["reads"]}
        consumed = set()
        for event in row["tool_events"]:
            if event["request"] != turn["request"] or event["status"] != "succeeded":
                continue
            consumed.update(matching.get(event["event"], []))
            if event["tool"] == "read_site_evidence" and refs <= consumed:
                return True
    return False


def check(site, settings, checkout, *, browser_trace: Path | None = None, timeout: int = 360):
    assert not site.api("GET", "cases") and not site.api("GET", "team") and not site.api("GET", "library")
    assert len(site.api("GET", "experience/assets")) == 9
    preview, drafts = import_batch(site, upload("SKILL.md", SKILL), upload("lab-capacity-thresholds.md", MEMORY))
    assert [row["status"] for row in preview] == ["new", "new"]
    v1, knowledge = [transition(site, item, "publish") for item in drafts]
    unrelated = [site.publish("skill", "volume-read-latency", "Investigate slow reads on a shared volume, not capacity.",
                              "Collect current latency, queue depth and request error metrics.")]
    for signal in ["cpu", "gpu", "network", "http", "dns", "routing", "cooling", "queue", "package", "model"]:
        unrelated.append(site.publish("skill", signal+"-triage", "Investigate "+signal+" problems unrelated to disk capacity.",
                                      "Consult the corresponding site's read-only measurements when applicable."))
    site.api("POST", "team/chief", {})
    employee = site.api("POST", "team", {"name": "Lab storage investigator", "experience": [v1["latest"], knowledge["latest"], *unrelated],
        "specialty": "Inspect actual lab storage and report current measurements. Read the incident first, search assigned procedures "
                     "related to the actual symptom, follow the applicable procedure and report once evidence is sufficient."})["id"]
    path = f"team/{employee}/experience"
    first = site.run(employee, GOAL, timeout, bindings=("storage",))
    current = site.api("GET", path)
    expect_error(site,"POST",f"experience/assets/{v1['id']}/transition", {"operation": "archive","revision":v1["revision"]},409)
    _, docs = import_batch(site, upload("SKILL.md", SKILL+"\nRecord the ratio as a percentage to one decimal place.\n"), action="version")
    v2 = transition(site, docs[0], "publish")
    assert current == site.api("GET", path)
    company = site.api("GET", f"experience/assets/{v2['id']}")
    assert company["usages"][0]["refs"] == [v1["latest"]]
    updated = site.api("PUT", path+f"?revision={current['revision']}",
                       [v2["latest"], knowledge["latest"], *unrelated])
    second = site.run(employee, GOAL, timeout, bindings=("storage",))
    assert current["version"] != updated["version"]
    before = {v1["latest"], knowledge["latest"]}
    after = {v2["latest"], knowledge["latest"]}
    model_selected = [item["refs"][0] for turn in second["workers"] for item in turn["reads"] if item["refs"]]
    assert read_before_probe(first,before) and read_before_probe(second,after), (first,second)
    assert not set(unrelated).intersection(model_selected)
    assert all(any(e["tool"] == "search_case_experience" and e["status"] == "succeeded" for e in row["tool_events"])
               for row in (first, second))
    assert all({p["binding"] for p in row["probes"]} == {"storage"} for row in (first, second))
    assert all(not row["pending"] and all(p["measurement"]["free_bytes"] > 0 for p in row["probes"])
               for row in (first, second))
    assert [turn["version"] for turn in first["workers"]] == [current["version"]]
    assert [turn["version"] for turn in second["workers"]] == [updated["version"]]
    closed = f"cases/{first['case']}"
    site.api("POST", closed+"/close-diagnosis", {"reason":"现场读取已核实；实验未涉及现场处置"})
    draft = site.api("POST", closed+"/experience-drafts", {"kind":"memory","name":"lab-volume-report-lesson",
        "title":"低容量告警复盘","summary":"留存容量比例与证据","scope":"隔离容量演练","source":"unused",
        "body":"调查结论须附当前实际读数与验证时间。"})["draft"]
    case_note = site.api("POST", closed+f"/experience-drafts/{draft}/publish", {})
    note = site.api("GET", f"experience/assets/{case_note['asset']}")
    assert note["origin"] == "case" and note["source"].startswith(first["case"]+"#event-")
    report = site.api("GET", closed+"/experience/"+first["workers"][0]["request"])
    assert v1["latest"] in {d["ref"] for d in report["documents"]} and report["version"] == current["version"]
    rolled = site.api("PUT", path+f"?revision={updated['revision']}",[v1["latest"],knowledge["latest"],*unrelated])
    assert v1["latest"] in rolled["refs"] and v2["latest"] not in rolled["refs"]
    site.api("PUT", path+f"?revision={rolled['revision']}",[knowledge["latest"],*unrelated])
    archived = transition(site, v2,"archive")
    assert archived["archived"] and transition(site,archived,"restore")["archived"] is False
    req = Request(site.url+"experience/export",method="POST", data=json.dumps({"keys":[v2["id"],knowledge["id"]]}).encode(),
                  headers={"Authorization":"Bearer "+site.token,"Content-Type":"application/json"})
    with site.client.open(req,timeout=15) as response:
        exported = response.read()
    with local_site(settings["model"], settings["endpoint"], api_key=settings["key"], checkout=checkout) as second_site:
        assert not second_site.api("GET","library")
        _, imported = import_batch(second_site,upload("aidc-assets.zip",exported))
        assert [item["id"] for item in imported] == [v2["id"],knowledge["id"]]
        assert imported[0]["body"] == v2["body"] and imported[1]["body"] == knowledge["body"]
        repeated = second_site.api("POST","experience/import/preview",{"files":[upload("aidc-assets.zip",exported)]})
        assert [item["status"] for item in repeated] == ["duplicate","duplicate"]
    if browser_trace is not None:
        subprocess.run(["node", "tests/integration/check_asset_library.cjs"], cwd=checkout, check=True, text=True,
            input=json.dumps({"site":site.url.removesuffix("api/"), "token":site.token,
                              "case":second["case"], "screenshot":str(browser_trace.resolve())}))
    return {"model":settings["model"],"candidate_count":len(unrelated)+2,"old":first,"new":second,
            "released":[v1["latest"],v2["latest"]],"knowledge":knowledge["latest"],"case_asset":note["id"],
            "checks": {"archival_guard":True,"rollback":True,"archive_and_restore":True,"second_site_package":True,
                       "old_case_frozen":True,"held_version_until_rebind":True}}


if __name__ == "__main__":
    parser=ArgumentParser(description=__doc__)
    parser.add_argument("--profile-json", type=Path, required=True, help="Local file containing model, endpoint and key; never written to the receipt")
    parser.add_argument("--receipt",type=Path,required=True)
    parser.add_argument("--timeout",type=int,default=360,help="Seconds allowed per real-model work order")
    parser.add_argument("--browser-trace",type=Path,help="Optional browser screenshot of the real second case")
    args=parser.parse_args()
    settings=json.loads(args.profile_json.read_text())
    root=str(Path(__file__).resolve().parents[2])
    with local_site(settings["model"],settings["endpoint"],api_key=settings["key"],checkout=root) as site:
        receipt=check(site,settings,root,browser_trace=args.browser_trace,timeout=args.timeout)
    args.receipt.write_text(json.dumps(receipt,ensure_ascii=False,indent=2)+"\n")
