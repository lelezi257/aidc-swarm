"""Check configuration, shift work and human control in a disposable browser session."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile

from pilot_site_fixture import Lab, to_proposal
from pilot_storage_model import StorageModel
from check_duty_workbench import setup_identities


HERE = Path(__file__).parent


def browser(lab, mode, output, **fields):
    payload = {"url": lab.base, "mode": mode, "output": str(output), **fields}
    runner = subprocess.run(["node", str(HERE / "check_pilot_web.cjs")],
                            input=json.dumps(payload), text=True, stdout=subprocess.PIPE, check=True)
    return json.loads(runner.stdout.strip().splitlines()[-1])


@contextmanager
def storage_server(lab, output):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    sample = lab.root / "volume/sample"
    sample.parent.mkdir()
    sample.write_bytes(b"hello from the customer volume")
    with (output / "external.log").open("w") as log:
        child = subprocess.Popen([sys.executable, str(HERE / "pilot_storage_mcp.py"), str(lab.root), str(port)],
                                 stdout=log, stderr=log)
        try:
            def accepting():
                with socket.socket() as client:
                    return client.connect_ex(("127.0.0.1", port)) == 0
            lab.wait(accepting, 12, "external MCP ready")
            lab.env["AIDC_MCP_ORIGINS"] = origin
            lab.env["AIDC_PACK_TOKEN_STORAGE_READ"] = "Bearer loopback-demo"
            lab.start()
            yield origin + "/mcp", sample
        finally:
            child.terminate()
            child.wait(timeout=20)


def web_connector(lab, output):
    with storage_server(lab, output) as (endpoint, sample):
        assert "AIDC_PROVIDER_CATALOG_FILE" not in lab.env
        lab.tokens.update(setup_identities(lab.site))
        evidence = browser(lab, "connector", output, admin=lab.admin, endpoint=endpoint,
                           alert_credential=lab.tokens["duty-monitor"],
                           model_endpoint=lab.env["AIDC_MODEL_URL"], expected=sample.stat().st_size)
        assert evidence["connector"]["readings"][0]["fields"]["已读取字节"] == sample.stat().st_size
        return evidence


def takeover(lab, output):
    lab.start()
    lab.setup()
    case, plan = to_proposal(lab, "inference")
    another_case, _ = to_proposal(lab, "training", claim=False)
    status, _ = lab.call("operator", "PUT", f"cases/{case}/members/relief?level=edit")
    assert status == 200
    return browser(lab, "takeover", output, admin=lab.admin, relief=lab.tokens["relief"],
                   case=case, other_case=another_case, action=plan["id"])


def investigation(lab, output):
    lab.start()
    lab.setup()
    marker = lab.root / "hold-observe"
    marker.touch()
    case = lab.alert("training")
    assert lab.call("operator", "POST", f"cases/{case}/claim", {})[0] == 200
    lab.wait(lambda: (lab.root / "observe-started").exists(), 25, "initial worker is in an MCP read")
    original = lab.call("operator", "GET", f"cases/{case}/assignments")[1][0]
    assert original["request_id"] and not original["outcome"]
    root = f"cases/{case}"
    result = browser(lab, "investigation", output, admin=lab.admin, case=case,
                     employee=original["employee_name"], assignment=original["id"])
    assert lab.call("operator", "GET", root+"/assignments")[1][0]["outcome"] is None
    (lab.root / "release-observe").touch()
    lab.wait_kind(case, "host.accepted", count=3, seconds=55)
    lab.settle(case, 85)
    # Confirm the recorded request came from the original assignment's worker.
    ledger = lab.root / "aidc" / "aidc.sqlite3"
    import sqlite3
    from contextlib import closing
    with closing(sqlite3.connect(ledger)) as db:
        old = db.execute("SELECT agent,conversation FROM deliveries WHERE id=?", (original["id"],)).fetchone()
        delivery = db.execute("SELECT parent,agent,conversation,terminal,request_id FROM deliveries WHERE id=?",
                              (result["delivery"],)).fetchone()
    assert delivery[:3] == (original["id"], *old) and delivery[3] == "completed" and delivery[4], delivery
    result["verified"] = {"assignment": original["id"], "agent": old[0], "conversation": old[1],
                          "followup_request": delivery[4], "terminal": delivery[3]}
    result["trace"] = lab.call("operator", "GET", root+"/executions")[1]
    receipts = [item for item in result["trace"] if item.get("receipt")]
    assert any(item.get("arguments", {}).get("binding") == "observe" and item["duration_ms"] >= 0 for item in receipts)
    return result


def storage(lab, output):
    fixture = HERE / "labs/storage"
    spec = json.loads((fixture / "capability.json").read_text())
    with storage_server(lab, output) as (endpoint, sample):
        (sample.parent / "slow-read").touch()
        lab.tokens.update(setup_identities(lab.site))
        api = lab.site.api
        api("POST", "team/chief", {})

        def publish(kind, slug, title, body, tags, previous=None):
            asset = {"kind": kind, "name": slug, "title": title, "summary": title,
                     "source": "验收站发布的存储经验", "body": body, "tags": tags}
            draft = api("POST", "experience/drafts", {"asset": asset, "revision": previous})
            return api("POST", f"experience/assets/{draft['id']}/transition",
                       {"operation": "publish", "revision": draft["revision"]})
        good = publish("skill", "slow-read", "存储文件读取检查", (fixture/"SKILL.md").read_text(),
                       ["scope:edge-volume", "signal:VolumeReadTooSlow"])
        new = publish("skill", "slow-read", "存储文件读取检查",
                       (fixture/"SKILL.md").read_text()+"\n记录相同文件读取的耗时及字节数。",
                       ["scope:edge-volume", "signal:VolumeReadTooSlow"], good["revision"])
        wrong_scope = publish("skill", "other-volume", "存储文件读取检查", (fixture/"SKILL.md").read_text(),
                              ["scope:another-volume"])
        knowledge = publish("memory", "store-site", "本站读取验收口径", (fixture/"KNOWLEDGE.md").read_text(),
                            ["scope:edge-volume"])
        lab.provider.refs = [new["latest"], knowledge["latest"]]
        lab.provider.investigator = api("POST", "team", {"name": "存储现场调查员", "specialty": "判断实际文件读取速度",
            "experience": [*lab.provider.refs, wrong_scope["latest"]]})["id"]
        lab.provider.verifier = api("POST", "team", {"name": "存储独立复验员", "specialty": "重新读取同一份文件",
            "experience": [knowledge["latest"]]})["id"]
        now = datetime.now(timezone.utc)
        api("POST", "duty/shifts", {"primary":"operator","backup":"relief","severity":"P2",
            "starts":(now-timedelta(minutes=1)).isoformat(),"ends":(now+timedelta(hours=1)).isoformat(),"timeout_minutes":5})
        match = {"source":"duty-monitor","labels":spec["notice"]}
        path = ["content",0,"text","$json"]
        def field(key, value):
            return {"path": path+[key], "equals":value}
        def bound(data, workers):
            return {**data,"scope":spec["scope"],"alert_match":match,"employees":workers,"arguments":{}}
        method = spec["operation"]
        lab.manifest.write_text(json.dumps({"g4":{spec["name"]:{"transport":"streamable-http","url":endpoint,
            "header_env":{"Authorization":"AIDC_PACK_TOKEN_STORAGE_READ"},
            "reads":[bound({**spec["observation"],"workspace":{"kind":"observation","title":"文件读取时延",
                "fields":{"延时毫秒":path+["elapsed_ms"],"样本字节":path+["sample_bytes"]}}},[lab.provider.investigator]),
                bound({"id":spec["verification"]["id"],"method":spec["verification"]["method"]},[lab.provider.verifier]),
                bound({"id":"journal","method":method["lookup"]},[])],
            "actions":[bound({"id":method["id"],"method":method["method"],"agent_proposable":True,"description":"恢复同卷文件读取",
                "action_id_argument":method["identifier_argument"],"acknowledgement":[field("state","executed")],
                "reconciliation":{"read_binding":"journal","id_argument":method["identifier_argument"],
                    "id_path":path+[method["id_field"]],"scope_path":path+[method["scope_field"]],
                    "checks":[field("state","executed")]},
                "verification":{"server":spec["name"],"binding":spec["verification"]["id"],
                    "checks":[field("healthy",True)],"employees":[lab.provider.verifier]}},[lab.provider.investigator])]}}}))
        payload = {"version":"4","alerts":[{"status":"firing","fingerprint":"storage-slow-read",
                   "startsAt":now.isoformat(),"labels":{**spec["notice"],"severity":"P2"},
                   "annotations":{"summary":"客户反馈读取同一文件耗时明显变长"}}]}
        status, alerts = lab.call("duty-monitor","POST","alerts/alertmanager",payload)
        assert status == 200, alerts
        case = alerts["alerts"][0]["id"]
        assert lab.call("operator","POST",f"cases/{case}/claim",{})[0] == 200
        lab.wait_kind(case, "action.proposed", seconds=60)
        plan = lab.proposal(case)
        result = browser(lab, "storage", output, admin=lab.admin, relief=lab.tokens["relief"], case=case,
                         action=plan["id"], selected=new["latest"], knowledge=knowledge["latest"],
                         wrong=wrong_scope["latest"], stale=good["latest"])
        events = lab.events(case)
        measurements = [(seq, json.loads(data["result"]["content"][0]["text"])) for seq,kind,data in events
                        if kind=="evidence.collected"]
        assert measurements[0][1]["elapsed_ms"]>=150 and measurements[-1][1]["healthy"]
        receipt = json.loads((sample.parent/"action-receipt.json").read_text())
        assert receipt["operation"] == plan["id"] and receipt["volume"] == spec["scope"]
        assert lab.row(case)["closed"]
        result.update(measurements=measurements, operation=receipt, events=events)
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=("manual-connection", "takeover-web", "investigation-web", "storage-pilot"))
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="aidc-pilot-web-") as path:
        lab = Lab(Path(path), handler=StorageModel) if args.case == "storage-pilot" else Lab(Path(path))
        try:
            scenario = {"manual-connection": web_connector, "takeover-web": takeover, "investigation-web": investigation, "storage-pilot": storage}
            result = scenario[args.case](lab, args.output)
            result["journal"] = lab.journal()
            if args.case == "takeover-web":
                assert sum(item["tool"] == "inference_restore" for item in result["journal"]) == 1
                assert any(item["tool"] == "inference_verify" for item in result["journal"])
            (args.output / "evidence.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
        finally:
            lab.close()
            if (lab.root / "site.log").exists():
                (args.output / "site.log").write_bytes((lab.root / "site.log").read_bytes())


if __name__ == "__main__":
    os.umask(0o077)
    main()
