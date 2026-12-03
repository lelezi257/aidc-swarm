"""Install shipped documents and roles onto a trusted site connector."""
from __future__ import annotations

import json
import os
import re
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlsplit

from filelock import FileLock

from aidc_swarm.agents.identity import CHIEF, PERSONA
from aidc_swarm.host.models import ColleagueSettings
from aidc_swarm.site import binding_rules, provider_catalog

PACK_ROOT = Path(__file__).parent
KUBERNETES = "kubernetes-inference"
SAFE_NAME = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\Z")
KUBE_METHODS = {"workload_status", "request_metrics", "probe_logs", "verify_completion"}


def manifest():
    root = PACK_ROOT / KUBERNETES
    value = json.loads((root / "manifest.json").read_text())
    for item in value["documents"]:
        item["body"] = (root / item["file"]).read_text()
    value["digest"] = provider_catalog.digest(value)
    return value


def endpoint(url: str, token: str = "") -> dict:
    target = urlsplit(url)
    if (target.scheme not in {"https", "http"} or not target.hostname or target.username or target.password
            or target.query or target.fragment or not target.path or target.netloc != target.netloc.lower()):
        raise ValueError("请填写站点许可的 MCP 服务地址")
    origin = f"{target.scheme}://{target.netloc}"
    allowed = {part.strip().rstrip("/") for part in os.getenv("AIDC_PACK_MCP_ORIGINS", "").split(",")}
    if origin not in allowed or (target.scheme == "http" and target.hostname not in {"127.0.0.1", "localhost", "::1"}):
        raise ValueError("MCP 主机未获站点许可，非本机地址须使用 HTTPS")
    connection = {"transport": "streamable-http", "url": url}
    if token:
        if not re.fullmatch(r"AIDC_PACK_TOKEN_[A-Z0-9_]{1,48}", token) or not os.getenv(token):
            raise ValueError("请选择已配置的连接凭据引用")
        connection["header_env"] = {"Authorization": token}
    return connection


def draft(tenant, pack, *, name, candidate, url, token, namespace, service, alert_source, alert_name, enable_actions):
    if not SAFE_NAME.fullmatch(name):
        raise ValueError("接入名称须为小写字母、数字或连字符")
    if bool(candidate) == bool(url):
        raise ValueError("请选择一个候选连接或填写 MCP 地址")
    existing = provider_catalog.deployed_catalog(tenant)
    if candidate:
        config = deepcopy(existing.get(candidate))
        if not config or not any(r.get("method") == "workload_status" for r in config.get("reads", [])):
            raise ValueError("该候选连接缺少工作负载查询")
        scope = next(r["scope"] for r in config["reads"] if r["method"] == "workload_status")
        config["reads"] = [r for r in config["reads"] if r.get("method") in KUBE_METHODS and r.get("scope") == scope]
        valid_actions = [r for r in config.get("actions", []) if r.get("scope") == scope and
                         r.get("method") == "restore_replica" and
                         any(read["id"] == r.get("verification", {}).get("binding") and
                             read["method"] == "verify_completion" for read in config["reads"])]
        if enable_actions and not valid_actions:
            raise ValueError("该接入缺少已登记的恢复动作或独立复验")
        config["actions"] = valid_actions if enable_actions else []
        for kind in ("reads", "actions"):
            for entry in config.get(kind, []):
                for bound in (entry, entry.get("verification", {})):
                    slots = bound.get("employee_slots", [])
                    bound.pop("employees", None)
                    bound["employee_slots"] = [pack["candidate_roles"].get(slot, slot) for slot in slots]
                after = entry.get("after_action")
                if after and after["server"] == candidate:
                    after["server"] = name
                verification = entry.get("verification")
                if verification and verification.get("server") == candidate:
                    verification["server"] = name
        if not enable_actions:
            for row in config["reads"]:
                if row["method"] == "verify_completion":
                    row.pop("after_action", None)
    else:
        if not SAFE_NAME.fullmatch(namespace) or not SAFE_NAME.fullmatch(service):
            raise ValueError("填写 Kubernetes 命名空间和服务名")
        config = endpoint(url, token)
        scope = f"{namespace}/{service}"
        alert = {"source": alert_source, "labels": {"namespace": namespace, "service": service, "alertname": alert_name}}
        config["reads"] = [
            {"id": label, "method": method, "employee_slots": [role], "scope": scope, "alert_match": alert}
            for label, method, role in (("workload", "workload_status", "investigator"),
                ("request-metrics", "request_metrics", "investigator"), ("probe-logs", "probe_logs", "investigator"),
                ("live-completion", "verify_completion", "verifier"))
        ]
        if enable_actions:
            raise ValueError("请通过经部署人员审核的候选连接启用固定恢复动作")
    slots = provider_catalog.employee_slots(config)
    if not slots or not slots.issubset(pack["local_roles"]):
        raise ValueError("连接器角色无法映射到能力包")
    return config


def install(tenant, actor, name, pack, config, selection, library, service, persona):
    """Repeatable under one site lock. The connector is published last."""
    path = binding_rules.database()
    with FileLock(str(path.parent / "pack-publication.lock"), timeout=20):
        source = provider_catalog.candidates(path, tenant)
        if name in binding_rules.deployment(tenant) or name in provider_catalog.deployed_catalog(tenant):
            raise ValueError("该连接名称已由站点占用，请使用另一个名称")
        if name in source and provider_catalog.digest(source[name]) != provider_catalog.digest(config):
            raise ValueError("该接入已发布不同配置。新配置请另存为新接入并重新审阅")
        model = selection(tenant)
        selected = {role: [] for role in pack["local_roles"]}
        package_refs = {item["ref"] for item in library.index(tenant)
                        if item["source"].startswith(f"AIDC {pack['name']} ")}
        for item in pack["documents"]:
            ref = library.publish(tenant, item["kind"], item["name"], item["summary"],
                                  f"AIDC {pack['name']} {pack['version']}", item["body"])
            for role in item["roles"]:
                selected[role].append(ref)
        team = {w.source_template_id: w for w in service.list_colleagues(tenant) if w.enabled and w.current_version}
        if CHIEF not in team:
            service.create_colleague(tenant, ColleagueSettings(name="HyperAgent", persona=PERSONA, capabilities=model),
                                     source_template_id=CHIEF, unique_source=True)
        assignments = {}
        for role in sorted(provider_catalog.employee_slots(config)):
            role_id = f"pack-{pack['name']}-{role}"
            entry = team.get(role_id)
            if entry is None:
                asset = pack["local_roles"][role]
                settings = ColleagueSettings(name=asset["name"], description=asset["specialty"],
                    persona=persona(asset["specialty"]), capabilities=replace(model, **library.select(tenant, selected[role])))
                entry = service.create_colleague(tenant, settings, source_template_id=role_id, unique_source=True)
            else:
                settings = service.read_settings(tenant, entry.agent_id)
                refs = (*settings.capabilities.skills, *settings.capabilities.knowledge)
                retained = [ref for ref in refs if ref not in package_refs]
                wanted = replace(settings.capabilities, **library.select(tenant, [*retained, *selected[role]]))
                if wanted != settings.capabilities:
                    updated = service.update_settings(tenant, entry.agent_id, replace(settings, capabilities=wanted),
                                                      expected_revision=entry.revision)
                    service.publish(tenant, entry.agent_id, expected_revision=updated.revision)
            assignments[role] = entry.agent_id
        provider_catalog.publish_pack(path, tenant, name, actor, config, pack["digest"], assignments)
        return assignments


PRESETS = {
    "adx": {"title": "ADX 沙箱取证", "methods": {"read_sandbox_text", "sandbox_info", "command_status"}},
    "observability": {"title": "Prometheus / Grafana / Loki", "methods": {"query_prometheus", "query_loki_logs"}},
}


def preset(tenant, kind, name, candidate, employee):
    if not SAFE_NAME.fullmatch(name) or name == candidate:
        raise ValueError("填写与候选连接不同的发布名称")
    template = PRESETS.get(kind)
    provisioned = provider_catalog.deployed_catalog(tenant).get(candidate)
    if not template or not provisioned:
        raise ValueError("请选择本站预登记的连接")
    config = deepcopy(provisioned)
    config["actions"] = []
    config["reads"] = [r for r in config.get("reads", []) if r["method"] in template["methods"]]
    if not config["reads"]:
        raise ValueError("候选连接缺少此预设需要的读工具")
    for entry in config["reads"]:
        entry.pop("employee_slots", None)
        if not entry.get("scope") or entry.get("after_action") or entry.get("cases"):
            raise ValueError("该预设需要固定资源且可独立读取的绑定")
        entry["employees"] = [employee]
        if kind == "adx" and (config.get("provider_kind") != "adx"
                or entry.get("arguments", {}).get("environment_id") != entry["scope"]):
            raise ValueError("ADX 连接未固定沙箱身份")
    return config
