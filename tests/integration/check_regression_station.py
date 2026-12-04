"""Open two independent empty Web stations against Kubernetes and real ADX."""
import argparse
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit

import httpx

from check_duty_workbench import LAB_ENV, lab_environment
from check_experience_contrast import local_site
import duty_live_site
from observability_model_fixture import Handler


REPO = Path(__file__).resolve().parents[2]
PATH = ["content", 0, "text", "$json"]
CANDIDATE = "regression-site"


class SetupModel(Handler):
    def choose(self, body):
        return ("site_connection_check", {}) if any(
            tool["function"]["name"] == "site_connection_check" for tool in body["tools"]) else None


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2))


def observe(transport, *, method, scope, args, title, fields):
    return {**transport, "reads": [{
        "id": method, "method": method, "scope": scope, "arguments": args,
        "workspace": {"kind": "resource", "title": title,
                      "fields": {label: PATH + [key] for label, key in fields.items()}},
    }]}


def web(output, connector, *, dead_origin="", **options):
    with tempfile.TemporaryDirectory(prefix="aidc-station-catalog-") as temp:
        catalog = Path(temp) / "catalog.json"
        write_json(catalog, {"g4": {CANDIDATE: connector}})
        environment = {**lab_environment(), "AIDC_PROVIDER_CATALOG_FILE": str(catalog)}
        if dead_origin:
            environment["AIDC_MCP_ORIGINS"] = dead_origin
        with local_site(None, None, checkout=REPO, environment=environment) as site:
            identities = site.manifest.parent / "ids"
            members = json.loads(identities.read_text())
            for member, role in (("backup", "edit"), ("monitor", "alert")):
                members.append({"tenant": "g4", "id": member, "role": role, "token": secrets.token_urlsafe(32)})
            write_json(identities, members)
            payload = {"site": site.url.removesuffix("api/"), "token": site.token, "candidate": CANDIDATE,
                       "source": "monitor", "output": str(output), **options}
            try:
                response = subprocess.run(
                    ["node", str(Path(__file__).with_name("check_station_web.cjs"))], text=True,
                    input=json.dumps(payload), stdout=subprocess.PIPE, check=True,
                )
                evidence = json.loads(response.stdout.strip().splitlines()[-1])
                write_json(output / "workspace.json", evidence)
                return evidence
            finally:
                (output / "site.log").write_bytes((site.manifest.parent / "site.log").read_bytes())


def empty(output: Path):
    connector = observe(
        {"transport": "stdio", "command": sys.executable, "args": [duty_live_site.__file__, str(output)],
         "env_refs": LAB_ENV},
        method="workload_status", scope=duty_live_site.INFERENCE, args={},
        title="工作负载", fields={"命名空间": "namespace", "就绪副本": "ready_replicas"},
    )
    with ThreadingHTTPServer(("127.0.0.1", 0), SetupModel) as model:
        serve = threading.Thread(target=model.serve_forever, daemon=True)
        serve.start()
        try:
            observed = web(output, connector, mode="read-only", model="wiretest", key="only-used-in-this-test",
                           endpoint=f"http://127.0.0.1:{model.server_port}/v1")
        finally:
            model.shutdown()
            serve.join()
    assert any(row.get("fields", {}).get("就绪副本") == 1
               and row["fields"].get("命名空间") == duty_live_site.NAMESPACE
               for row in observed["connector"]["readings"]), "Expected one ready replica from the real test cluster"


@contextmanager
def sandbox(profile: dict, output: Path):
    if profile.get("sdk_path"):
        sys.path.insert(0, profile["sdk_path"])
    from adx_environment import ConnectionConfig, Environment

    address = profile["address"]
    origin = urlsplit("https://" + address)
    if origin.hostname not in {"127.0.0.1", "localhost", "::1"} or not origin.port or origin.path or origin.username:
        raise ValueError("Use the loopback address of a dedicated ADX test cluster")
    ca = str(Path(profile["ca_file"]).resolve())
    previous_ca = os.environ.get("SSL_CERT_FILE")
    os.environ["SSL_CERT_FILE"] = ca
    cleanup = {"sandbox_deleted": False, "issued_key_revoked": False}
    tenant = "aidc-e2e-" + secrets.token_hex(5)
    try:
        with httpx.Client(base_url=f"https://{address}", verify=ssl.create_default_context(cafile=ca),
                          trust_env=False, timeout=20) as admin:
            admin.headers["Authorization"] = "Bearer " + Path(profile["admin_key_file"]).read_text().strip()
            issued = admin.post("/api/admin/v1/keys", json={"tenantId": tenant, "expiresAtUnixSeconds": int(time.time()) + 1800})
            issued.raise_for_status()
            key = issued.json()
            env_id = None
            try:
                token = key["apiKey"]
                connection = ConnectionConfig(address, token, verify_tls=True)
                target = Environment(image=profile["image"], runtime=profile.get("runtime", "runsc"),
                                     cpu=500, memory=1024, idle_timeout=600, detached=True,
                                     connection=connection, name=tenant)
                env_id = target.id
                try:
                    assert target.get_info().state.lower() == "running", "The lab sandbox did not start"
                finally:
                    target.close()
                with tempfile.TemporaryDirectory(prefix="aidc-adx-access-") as temp:
                    token_file = Path(temp) / "tenant-key"
                    token_file.write_text(token)
                    yield observe(
                        {"transport": "stdio", "provider_kind": "adx", "command": "/usr/bin/env",
                         "args": [f"PYTHONPATH={profile.get('sdk_path', '')}", f"SSL_CERT_FILE={ca}",
                                  f"AIDC_ADX_ENVIRONMENT={env_id}", f"AIDC_ADX_ADDRESS={address}",
                                  f"AIDC_ADX_TOKEN_FILE={token_file}", sys.executable,
                                  str(REPO / "deploy/aidc/adx_commands_mcp.py")]},
                        method="sandbox_info", scope=env_id, args={"environment_id": env_id}, title="沙箱状态",
                        fields={"沙箱 ID": "environment_id", "状态": "state", "CPU": "cpu", "内存": "memory"},
                    ), env_id
            finally:
                try:
                    if env_id:
                        Environment.delete(env_id, connection=connection)
                        with httpx.Client(base_url=f"https://{address}", verify=ssl.create_default_context(cafile=ca),
                                          trust_env=False, timeout=10) as tenant_client:
                            for _ in range(15):
                                directory = tenant_client.get("/api/instances", params={"instance_id": env_id},
                                                              headers={"Authorization": "Bearer " + token})
                                if directory.status_code == 404:
                                    cleanup["sandbox_deleted"] = True
                                    break
                                directory.raise_for_status()
                                if not any(row.get("id") == env_id for row in directory.json()):
                                    cleanup["sandbox_deleted"] = True
                                    break
                                time.sleep(1)
                            else:
                                raise RuntimeError("ADX still lists the sandbox after delete")
                finally:
                    revoked = admin.delete("/api/admin/v1/keys/" + key["key"]["id"])
                    revoked.raise_for_status()
                    cleanup["issued_key_revoked"] = True
    finally:
        write_json(output / "cleanup.json", cleanup)
        if previous_ca is None:
            os.environ.pop("SSL_CERT_FILE", None)
        else:
            os.environ["SSL_CERT_FILE"] = previous_ca


def adx_only(output: Path, profile: dict):
    with sandbox(profile, output) as (connector, env_id):
        with socket.socket() as unserved:
            unserved.bind(("127.0.0.1", 0))
            origin = f"http://127.0.0.1:{unserved.getsockname()[1]}"
            observed = web(output, connector, dead_origin=origin, deadEndpoint=origin + "/mcp", sandbox=env_id)
        assert any(row.get("fields", {}).get("沙箱 ID") == env_id
                   and str(row["fields"].get("状态")).lower() == "running"
                   for row in observed["connector"]["readings"]), "No verified status from the provisioned ADX sandbox"


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", choices=("empty", "adx-only"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--adx-profile", type=Path)
    args = parser.parse_args()
    args.output.mkdir(mode=0o700, parents=True, exist_ok=True)
    if args.scenario == "empty":
        empty(args.output)
    else:
        if not args.adx_profile:
            parser.error("--adx-profile is required for adx-only")
        adx_only(args.output, json.loads(args.adx_profile.read_text()))
    print(args.scenario, "PASS", flush=True)
