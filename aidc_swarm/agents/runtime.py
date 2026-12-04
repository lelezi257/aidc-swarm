"""Bridge the AIDC delivery journal to the upstream persistent employee runtime."""
from __future__ import annotations

import asyncio
import os
import time
from dataclasses import replace

from openjiuwen.core.foundation.tool import Tool, ToolCard
from openjiuwen.harness.schema.deep_agent_spec import BuiltinToolSpec, RailSpec, register_tool_provider

from aidc_swarm.agents.case_tools import sandbox_options, site_action_options
from aidc_swarm.cases.cases import CaseLedger
from aidc_swarm.host.spec_provider import model_identity_prompt
from aidc_swarm.site.site_scope import signature
from aidc_swarm.site.connectors import available, collect, configured
from aidc_swarm.host.execution_models import AccessSnapshot, ConversationRef

PROVIDER = "aidc.case.delegate"
POLICY = "aidc-case-host-v1"
ACTOR = "aidc-case-dispatcher"


class DelegateTask(Tool):
    def __init__(self, ledger: CaseLedger, execution):
        super().__init__(ToolCard(
            id="aidc-delegate", name="delegate_task",
            description="Delegate one evidence question to a worker from this case's published roster. "
                        "Return value is a delivery receipt. The worker will reply in a later turn.",
            input_params={"type": "object", "properties": {
                "worker": {"type": "string"}, "question": {"type": "string"}},
                "required": ["worker", "question"], "additionalProperties": False},
        ))
        self.ledger = ledger
        self.execution = execution

    async def invoke(self, inputs, **kwargs):
        try:
            key = await asyncio.to_thread(self.ledger.delegate, self.execution.namespace_id,
                                          self.execution.request_id, self.execution.agent_id,
                                          inputs["worker"], inputs["question"])
            return {"delivery_id": key, "status": "queued"}
        except (KeyError, ValueError, PermissionError) as exc:
            return {"error": str(exc)}

    async def stream(self, inputs, **kwargs):
        yield await self.invoke(inputs, **kwargs)


class AskOperator(Tool):
    def __init__(self, ledger: CaseLedger, execution):
        super().__init__(ToolCard(
            id="aidc-ask-operator", name="ask_case_operator",
            description="Ask one specific question if investigation cannot continue without the on-call operator. "
                        "Provide an existing case evidence receipt when it supports the question. "
                        "This is an information request and cannot grant approval, widen the case or run a command.",
            input_params={"type": "object", "properties": {
                "question": {"type": "string", "maxLength": 1200},
                "receipt": {"type": "integer", "minimum": 1}},
                "required": ["question"], "additionalProperties": False},
        ))
        self.ledger = ledger
        self.execution = execution

    async def invoke(self, inputs, **kwargs):
        try:
            seq = await asyncio.to_thread(self.ledger.ask_operator, self.execution.namespace_id,
                                          self.execution.request_id, self.execution.agent_id,
                                          inputs["question"], inputs.get("receipt"))
            return {"attention_seq": seq, "status": "waiting_for_operator"}
        except (KeyError, ValueError, PermissionError) as exc:
            return {"error": str(exc)}

    async def stream(self, inputs, **kwargs):
        yield await self.invoke(inputs, **kwargs)


class ReadCaseInput(Tool):
    def __init__(self, ledger, execution, *, followup=False):
        description = "Read the original incident, or its archived verification and shared receipt if it is closed."
        properties = {}
        if followup:
            description += " For a question about one evidence receipt, use its exact receipt_seq to read its shared fields."
            properties["receipt_seq"] = {"type": "integer", "minimum": 1}
        super().__init__(ToolCard(id="aidc-input", name="read_case_input", description=description + " Read-only.",
            input_params={"type": "object", "properties": properties, "additionalProperties": False}))
        self.ledger = ledger
        self.execution = execution
        self.followup = followup

    async def invoke(self, inputs, **kwargs):
        execution = self.execution
        seq = (inputs or {}).get("receipt_seq")
        if seq is not None:
            if not self.followup or type(seq) is not int or not 0 < seq <= 2**63 - 1:
                raise PermissionError("Invalid receipt reference for this delivery")
            return await asyncio.to_thread(self.ledger.read_shared_receipt, execution.namespace_id,
                                          execution.request_id, execution.agent_id, seq)
        intake = await asyncio.to_thread(self.ledger.read_intake, execution.namespace_id,
                                         execution.request_id, execution.agent_id)
        intake.pop("matched_site", None)
        return intake

    async def stream(self, inputs, **kwargs):
        yield await self.invoke(inputs, **kwargs)


class ReadSiteEvidence(Tool):
    def __init__(self, ledger, execution, bindings):
        super().__init__(ToolCard(id="aidc-mcp-read",name="read_site_evidence",
            description="Fetch current site evidence through the listed authorised MCP operations: "+str({k: list(v) for k, v in bindings.items()}),
            input_params={"type":"object","properties":{"server":{"type":"string","enum":list(bindings)},"binding":{"type":"string","enum":sorted({k for v in bindings.values() for k in v})}},
                          "required":["server","binding"],"additionalProperties":False}))
        self.ledger=ledger
        self.execution=execution
        self.bindings=bindings

    async def invoke(self,inputs,**kwargs):
        try:
            if inputs["binding"] not in self.bindings.get(inputs["server"], ()):
                raise KeyError("Outside the offered bindings")
            result = await collect(self.ledger,self.execution,inputs["server"],inputs["binding"],
                                   expected_signature=self.bindings[inputs["server"]][inputs["binding"]])
            return {"receipt_seq": result.pop("receipt_seq"), **result}
        except KeyError:
            return {"status":"invalid choice","available":self.bindings}
        except Exception as exc:
            return {"status":"failed","error":type(exc).__name__}

    async def stream(self,inputs,**kwargs):
        yield await self.invoke(inputs,**kwargs)


def site_evidence_tool(params,context):
    return ReadSiteEvidence(context.extras[PROVIDER],context.execution,context.extras["aidc.mcp.bindings"])


register_tool_provider("aidc.mcp.read",site_evidence_tool)


def build_input(params, context):
    if params or PROVIDER not in context.extras:
        raise PermissionError("No incident runtime binding")
    return ReadCaseInput(context.extras[PROVIDER], context.execution,
                         followup=bool(context.extras.get("aidc.case.receipt_followup")))


register_tool_provider("aidc.case.input", build_input)


def build_delegate(params, context):
    if params or PROVIDER not in context.extras:
        raise PermissionError("No incident runtime binding")
    return DelegateTask(context.extras[PROVIDER], context.execution)


register_tool_provider(PROVIDER, build_delegate)


def build_ask_operator(params, context):
    if params or PROVIDER not in context.extras:
        raise PermissionError("No incident runtime binding")
    return AskOperator(context.extras[PROVIDER], context.execution)


register_tool_provider("aidc.case.ask_operator", build_ask_operator)


async def prepare_case_tools(spec, context, record, *, ledger: CaseLedger, library, service, actions, model_key=None):
    if record.access.policy_revision != POLICY or record.access.principal_ref != ACTOR:
        raise PermissionError("Case dispatcher identity required")
    chief = await asyncio.to_thread(ledger.bind_execution, record.namespace_id,
                                    record.request_input.source.message_id, record.agent_id,
                                    record.request_id, record.config_version)
    context.extras[PROVIDER] = ledger
    intake = await asyncio.to_thread(ledger.read_intake, record.namespace_id, record.request_id, record.agent_id)
    case = intake["case"]
    snapshot = service.snapshot(record.namespace_id, record.agent_id, record.config_version)
    issued = {}
    read_only_followup = intake["delivery_kind"] == "assignment_followup" or (
        intake["delivery_kind"] == "command_result" and intake["assignment"] is not None)
    if chief and intake["delivery_kind"] == "followup":
        context.extras["aidc.case.receipt_followup"] = True
        issued["aidc.case.input"] = "read_case_input"
    if "archive" in intake:
        issued["aidc.case.input"] = "read_case_input"
    else:
        if chief:
            issued[PROVIDER] = "delegate_task"
        else:
            issued["aidc.case.input"] = "read_case_input"
            if not read_only_followup:
                issued["aidc.case.attachment"] = "deliver_case_attachment"
            if intake["delivery_kind"] in {"delegation", "assignment_followup"}:
                issued["aidc.case.ask_operator"] = "ask_case_operator"
            signatures = ledger.site_signatures(record.namespace_id, case)
            bindings = {name: {key: signature(name, config, "reads", entry) for key, entry in entries.items()}
                        for name, config in configured(record.namespace_id).items()
                        if (entries := available(ledger, name, config, record.agent_id, case, signatures))}
            if bindings:
                context.extras["aidc.mcp.bindings"] = bindings
                issued["aidc.mcp.read"] = "read_site_evidence"
        office = service.workspaces.path(record.namespace_id, record.agent_id)
        catalog = library.candidates(record.namespace_id, snapshot, office)
        eligible = library.eligibility(catalog["documents"], intake["matched_site"],
                                       context.extras.get("aidc.mcp.bindings", {}))
        if eligible:
            ledger.record_experience_offer(record.namespace_id, record.request_id, record.agent_id, eligible)
        documents = {d["ref"]: {key: d[key] for key in ("kind", "name", "title", "summary", "scope", "tags")}
                     for d in eligible if d["eligible"]}
        if documents:
            context.extras["aidc.documents"] = (documents, library, ledger)
            issued["aidc.case.experience"] = "read_case_experience"
            issued["aidc.case.search_experience"] = "search_case_experience"
        procedures = {} if read_only_followup else site_action_options(actions, record.namespace_id, case, record.agent_id)
        if procedures:
            context.extras["aidc.site.actions"] = (ledger, actions, procedures)
            issued["aidc.site.action"] = "request_site_action"
        commands = {} if read_only_followup else sandbox_options(actions, record.namespace_id, case, record.agent_id)
        if commands:
            context.extras["aidc.sandbox"] = (ledger, actions, commands)
            issued["aidc.case.sandbox"] = "request_sandbox_command"

    features = frozenset({"construction"})
    persona = (spec.system_prompt or "").partition("<!-- jiuwenmate-host-guidance -->")[0].rstrip()
    if read_only_followup:
        persona += ("\nThis message follows your existing assignment. Continue read-only within the original "
                    "case scope. If asked to widen the case or change production, report the request to "
                    "HyperAgent to decide. The message does not confer new permissions.")
    # Site policy can restrict case tools. The case allowlist always denies other names.
    policy = spec.permissions or {}
    tool_rules = policy.get("tools", {})
    default = policy.get("defaults", {}).get("*")
    permissions = {
        "enabled": True, "mode": "manual",
        "schema": "tiered_policy",
        "defaults": {"*": "deny"},
        "tools": {name: tool_rules.get(name, "deny" if default == "deny" else "allow")
                  for name in issued.values()},
    }
    spec = spec.model_copy(update={
        "permissions": permissions, "permission_profile": "default",
        "tools": [BuiltinToolSpec(type=name) for name in issued],
        "rails": [RailSpec(type="aidc.case.boundary", params={"names": sorted(issued.values())})],
        "enabled_features": features, "enable_sys_operation": False, "sys_operation": None,
        "skills": None, "mcps": None, "workspace": None, "enable_skill_discovery": False,
        "system_prompt": persona + model_identity_prompt(spec.model) +
                         "\n只使用本轮提供的案件工具。需要命令时，申请本案绑定的 ADX 沙箱操作。"
                         "总结时引用证据工具返回的 receipt_seq，区分观察事实、推断和仍缺的数据。"
                         "建议处置前核对站点前提和已有回执；若它们不足以支持实际效果，保留缺口并继续取证。",
    })
    if hasattr(context, "ports"):
        context.ports = replace(context.ports, group_chat=None, workspace_access=None, workspace_write_access=None)
        context.system_prompt_addendum = None
    if model_key is not None and snapshot.model_profile is not None:
        key = await asyncio.to_thread(model_key, record.namespace_id, snapshot.model_profile)
        client = spec.model.model_client_config.model_copy(update={"api_key": key})
        spec = spec.model_copy(update={"model": spec.model.model_copy(update={"model_client_config": client})})
    context.execution = replace(context.execution, config_fingerprint=spec.fingerprint(), capability_snapshot=features)
    return spec


async def pump_once(ledger: CaseLedger, manager, control, *, admit: bool = True) -> int:
    scopes = frozenset({"direct_message", "workspace_read"})
    access = AccessSnapshot(principal_ref=ACTOR, startup_scope=scopes, source_scope=scopes, policy_revision=POLICY)
    running = 0
    for row in await asyncio.to_thread(control.ready, admit=admit):
        try:
            if row["request_id"] is None:
                text = await asyncio.to_thread(ledger.dispatch_text,row)
                view = await manager.submit_direct_message(
                    row["tenant"], row["agent"], ConversationRef.web(row["conversation"]),
                    message_id=row["id"], text=text, access=access, sender_name="AIDC Swarm",
                    config_version=row["pinned_version"],
                )
                await asyncio.to_thread(ledger.accepted, row["id"], view.state.record.request_id)
            else:
                view = await manager.request_view(row["tenant"], row["request_id"])
            if view.state.outcome == "paused" and view.approval:
                if view.approval.get("status") in ("approved", "rejected", "expired"):
                    # The durable decision belongs to the host's continuation worker.
                    running += 1
                    continue
                # The case UI approves site proposals. Core policy asks cannot grant case capabilities.
                await manager.decide_permission_approval(view.approval["approval_id"],
                    decision="reject", access=access, channel="web", target_id=row["conversation"])
                denied = [call.get("tool_name", "") for call in view.approval.get("intercepted", [])]
                await asyncio.to_thread(ledger.host_denial, row["id"], view.approval["approval_id"], denied)
                running += 1
            elif view.state.status == "ended" and not view.running:
                if view.state.outcome == "paused" and view.recovery and view.recovery.decision == "closed_for_case_retry" and (
                    await asyncio.to_thread(ledger.restart_after_crash, row["id"], view.recovery)
                ):
                    continue
                if view.state.outcome == "scope_changed":
                    if view.approval:
                        running += 1
                        continue
                    if await asyncio.to_thread(ledger.retry_after_scope_change, row["id"]):
                        continue
                await asyncio.to_thread(ledger.ended, row["id"], view.state.outcome or "unknown", list(view.replies))
            else:
                timeout = float(os.getenv("AIDC_CASE_TURN_SECONDS", "300"))
                if view.state.status == "dispatched" and time.time() - view.state.updated_at.timestamp() >= timeout:
                    # Stop only this original host request. The operator can retry the recorded investigation.
                    await manager.control_request(row["tenant"], view.state.record.request_id, reason="stop", access=access)
                running += 1
        except Exception as exc:
            running += 1
            await asyncio.to_thread(ledger.delivery_error, row, type(exc).__name__)
    return running
