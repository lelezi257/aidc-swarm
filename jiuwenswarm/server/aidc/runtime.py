"""Bridge the AIDC delivery journal to the upstream persistent employee runtime."""
from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path

from openjiuwen.core.foundation.tool import Tool, ToolCard
from openjiuwen.harness.schema.deep_agent_spec import BuiltinToolSpec, register_tool_provider

from jiuwenswarm.server.aidc.cases import CaseLedger
from jiuwenswarm.server.aidc.connectors import allowed, collect, configured
from jiuwenswarm.server.jiuwenmate.execution_models import AccessSnapshot, ConversationRef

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
            description="Fetch current site evidence through the listed authorised MCP operations: "+str(bindings),
            input_params={"type":"object","properties":{"server":{"type":"string","enum":list(bindings)},"binding":{"type":"string","enum":sorted({k for v in bindings.values() for k in v})}},
                          "required":["server","binding"],"additionalProperties":False}))
        self.ledger=ledger
        self.execution=execution
        self.bindings=bindings

    async def invoke(self,inputs,**kwargs):
        try:
            return await collect(self.ledger,self.execution,inputs["server"],inputs["binding"])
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


async def prepare_case_tools(spec, context, record, host_db: Path):
    if record.access.policy_revision != POLICY or record.access.principal_ref != ACTOR:
        return spec
    ledger = CaseLedger(host_db.with_name("aidc.sqlite3"))
    chief = await asyncio.to_thread(ledger.bind_execution, record.namespace_id,
                                    record.request_input.source.message_id, record.agent_id,
                                    record.request_id, record.config_version)
    context.extras[PROVIDER] = ledger
    tools = [*(spec.tools or []), BuiltinToolSpec(type=PROVIDER if chief else "aidc.case.input")]
    intake = await asyncio.to_thread(ledger.read_intake, record.namespace_id, record.request_id, record.agent_id)
    if "archive" in intake:
        tools = [BuiltinToolSpec(type="aidc.case.input")]
    elif not chief:
        case = intake["case"]
        signatures = ledger.site_signatures(record.namespace_id, case)
        bindings = {}
        for name,config in configured(record.namespace_id).items():
            matched = list(allowed(name,config,record.agent_id,case,signatures))
            if matched:
                bindings[name] = matched
        if bindings:
            context.extras["aidc.mcp.bindings"] = bindings
            tools.append(BuiltinToolSpec(type="aidc.mcp.read"))
    spec = spec.model_copy(update={"tools":tools})
    context.execution = replace(context.execution, config_fingerprint=spec.fingerprint())
    return spec


async def pump_once(ledger: CaseLedger, manager, control) -> None:
    scopes = frozenset({"direct_message", "workspace_read"})
    access = AccessSnapshot(principal_ref=ACTOR, startup_scope=scopes, source_scope=scopes, policy_revision=POLICY)
    for row in await asyncio.to_thread(control.ready):
        try:
            if row["request_id"] is None:
                view = await manager.submit_direct_message(
                    row["tenant"], row["agent"], ConversationRef.web(row["conversation"]),
                    message_id=row["id"], text=row["text"], access=access, sender_name="AIDC Swarm",
                )
                await asyncio.to_thread(ledger.accepted, row["id"], view.state.record.request_id)
            else:
                view = await manager.request_view(row["tenant"], row["request_id"])
            if view.state.outcome == "paused" and view.approval:
                await asyncio.to_thread(ledger.waiting, row["id"], "awaiting_confirmation")
            elif view.state.status == "ended" and not view.running:
                await asyncio.to_thread(ledger.ended, row["id"], view.state.outcome or "unknown", list(view.replies))
        except Exception as exc:
            await asyncio.to_thread(ledger.delivery_error, row, type(exc).__name__)
