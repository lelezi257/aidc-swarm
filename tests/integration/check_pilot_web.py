"""Check configuration, shift work and human control in a disposable browser session."""
import argparse
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile

from pilot_site_fixture import Lab, to_proposal


HERE = Path(__file__).parent


def browser(lab, mode, output, **fields):
    payload = {"url": lab.base, "mode": mode, "output": str(output), **fields}
    runner = subprocess.run(["node", str(HERE / "check_pilot_web.cjs")],
                            input=json.dumps(payload), text=True, stdout=subprocess.PIPE, check=True)
    return json.loads(runner.stdout.strip().splitlines()[-1])


def web_connector(lab, output):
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
            evidence = browser(lab, "connector", output, admin=lab.admin, endpoint=origin + "/mcp",
                               model_endpoint=lab.env["AIDC_MODEL_URL"], expected=sample.stat().st_size)
            assert evidence["connector"]["readings"][0]["fields"]["已读取字节"] == sample.stat().st_size
            return evidence
        finally:
            child.terminate()
            child.wait(timeout=20)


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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=("manual-connection", "takeover-web", "investigation-web"))
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="aidc-pilot-web-") as path:
        lab = Lab(Path(path))
        try:
            scenario = {"manual-connection": web_connector, "takeover-web": takeover, "investigation-web": investigation}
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
