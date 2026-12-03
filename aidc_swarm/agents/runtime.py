"""Bridge the AIDC delivery journal to the upstream persistent employee runtime."""
from __future__ import annotations

import asyncio
from dataclasses import replace
from pathlib import Path

from openjiuwen.core.foundation.tool import Tool, ToolCard
from openjiuwen.harness.schema.deep_agent_spec import BuiltinToolSpec, register_tool_provider

from aidc_swarm.cases.cases import CaseLedger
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


async def prepare_case_tools(spec, context, record, *, ledger: CaseLedger):
    if record.access.policy_revision != POLICY or record.access.principal_ref != ACTOR:
        return spec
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
            matched = list(available(ledger,name,config,record.agent_id,case,signatures))
            if matched:
                bindings[name] = matched
        if bindings:
            context.extras["aidc.mcp.bindings"] = bindings
            tools.append(BuiltinToolSpec(type="aidc.mcp.read"))
    scope_instruction = (
        "当前为 AIDC 同案运行。只用本案的派工、原始输入、已绑定的 Skill、知识和 MCP 工具。"
        "请直接在本次回复中交付结果，不运行 bash，不搜索其他群或任务。没有实测数据时说明缺口。"
    )
    spec = spec.model_copy(update={"tools":tools, "system_prompt":(spec.system_prompt or "") + "\n" + scope_instruction})
    context.execution = replace(context.execution, config_fingerprint=spec.fingerprint())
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
