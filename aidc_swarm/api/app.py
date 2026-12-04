from __future__ import annotations
import asyncio
from dataclasses import replace
from functools import partial
from aidc_swarm.config import SiteSettings, initial_model_name, initial_models
from aidc_swarm.host.session_scheduler import SchedulerLimits
import json
import logging
import fcntl
import os
import secrets
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from aidc_swarm.site import binding_rules, initialization
from aidc_swarm.intake.duty import Duty, Shift, notification_routes
from aidc_swarm.cases.dispatch_control import DispatchControl
from aidc_swarm.actions.actions import Actions
from aidc_swarm.actions.automatic import AutomaticActions
from aidc_swarm.intake.channel_setup import ChannelSetup
from aidc_swarm.intake.channels import ChannelBindings
from aidc_swarm.cases.cases import CaseLedger
from aidc_swarm.intake.admission import AlertAdmission
from aidc_swarm.agents.experience import ExperienceLibrary
from aidc_swarm.agents.models import ModelProfiles
from aidc_swarm.site.connector_health import ConnectorHealth
from aidc_swarm.agents.runtime import prepare_case_tools, pump_once
from aidc_swarm.host.agent_manager import AgentManager
from aidc_swarm.host.models import ColleagueSettings, CapabilitySelection, PersistentAgentError
from aidc_swarm.host.repository import PersistentAgentRepository, TemplateStore
from aidc_swarm.host.models import require_identifier
from aidc_swarm.host.service import ConfiguredModelProvider, PersistentAgentService
from aidc_swarm.host.ports.window_backend import WindowBackendStore
from aidc_swarm.agents.identity import CHIEF, PERSONA
from aidc_swarm.api import initialization_routes, market_routes, pack_routes, replay_routes, ticket_routes
from aidc_swarm.intake.tickets import TicketBridge
from aidc_swarm.api import (
    on_call_routes,
    channels_routes,
    site_routes,
    experience_routes,
    employees_routes,
    intake_routes,
    cases_routes,
    evidence_routes,
    ownership_routes,
    executions_routes,
    actions_routes,
)

log = logging.getLogger(__name__)

def create_app() -> FastAPI:
    settings = SiteSettings.load()
    root = settings.data / "aidc"
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    binding_rules.initialize(root)
    ledger = CaseLedger(root / "aidc.sqlite3")
    admission = AlertAdmission(ledger)
    control = DispatchControl(ledger)
    actions = Actions(ledger, reviewers=lambda tenant, case: reviewers(tenant, case))
    automatic = AutomaticActions(actions)
    duty = Duty(ledger)
    tickets = TicketBridge(ledger)
    connector_health=ConnectorHealth(root)

    def members():
        identities = json.loads(settings.identities.read_text())
        if any(not isinstance(p.get("token"), str) or len(p["token"]) < 24 or not p.get("tenant")
               or not p.get("id") or p.get("role") not in {"admin", "edit", "view", "alert", "wechat", "wecom"} for p in identities):
            raise ValueError("Invalid site identities")
        if any(not isinstance(p.get("grants", []), list) or
               any(not isinstance(g, str) or not g for g in p["grants"]) for p in identities if "grants" in p):
            raise ValueError("Invalid site grants")
        for identity in identities:
            require_identifier("namespace_id",identity["tenant"])
        if len({(p["tenant"],p["id"]) for p in identities}) != len(identities):
            raise ValueError("Duplicate member in this site")
        if len({p["token"] for p in identities}) != len(identities):
            raise ValueError("Duplicate identity token")
        return identities

    members()

    def principal(request: Request):
        scheme, _, token = request.headers.get("Authorization", "").partition(" ")
        if scheme.lower() == "bearer" and token.isascii() and token:
            for item in members():
                if secrets.compare_digest(item["token"], token):
                    return item
        raise HTTPException(401, "登录凭据无效")

    def roles(*allowed):
        def check(p=Depends(principal)):
            if p["role"] not in allowed:
                raise HTTPException(403, "当前身份没有此项权限")
            return p["tenant"]
        return check

    library = ExperienceLibrary(root)
    profiles = ModelProfiles(root)
    channels = ChannelBindings(ledger, profiles.cipher)
    im_setup=ChannelSetup(root,profiles.cipher)
    provider = ConfiguredModelProvider(lambda: profiles.entries(initial_models))

    def selection(t, override=None):
        try:
            chosen = profiles.selection(t, override)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        if not chosen and initial_model_name():
            chosen = initial_model_name()+"#0"
        if not chosen:
            raise HTTPException(409,"请先配置并测试站点模型")
        return CapabilitySelection(model=chosen)

    db = root / "agents.sqlite3"
    employees = PersistentAgentRepository(
        db, snapshot_cipher=profiles.cipher,
        legacy_profile=lambda tenant, spec, selected: profiles.legacy_profile(tenant, spec, initial_models, selected),
    )
    service = PersistentAgentService(employees, TemplateStore(root / "templates"),
                                     models=provider, resources=library.catalog, windows=WindowBackendStore(db))
    if settings.max_chief < 1:
        raise ValueError("AIDC_MAX_CHIEF_RUNNING must be positive")

    def employee_limit(tenant, employee):
        view = service.get_colleague(tenant, employee)
        return settings.max_chief if view.source_template_id == CHIEF else settings.max_per_employee

    manager = AgentManager.create_default(
        service, root, employee_limit=employee_limit,
        limits=SchedulerLimits(max_running=settings.max_running, max_running_per_agent=settings.max_per_employee),
        prepare_spec=partial(prepare_case_tools, ledger=ledger, library=library, service=service, actions=actions,
                             model_key=lambda tenant, ident: profiles.active_key(tenant, ident, initial_models)),
    )

    async def dispatch():
        while True:
            try:
                await pump_once(ledger, manager, control)
            except Exception as exc:
                log.warning("AIDC dispatch retry after %s", type(exc).__name__)
            await asyncio.sleep(0.5)

    async def page_on_call():
        while True:
            try:
                identities = members()
                actions.expire_pending()
                ledger.expire_handoffs(identities)
                duty.advance(identities)
                duty.queue_operator_questions(identities)
                await duty.send_one(identities, notification_routes(), inbox_only=lambda t: bool(
                    (template := initialization.policy(t)) and template["notification"]["mode"] == "inbox"))
            except Exception as exc:
                log.warning("Duty delivery check failed: %s", type(exc).__name__)
            await asyncio.sleep(1)

    async def observe_background_commands():
        while True:
            try:
                await actions.poll_background()
            except Exception as exc:
                log.warning("Background command check failed: %s", type(exc).__name__)
            await asyncio.sleep(1)

    async def execute_authorized_actions():
        while True:
            try:
                await automatic.flush()
            except Exception as exc:
                log.warning("Automatic action check failed: %s", type(exc).__name__)
            await asyncio.sleep(1)

    async def synchronize_tickets():
        while True:
            try:
                await tickets.flush()
            except Exception as exc:
                log.warning("External ticket delivery check failed: %s", type(exc).__name__)
            await asyncio.sleep(1)

    async def monitor_connectors():
        while True:
            try:
                await connector_health.tick({p["tenant"] for p in members()})
            except Exception as exc:
                log.warning("MCP health check failed: %s", type(exc).__name__)
            await asyncio.sleep(30)

    @asynccontextmanager
    async def life(app):
        with (root / "dispatcher.lock").open("a") as lock:
            fcntl.flock(lock,fcntl.LOCK_EX | fcntl.LOCK_NB)
            actions.recover()
            duty.recover()
            await manager.start()
            try:
                for tenant in {person["tenant"] for person in members()}:
                    recovered = await manager.recover(tenant, channels=frozenset({"web"}), resume_interrupted=False)
                    await asyncio.to_thread(ledger.recovered_deliveries, tenant, recovered)
            except BaseException:
                await manager.aclose()
                raise
            job = asyncio.create_task(dispatch())
            pager = asyncio.create_task(page_on_call())
            monitor=asyncio.create_task(monitor_connectors())
            ticket_task=asyncio.create_task(synchronize_tickets())
            policy_task=asyncio.create_task(execute_authorized_actions())
            background_task=asyncio.create_task(observe_background_commands())
            try:
                yield
            finally:
                job.cancel()
                pager.cancel()
                monitor.cancel()
                ticket_task.cancel()
                policy_task.cancel()
                background_task.cancel()
                await asyncio.gather(job,pager,monitor,ticket_task,policy_task,background_task,return_exceptions=True)
                try:
                    # Let admitted employees finish. Replies queued for HyperAgent survive restart.
                    deadline = asyncio.get_running_loop().time() + float(os.getenv("AIDC_DRAIN_SECONDS", "60"))
                    while await pump_once(ledger, manager, control, admit=False):
                        if asyncio.get_running_loop().time() >= deadline:
                            log.warning("Shutdown drain expired with employees still running")
                            break
                        await asyncio.sleep(0.25)
                finally:
                    await manager.aclose()

    app = FastAPI(title="AIDC Swarm", lifespan=life, docs_url=None, redoc_url=None)

    @app.middleware("http")
    async def no_api_cache(request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        return JSONResponse(status_code=422,content={"detail":"Invalid request fields",
                            "fields":[list(e["loc"]) for e in exc.errors()]})

    app.mount("/assets", StaticFiles(directory=Path(__file__).with_name("assets")), name="aidc-assets")

    @app.get("/")
    def home():
        return FileResponse(Path(__file__).with_name("index.html"))

    if os.getenv("AIDC_REVIEW_LOGIN_PREFILL") == "1":
        @app.get("/api/local-demo/login-prefill")
        def review_login_prefill(request: Request):
            host = request.headers.get("host")
            if (request.client is None or request.client.host not in {"127.0.0.1", "::1"}
                    or host not in {"127.0.0.1:18872", "localhost:18872", "[::1]:18872"}
                    or request.headers.get("sec-fetch-site") != "same-origin"
                    or request.headers.get("origin") not in {None, "http://" + host}):
                raise HTTPException(404)
            admin = next((p for p in members() if p["tenant"] == "review"
                          and p["id"] == "admin" and p["role"] == "admin"), None)
            if not admin:
                raise HTTPException(404)
            return {"credential": admin["token"]}

    @app.get("/api/me")
    def me(person=Depends(principal)):
        return {"member":person["id"],"tenant":person["tenant"],"role":person["role"],"grants":person.get("grants",[])}

    def gateway_scope(request, person):
        bot = request.headers.get("X-AIDC-Bot")
        if not bot:
            return None
        if len(bot) != 64 or any(c not in "0123456789abcdef" for c in bot):
            raise HTTPException(422, "无效的网关机器人标识")
        return ledger.key(person["id"], bot)

    def experience_selection(tenant, agent):
        definition = employees.get(tenant, agent)
        if not definition or definition.hidden:
            raise HTTPException(404)
        published = definition.published_settings
        refs = list(published.capabilities.skills + published.capabilities.knowledge) if published else []
        pending = service.read_settings(tenant, agent)
        normalized = replace(pending, capabilities=replace(pending.capabilities,
            skills=published.capabilities.skills, knowledge=published.capabilities.knowledge)) if published else None
        return {"version": definition.current_version, "revision": definition.revision, "refs": refs,
                "unpublished": definition.revision != definition.published_revision,
                "only_asset_draft": published is not None and normalized == published}

    def published_team(tenant):
        connected = {item.agent_id for item in employees.connections(tenant)}
        result = []
        for definition in employees.list(tenant):
            if definition.hidden or definition.agent_id in connected:
                continue
            published = definition.published_settings
            settings = published or definition.settings
            result.append({"id": definition.agent_id, "name": settings.name, "specialty": settings.description,
                           "version": definition.current_version, "revision": definition.revision,
                           "unpublished": definition.has_unpublished_changes, "enabled": definition.enabled,
                           "model": settings.capabilities.model, "chief": definition.source_template_id == CHIEF})
        return result


    def specialist(tenant, agent):
        current = next((w for w in published_team(tenant) if w["id"] == agent), None)
        if not current:
            raise HTTPException(404)
        if current["chief"]:
            raise HTTPException(409, "HyperAgent 是本站的总控入口")
        return current

    def worker_persona(specialty):
        return specialty + " 调查时先用 read_case_input 读取原始工单证据。只使用明确授权的现场工具。有已分配的经验可按摘要选读。需要命令时申请本案 ADX 沙箱操作；用交付工具把报告附到本案。缺少数据时说明缺口。"

    def case_rights(person, case_id):
        role = person["role"]
        if role not in {"admin", "edit", "view"}:
            raise HTTPException(403)
        membership = ledger.membership(person["tenant"], case_id, person["id"])
        if membership is None or (not membership["level"] and role != "admin"):
            raise HTTPException(404)
        editable = role == "admin" or (role == "edit" and membership["level"] in {"owner", "edit"})
        owner = editable and membership["owner"] == person["id"]
        return {"member": person["id"], "owner": membership["owner"], "edit": editable, "manage": owner,
                "awaiting_member": membership["awaiting_member"], "offer_seq": membership["offer_seq"],
                "can_accept_handoff": role in {"admin", "edit"} and membership["awaiting_member"] == person["id"],
                "claim": editable and membership["owner"] is None,
                "takeover": role == "admin" or owner,
                "approve": editable and "approve" in person.get("grants", [])}

    def case_access(person, case_id, *, edit=False):
        rights = case_rights(person, case_id)
        if edit and not rights["edit"]:
            raise HTTPException(403)
        return person["tenant"]

    def intake(t, origin, body, owner, *, alert_snapshot=None, parent=None, severity="unspecified", transaction=None):
        active = [w for w in published_team(t) if w["enabled"] and w["version"]]
        chief = next((w for w in active if w["chief"]), None)
        if not chief:
            raise HTTPException(409, "总控员工没有已发布的模型配置")
        roster = {w["id"]: {"name": w["name"], "specialty": w["specialty"], "version": w["version"]}
                  for w in active if not w["chief"]}
        try:
            return {"id":ledger.open(t, origin, body.key, body.text, chief["id"], roster, owner,
                                     chief["version"], alert_snapshot=alert_snapshot, parent=parent, transaction=transaction,
                                     on_open=(lambda db,c: duty.opened(db,t,c,severity,members())) if origin=="alert" else None)}
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc

    def reviewers(t, case):
        return [m["id"] for m in members() if m["tenant"]==t and "approve" in m.get("grants",[])
                and (m["role"]=="admin" or (m["role"]=="edit" and ledger.level(t,case,m["id"]) in ("owner","edit")))]

    ticket_routes.register(app, tickets=tickets, ledger=ledger, intake=intake, roles=roles, principal=principal, case_access=case_access, members=members)
    station = initialization.StationInitialization(profiles=profiles, selection=selection, service=service, library=library,
        duty=duty, members=members, worker_persona=worker_persona, health=connector_health)
    initialization_routes.register(app, admission=admission, station=station, principal=principal, roles=roles)
    pack_routes.register(app, intake=intake, ledger=ledger, library=library, members=members, principal=principal, roles=roles,
                         selection=selection, service=service, worker_persona=worker_persona, signer=profiles.cipher)
    on_call_routes.register(app, duty=duty, members=members, principal=principal, roles=roles)
    channels_routes.register(app, channels=channels, duty=duty, gateway_scope=gateway_scope, im_setup=im_setup, members=members, principal=principal, roles=roles)
    site_routes.register(app, channels=channels, connector_health=connector_health, control=control, members=members, principal=principal, profiles=profiles, roles=roles, service=service)
    experience_routes.register(app, case_access=case_access, experience_selection=experience_selection, ledger=ledger, library=library, principal=principal, roles=roles, service=service)
    market_routes.register(app, library=library, roles=roles, principal=principal, employees=employees)
    employees_routes.register(app, library=library, profiles=profiles, published_team=published_team, roles=roles, selection=selection, service=service, specialist=specialist, worker_persona=worker_persona)
    intake_routes.register(app, admission=admission, case_access=case_access, intake=intake, ledger=ledger, members=members, principal=principal, roles=roles)
    cases_routes.register(app, case_access=case_access, ledger=ledger, principal=principal, roles=roles, members=members)
    evidence_routes.register(app, case_access=case_access, ledger=ledger, principal=principal)
    ownership_routes.register(app, actions=actions, case_access=case_access, case_rights=case_rights, ledger=ledger, members=members, principal=principal, roles=roles)
    executions = executions_routes.register(app, case_access=case_access, db=db, employees=employees, ledger=ledger, library=library, principal=principal, service=service)
    replay_routes.register(app, case_access=case_access, ledger=ledger, library=library, profiles=profiles,
                           principal=principal, executions=executions)
    actions_routes.register(app, actions=actions, case_access=case_access, executions=executions, ledger=ledger, principal=principal, reviewers=reviewers)
    return app
