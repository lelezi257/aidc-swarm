"""Apply the editable station template using existing tenant services."""
from __future__ import annotations

import asyncio
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
import hmac
import json
from pathlib import Path
import sqlite3
from urllib.parse import urlsplit
from typing import Literal

from fastapi import HTTPException
from filelock import AsyncFileLock, Timeout
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

from aidc_swarm.agents.identity import CHIEF, PERSONA
from aidc_swarm.host.models import ColleagueSettings, PersistentAgentError
from aidc_swarm.intake.duty import Fallback, Shift, notification_routes
from aidc_swarm.site import binding_rules, provider_catalog, starter_assets
from aidc_swarm.site.connectors import approved_http_endpoint, credential_references, discover_config, mcp_origins

PRESETS = {
    "adx": ("ADX", "http://127.0.0.1:8080/mcp"),
    "kubernetes": ("Kubernetes", "http://127.0.0.1:8081/mcp"),
    "prometheus": ("Prometheus", "http://127.0.0.1:8082/mcp"),
    "loki": ("Loki", "http://127.0.0.1:8083/mcp"),
    "grafana": ("Grafana", "http://127.0.0.1:8084/mcp"),
    "slurm": ("Slurm", "http://127.0.0.1:8085/mcp"),
}
NAME = r"^[a-z0-9][a-z0-9-]{0,62}$"


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


def forbid_inline_credentials(value):
    target = urlsplit(value)
    if target.username or target.password or target.query or target.fragment:
        raise ValueError("地址中不应包含凭据、查询参数或片段")
    return value


class ModelConfig(Config):
    enabled: bool = True
    label: str = Field(default="DeepSeek", min_length=1, max_length=120)
    model: str = Field(default="deepseek-chat", min_length=1, max_length=150)
    endpoint: str = Field(default="https://api.deepseek.com/v1", min_length=8, max_length=600)
    api_key: SecretStr = SecretStr("")

    _endpoint_safe = field_validator("endpoint")(forbid_inline_credentials)


class ReadBinding(Config):
    id: str = Field(pattern=NAME, max_length=63)
    method: str = Field(pattern=r"^[a-zA-Z0-9_.-]{1,100}$")
    scope: str = Field(min_length=1, max_length=250)
    role: str = Field(default="investigator", min_length=1, max_length=100)
    arguments: dict = Field(default_factory=dict, max_length=30)
    alert_match: dict[str, str | dict[str, str]] | None = None
    workspace: dict[str, str | dict[str, list[str | int]]] | None = None

    @model_validator(mode="after")
    def validate_binding(self):
        if self.alert_match:
            source = self.alert_match.get("source")
            labels = self.alert_match.get("labels")
            if (set(self.alert_match) != {"source", "labels"} or not isinstance(source, str)
                    or not source or not isinstance(labels, dict) or not labels or not all(labels.values())):
                raise ValueError("告警绑定须包含告警来源及非空标签")
        if self.workspace:
            fields = self.workspace.get("fields")
            if (self.workspace.get("kind") not in ("resource", "observation")
                    or not isinstance(fields, dict) or not fields or
                    not all(isinstance(path, list) and path for path in fields.values())):
                raise ValueError("工作台映射须指定资源或观测类型及回执字段路径")
        return self


class Connection(Config):
    name: str = Field(min_length=1, max_length=63, pattern=NAME)
    preset: str = Field(default="custom", pattern="^(?:" + "|".join((*PRESETS, "custom")) + ")$")
    enabled: bool = False
    url: str = Field(default="", max_length=600)
    credential_ref: str = Field(default="", max_length=64, pattern=r"^(|AIDC_PACK_TOKEN_[A-Z0-9_]{1,48})$")
    candidate: str = Field(default="", max_length=150)
    roles: dict[str, str] = Field(default_factory=dict, max_length=20)
    read_bindings: list[ReadBinding] = Field(default_factory=list, max_length=20)
    mode: Literal["read", "recovery"] = "read"

    _url_safe = field_validator("url")(forbid_inline_credentials)


class AdmissionRule(Config):
    name: str = Field(min_length=1, max_length=100)
    labels: dict[str, str] = Field(default_factory=dict, max_length=20)


class Ingress(Config):
    enabled: bool = False
    source: str = Field(default="", max_length=150)
    admission: Literal["off", "observe", "auto"] = "observe"
    rules: list[AdmissionRule] = Field(default_factory=list, max_length=30)

    @model_validator(mode="after")
    def unique_rules(self):
        if len({rule.name for rule in self.rules}) != len(self.rules):
            raise ValueError("接单规则名称须唯一")
        return self


class Notifications(Config):
    mode: Literal["inbox", "site"] = "inbox"
    fallback: Fallback | None = None
    shift: Shift | None = None


class Role(Config):
    enabled: bool = True
    name: str = Field(min_length=1, max_length=120)
    specialty: str = Field(min_length=1, max_length=2000)


class Template(Config):
    revision: int = Field(default=0, ge=0)
    model: ModelConfig = Field(default_factory=ModelConfig)
    connectors: list[Connection] = Field(default_factory=list, max_length=20)
    assets: list[str] = Field(default_factory=list, max_length=50)
    team: dict[str, Role] = Field(default_factory=dict, max_length=3)
    ingress: Ingress = Field(default_factory=Ingress)
    notification: Notifications = Field(default_factory=Notifications)
    recovery: Literal["approval", "preauthorized"] = "approval"

    @model_validator(mode="after")
    def validate_inventory(self):
        names = [c.name for c in self.connectors]
        if len(set(names)) != len(names):
            raise ValueError("连接名称须唯一")
        if set(self.assets) - (starter_assets.SKILLS.keys() | starter_assets.MEMORY.keys()):
            raise ValueError("模板中包含本站未提供的内置资产")
        if self.team.keys() - starter_assets.ROLES.keys():
            raise ValueError("请使用模板支持的角色")
        return self


def defaults() -> Template:
    return Template(
        connectors=[Connection(name=key, preset=key, url=url) for key, (_, url) in PRESETS.items()],
        assets=[*starter_assets.SKILLS, *starter_assets.MEMORY],
        team={key: Role(name=name, specialty=specialty) for key, (name, specialty) in starter_assets.ROLES.items()},
    )


def saved(path: Path, tenant: str) -> dict | None:
    if not path.exists():
        return None
    with closing(sqlite3.connect(path)) as db:
        present = db.execute("SELECT 1 FROM sqlite_master WHERE name='station_templates'").fetchone()
        if not present:
            return None
        row = db.execute("SELECT value FROM station_templates WHERE tenant=?", (tenant,)).fetchone()
        if not row:
            return None
        data = json.loads(row[0])
        ingress = data["template"]["ingress"]
        if "admission" not in ingress:
            ingress["admission"] = "auto" if ingress["enabled"] else "observe"
            ingress["rules"] = [legacy_admission_rule()] if ingress["enabled"] else []
        return data


def legacy_admission_rule():
    return {"name": "沿用原自动接单", "labels": {}}


def policy(tenant: str) -> dict | None:
    data = saved(binding_rules.database(), tenant)
    return data["template"] if data else None


def initialize(path: Path):
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("CREATE TABLE IF NOT EXISTS station_templates(tenant TEXT PRIMARY KEY,value TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS station_alerts(tenant TEXT,source TEXT,case_id TEXT,status TEXT,"
                   "at TEXT DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(tenant,source,case_id))")


def template_dict(template: Template) -> dict:
    data = template.model_dump(mode="json")
    data["model"]["api_key"] = ""
    return data


class StationInitialization:
    def __init__(self, *, profiles, selection, service, library, duty, members, worker_persona, health):
        self.path = binding_rules.database()
        initialize(self.path)
        self.profiles = profiles
        self.selection = selection
        self.service = service
        self.library = library
        self.duty = duty
        self.members = members
        self.persona = worker_persona
        self.health = health

    def read(self, tenant):
        data = saved(self.path, tenant)
        if data is None:
            template = defaults()
            results = {}
            active = next((p for p in self.profiles.list(tenant) if p["is_default"] and p["probe"] == "tool_call_ok"), None)
            if active:
                template.model = ModelConfig(label=active["label"], model=active["model"], endpoint=active["endpoint"])
                results["model"] = result("enabled", "沿用已测试的站点凭据")
            data = {"template": template_dict(template), "results": results}
        deployed = provider_catalog.deployed_catalog(tenant)
        return {
            **data,
            "candidates": [{"name": name, "roles": sorted(provider_catalog.employee_slots(config)),
                            "recovery": bool(config.get("actions"))}
                           for name, config in deployed.items() if config.get("launch_policy") != "disabled"],
            "assets": list(starter_assets.documents().values()),
            "mcp_origins": mcp_origins(),
            "credential_references": credential_references(),
            "employees": [{"id": w.agent_id, "name": w.name} for w in self.service.list_colleagues(tenant)
                          if w.enabled and w.current_version and w.source_template_id != CHIEF],
            "identities": [{"name": p["id"], "role": p["role"]} for p in self.members() if p["tenant"] == tenant],
            "notification_recipients": list(notification_routes().get(tenant, {})),
        }

    async def apply(self, tenant: str, actor: str, template: Template, *, single=False) -> dict:
        lock = self.path.with_name("station-apply.lock")
        try:
            async with AsyncFileLock(str(lock), timeout=2):
                data = saved(self.path, tenant)
                previous = data["template"] if data else template_dict(defaults())
                if previous["revision"] != template.revision:
                    raise ValueError("另一位管理员已修改模板，请重新载入")
                if single:
                    return await self.apply_single(tenant, actor, template, data)
                return await self.apply_template(tenant, actor, template, previous, data)
        except Timeout as exc:
            raise ValueError("另一个配置正在生效，请稍后重试") from exc

    def write(self, tenant, template, results):
        data = {"template": template_dict(template), "results": results}
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("INSERT INTO station_templates VALUES(?,?) ON CONFLICT(tenant) DO UPDATE SET "
                       "value=excluded.value", (tenant, json.dumps(data, ensure_ascii=False)))
        return data

    async def apply_single(self, tenant, actor, template, data):
        if len(template.connectors) != 1:
            raise ValueError("请选择一项连接器")
        connection = template.connectors[0]
        existing = Template.model_validate(data["template"]) if data else defaults()
        existing.revision += 1
        existing.connectors = [c for c in existing.connectors if c.name != connection.name] + [connection]
        results = dict(data["results"]) if data else {}
        results["mcp:" + connection.name] = await self.apply_connection(
            tenant, actor, connection, self.team_ids(tenant))
        # Single edits leave legacy alert, notification and automatic policies alone.
        if not data and "chief" in self.team_ids(tenant):
            existing.ingress.enabled = True
            existing.ingress.admission = "auto"
            existing.ingress.rules = [AdmissionRule.model_validate(legacy_admission_rule())]
            existing.notification.mode = "site"
            existing.recovery = "preauthorized"
        return self.write(tenant, existing, results)

    async def apply_template(self, tenant, actor, template, previous, data):
        results = {}
        results["model"] = await self.apply_model(tenant, template.model)
        refs = self.publish_assets(tenant, template.assets)
        results["assets"] = result("enabled", f"可绑定 {len(refs)} 份内置经验")
        selected_team = {k: v.model_dump() for k, v in template.team.items()}
        already = data and data["results"].get("team", {}).get("state") == "enabled"
        if already and selected_team == previous["team"] and template.assets == previous["assets"]:
            results["team"] = result("enabled", "继续使用已发布的员工；可在团队页面按需更改")
        else:
            results["team"] = await self.apply_team(tenant, template.team, refs)
        roster = self.team_ids(tenant)
        old = {c["name"]: c for c in previous["connectors"]}
        current = {c.name for c in template.connectors}
        for name in old.keys() - current:
            provider_catalog.station_connection(self.path, tenant, name, actor, None, {})
        async with asyncio.TaskGroup() as group:
            tasks = {c.name: group.create_task(self.apply_connection(tenant, actor, c, roster))
                     for c in template.connectors}
        results.update({"mcp:" + name: task.result() for name, task in tasks.items()})
        results["ingress"] = self.check_ingress(tenant, template.ingress)
        if results["ingress"]["state"] == "failed":
            template.ingress = Ingress.model_validate(previous["ingress"])
        results["notification"] = self.apply_notifications(tenant, template.notification)
        if results["notification"]["state"] == "failed":
            template.notification = Notifications.model_validate(previous["notification"])
        template.revision += 1
        return self.write(tenant, template, results)

    def publish_assets(self, tenant, ids):
        assets = starter_assets.documents()
        return [self.library.publish(tenant, item["kind"], item["id"], item["summary"], item["source"], item["body"])
                for key in dict.fromkeys(ids) for item in [assets[key]]]

    async def apply_model(self, tenant, config):
        if not config.enabled:
            return result("disabled", "继续使用本站模型设置")
        key = config.api_key.get_secret_value().strip()
        try:
            match = [p for p in self.profiles.list(tenant) if (p["model"], p["endpoint"], p["label"]) ==
                     (config.model, config.endpoint, config.label)]
            if not key:
                if any(p["is_default"] and p["probe"] == "tool_call_ok" for p in match):
                    self.profiles.validate_endpoint(config.endpoint)
                    return result("enabled", "沿用已测试的站点凭据")
                return result("pending", "请填写模型 API Key")
            self.profiles.validate_endpoint(config.endpoint)
            same = next((p for p in reversed(match) if hmac.compare_digest(
                self.profiles.cipher.decrypt(self.profiles.row(tenant, p["id"])["credential"]), key.encode())), None)
            if same and same["is_default"] and same["probe"] == "tool_call_ok":
                return result("enabled", "已使用同一模型和凭据")
            ident = same["id"] if same else self.profiles.add(tenant, config.label, config.model, config.endpoint, key)
            verdict = await self.profiles.probe(tenant, ident)
            if verdict["ok"]:
                self.profiles.activate(tenant, ident)
                return result("enabled", "工具调用测试通过，已设为默认模型")
            return result("failed", f"模型工具调用测试：{verdict['result']}")
        except ValueError as exc:
            return result("failed", str(exc))

    def team_ids(self, tenant):
        sources = {CHIEF: "chief", **{f"station-{k}": k for k in ("investigator", "verifier")}}
        return {sources.get(w.source_template_id, w.agent_id): w.agent_id for w in self.service.list_colleagues(tenant)
                if w.enabled and w.current_version}

    async def apply_team(self, tenant, roles, refs):
        if not any(value.enabled for value in roles.values()):
            self.disable_team_roles(tenant, roles)
            return result("disabled", "模板员工未启用")
        try:
            model = self.selection(tenant)
        except HTTPException:
            return result("pending", "模型通过工具调用测试后重试发布员工")
        existing = {w.source_template_id: w for w in self.service.list_colleagues(tenant)}
        indexed = {d["ref"] for d in self.library.index(tenant) if d["source"].startswith("AIDC Swarm 通用资产 ")}
        try:
            for role, row in roles.items():
                source = CHIEF if role == "chief" else f"station-{role}"
                employee = existing.get(source)
                if not row.enabled:
                    if employee and employee.enabled:
                        self.service.set_enabled(tenant, employee.agent_id, enabled=False)
                    continue
                settings = self.service.read_settings(tenant, employee.agent_id) if employee else None
                manual_refs = [r for r in (*settings.capabilities.skills, *settings.capabilities.knowledge)
                               if r not in indexed] if settings else []
                base = settings.capabilities if settings else model
                capabilities = replace(base, **self.library.select(tenant, [*manual_refs, *refs]))
                persona = PERSONA + "\n" + row.specialty if role == "chief" else self.persona(row.specialty)
                if employee is None:
                    self.service.create_colleague(tenant, ColleagueSettings(name=row.name, description=row.specialty,
                        persona=persona, capabilities=capabilities), source_template_id=source, unique_source=True)
                else:
                    wanted = replace(settings, name=row.name, description=row.specialty,
                                     persona=persona, capabilities=capabilities)
                    if wanted != settings:
                        changed = self.service.update_settings(tenant, employee.agent_id, wanted, expected_revision=employee.revision)
                        self.service.publish(tenant, employee.agent_id, expected_revision=changed.revision)
                    if not employee.enabled:
                        self.service.set_enabled(tenant, employee.agent_id, enabled=True)
        except (ValueError, PersistentAgentError) as exc:
            return result("failed", str(exc))
        return result("enabled", f"{len(self.team_ids(tenant))} 位员工可接单")

    def disable_team_roles(self, tenant, roles):
        disabled = {CHIEF if role == "chief" else f"station-{role}" for role in roles}
        for employee in self.service.list_colleagues(tenant):
            if employee.source_template_id in disabled and employee.enabled:
                self.service.set_enabled(tenant, employee.agent_id, enabled=False)

    async def apply_connection(self, tenant, actor, row, roster):
        if not row.enabled:
            provider_catalog.station_connection(self.path, tenant, row.name, actor, None, {})
            return result("disabled", "未启用")
        try:
            if row.candidate:
                config = prepare_candidate(tenant, row)
            else:
                config = approved_http_endpoint(row.url, row.credential_ref)
                if len({binding.id for binding in row.read_bindings}) != len(row.read_bindings):
                    raise ValueError("同一连接器的读取绑定名称须唯一")
                config["reads"] = []
                for binding in row.read_bindings:
                    data = binding.model_dump(exclude={"role"}, exclude_none=True)
                    data["employees"] = [roster.get(binding.role, binding.role)]
                    config["reads"].append(data)
            published = {w.agent_id for w in self.service.list_colleagues(tenant)
                         if w.enabled and w.current_version and w.source_template_id != CHIEF}
            assignments = {}
            for slot in provider_catalog.employee_slots(config):
                requested = row.roles.get(slot, slot)
                employee = roster.get(requested, requested)
                if not requested or employee not in published:
                    return result("pending", f"请为连接角色 {slot} 选择已发布的专项员工")
                assignments[slot] = employee
            scoped = provider_catalog.resolve_assignments(config, assignments)
            tools = await discover_config(config)
            validate_tools(config, tools)
            if not row.candidate:
                for binding in config["reads"]:
                    if binding["employees"][0] not in published:
                        return result("pending", f"请为 {binding['id']} 选择已发布的专项员工")
                    if (tools[binding["method"]].get("annotations") or {}).get("readOnlyHint") is not True:
                        raise ValueError(f"工具 {binding['method']} 需要由 MCP 服务显式声明只读")
                config["web_read_only"] = True
                scoped = config
            provider_catalog.station_connection(self.path, tenant, row.name, actor, config, assignments)
            await self.health.sample(tenant, row.name, scoped, tools=tools)
            inventory = next((item for item in self.health.workspace(tenant) if item["name"] == row.name), {})
            observed = sum(item["state"] == "verified" for item in inventory.get("readings", []))
            return result("enabled", f"已发现 {len(tools)} 个 MCP 工具 · 已取得 {observed} 条工作台回执")
        except ValueError as exc:
            return result("failed", str(exc))
        except Exception as exc:
            def unauthorized(error):
                if isinstance(error, BaseExceptionGroup):
                    return any(unauthorized(member) for member in error.exceptions)
                return getattr(getattr(error, "response", None), "status_code", None) in {401, 403}
            if unauthorized(exc):
                return result("failed", "MCP 服务拒绝认证，请检查凭据引用和该凭据的访问权限")
            return result("failed", "MCP 服务暂时无法连接或未完成握手，请确认 Swarm 服务端能访问该地址")

    def check_ingress(self, tenant, ingress):
        if not ingress.enabled:
            return result("disabled", "Alertmanager 告警入口关闭")
        available = {p["id"] for p in self.members() if p["tenant"] == tenant and p["role"] == "alert"}
        if not available or (ingress.source and ingress.source not in available):
            return result("failed", "请选用本站已登记的告警来源")
        if ingress.admission == "auto" and not ingress.rules:
            return result("failed", "自动接单至少需要一条接单规则")
        descriptions = {
            "off": "只更新已建立的工单，暂不接收新告警",
            "observe": "记录告警和接单判断，等待值班员决定",
            "auto": "符合规则的新告警自动交给 HyperAgent",
        }
        return result("enabled", descriptions[ingress.admission])

    def apply_notifications(self, tenant, config):
        try:
            identities = self.members()
            if config.fallback:
                self.duty.set_fallback(tenant, config.fallback, identities)
            if config.shift:
                self.duty.ensure_shift(tenant, config.shift, identities)
        except ValueError as exc:
            return result("failed", str(exc))
        return result("enabled", "站内通知已启用" + ("，外部渠道按本站已登记路由投递" if config.mode == "site" else ""))


def result(state, detail):
    return {"state": state, "detail": detail}


def prepare_candidate(tenant, row):
    config = deepcopy(provider_catalog.deployed_catalog(tenant).get(row.candidate))
    if not config or config.get("launch_policy") == "disabled":
        raise ValueError("请选本站可信连接器")
    if row.mode == "recovery" and not config.get("actions"):
        raise ValueError("该连接没有经配置的恢复动作")
    if row.mode == "read":
        config["actions"] = []
        config["reads"] = [entry for entry in config.get("reads", []) if not entry.get("after_action")]
    for kind in ("reads", "actions"):
        for entry in config.get(kind, []):
            for condition in ("after_action", "verification"):
                ref = entry.get(condition)
                if ref and ref.get("server") == row.candidate:
                    ref["server"] = row.name
    return config


def validate_tools(config, tools):
    for kind in ("reads", "actions"):
        for entry in config.get(kind, []):
            if entry.get("unavailable_reason"):
                continue
            name = entry["method"]
            if name not in tools:
                raise ValueError(f"连接器未声明已配置的工具 {name}")
            if kind == "reads" and (tools[name].get("annotations") or {}).get("readOnlyHint") is False:
                raise ValueError(f"工具 {name} 声明为可写，不能绑定为现场读取")


def record_alert(path, tenant, source, receipts):
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.executemany("INSERT INTO station_alerts (tenant,source,case_id,status) VALUES(?,?,?,?) "
                       "ON CONFLICT(tenant,source,case_id) DO UPDATE SET status=excluded.status,at=CURRENT_TIMESTAMP "
                       "WHERE station_alerts.status<>excluded.status AND station_alerts.status<>'resolved'",
                       [(tenant, source, row["id"], row["status"]) for row in receipts if "id" in row])


def alert_activity(path, tenant):
    with closing(sqlite3.connect(path)) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute("SELECT source,status,at FROM station_alerts WHERE tenant=? "
                                               "ORDER BY at DESC,rowid DESC LIMIT 20", (tenant,))]
