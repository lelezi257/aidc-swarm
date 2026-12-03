"""Bridge the AIDC delivery journal to the upstream persistent employee runtime."""
from __future__ import annotations

import asyncio
from dataclasses import replace

from openjiuwen.core.foundation.tool import Tool, ToolCard
from openjiuwen.harness.schema.deep_agent_spec import BuiltinToolSpec, RailSpec, register_tool_provider

from aidc_swarm.agents.case_tools import sandbox_options, site_action_options
from aidc_swarm.host.policy import shipped_rules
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


class ReadCaseInput(Tool):
    def __init__(self, ledger, execution):
        super().__init__(ToolCard(id="aidc-input", name="read_case_input",
            description="Read the original incident. For a closed case, read its archived verification and shared receipt. Read-only.",
            input_params={"type":"object","properties":{},"additionalProperties":False}))
        self.ledger = ledger
        self.execution = execution

    async def invoke(self, inputs, **kwargs):
        return await asyncio.to_thread(self.ledger.read_intake, self.execution.namespace_id,
                                      self.execution.request_id, self.execution.agent_id)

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
            return await collect(self.ledger,self.execution,inputs["server"],inputs["binding"],
                                 expected_signature=self.bindings[inputs["server"]][inputs["binding"]])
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
    return ReadCaseInput(context.extras[PROVIDER], context.execution)


register_tool_provider("aidc.case.input", build_input)


def build_delegate(params, context):
    if params or PROVIDER not in context.extras:
        raise PermissionError("No incident runtime binding")
    return DelegateTask(context.extras[PROVIDER], context.execution)


register_tool_provider(PROVIDER, build_delegate)


async def prepare_case_tools(spec, context, record, *, ledger: CaseLedger, library, service, actions):
    if record.access.policy_revision != POLICY or record.access.principal_ref != ACTOR:
        raise PermissionError("Case dispatcher identity required")
    chief = await asyncio.to_thread(ledger.bind_execution, record.namespace_id,
                                    record.request_input.source.message_id, record.agent_id,
                                    record.request_id, record.config_version)
    context.extras[PROVIDER] = ledger
    intake = await asyncio.to_thread(ledger.read_intake, record.namespace_id, record.request_id, record.agent_id)
    case = intake["case"]
    issued = {}
    if "archive" in intake:
        issued["aidc.case.input"] = "read_case_input"
    else:
        if chief:
            issued[PROVIDER] = "delegate_task"
        else:
            issued["aidc.case.input"] = "read_case_input"
            issued["aidc.case.attachment"] = "deliver_case_attachment"
            signatures = ledger.site_signatures(record.namespace_id, case)
            bindings = {name: {key: signature(name, config, "reads", entry) for key, entry in entries.items()}
                        for name, config in configured(record.namespace_id).items()
                        if (entries := available(ledger, name, config, record.agent_id, case, signatures))}
            if bindings:
                context.extras["aidc.mcp.bindings"] = bindings
                issued["aidc.mcp.read"] = "read_site_evidence"
        snapshot = service.snapshot(record.namespace_id, record.agent_id, record.config_version)
        office = service.workspaces.path(record.namespace_id, record.agent_id)
        catalog = library.candidates(record.namespace_id, snapshot, office)
        documents = {d["ref"]: (d["kind"], d["summary"]) for d in catalog["documents"]}
        if documents:
            context.extras["aidc.documents"] = (documents, library, ledger)
            issued["aidc.case.experience"] = "read_case_experience"
        procedures = site_action_options(actions, record.namespace_id, case, record.agent_id)
        if procedures:
            context.extras["aidc.site.actions"] = (ledger, actions, procedures)
            issued["aidc.site.action"] = "request_site_action"
        commands = sandbox_options(actions, record.namespace_id, case, record.agent_id)
        if commands:
            context.extras["aidc.sandbox"] = (ledger, actions, commands)
            issued["aidc.case.sandbox"] = "request_sandbox_command"

    features = frozenset({"construction"})
    persona = (spec.system_prompt or "").partition("<!-- jiuwenmate-host-guidance -->")[0].rstrip()
    # Map the shipped v1 defaults only. Site-specific confirmation and denial rules stay in force.
    permissions = spec.permissions
    if permissions and permissions.get("tools") == dict.fromkeys((
        "delegate_task", "read_case_input", "read_site_evidence", "read_file", "list_skill", "skill_tool", "skill_index"
    ), "allow") and permissions.get("defaults") == {"*": "ask"}:
        permissions = {**permissions, "tools": {**permissions["tools"], **dict.fromkeys((
            "read_case_experience", "deliver_case_attachment", "request_sandbox_command", "request_site_action"), "allow")}}
    previous_rules = shipped_rules(include_site_action=False)
    if permissions == previous_rules:
        permissions = shipped_rules()
    spec = spec.model_copy(update={
        "permissions": permissions,
        "tools": [BuiltinToolSpec(type=name) for name in issued],
        "rails": [RailSpec(type="aidc.case.boundary", params={"names": sorted(issued.values())})],
        "enabled_features": features, "enable_sys_operation": False, "sys_operation": None,
        "skills": None, "mcps": None, "workspace": None, "enable_skill_discovery": False,
        "system_prompt": persona + model_identity_prompt(spec.model) +
                         "\n只使用本轮提供的案件工具。需要命令时，申请本案绑定的 ADX 沙箱操作。",
    })
    if hasattr(context, "ports"):
        context.ports = replace(context.ports, group_chat=None, workspace_access=None, workspace_write_access=None)
        context.system_prompt_addendum = None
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
                intercepted = view.approval.get("intercepted", [])
                if intercepted and all(call.get("tool_name") == "bash" and not call.get("approval_ref")
                                       for call in intercepted):
                    # The case grants cover MCP and the assigned workspace. The dispatcher
                    # can decline a host shell request; it can never approve it on the user's behalf.
                    await manager.decide_permission_approval(view.approval["approval_id"],
                        decision="reject", access=access, channel="web", target_id=row["conversation"])
                    await asyncio.to_thread(ledger.host_denial, row["id"], view.approval["approval_id"])
                    running += 1
                else:
                    await asyncio.to_thread(ledger.waiting, row["id"], "awaiting_confirmation")
            elif view.state.status == "ended" and not view.running:
                await asyncio.to_thread(ledger.ended, row["id"], view.state.outcome or "unknown", list(view.replies))
            else:
                running += 1
        except Exception as exc:
            running += 1
            await asyncio.to_thread(ledger.delivery_error, row, type(exc).__name__)
    return running
