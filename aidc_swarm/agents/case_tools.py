"""Tools issued to one active case delivery. No tool accepts a host path or case ID."""
from __future__ import annotations

import asyncio
import re

from openjiuwen.core.foundation.tool import Tool, ToolCard
from openjiuwen.harness.rails.base import DeepAgentRail
from openjiuwen.harness.schema.deep_agent_spec import register_rail_provider, register_tool_provider


class CaseToolBoundary(DeepAgentRail):
    """Persistent Core can register additional built-ins after the host assembles its Spec."""

    def __init__(self, names: list[str]):
        super().__init__()
        self.names = frozenset(names)

    async def before_invoke(self, ctx):
        manager = ctx.agent.ability_manager
        for card in manager.list():
            if card.name not in self.names:
                manager.remove_ability(card.name)


register_rail_provider("aidc.case.boundary", lambda params, ctx: CaseToolBoundary(params["names"]))


class DeliveryTool(Tool):
    def __init__(self, name, description, properties, run, *, required=None):
        super().__init__(ToolCard(id=name, name=name, description=description, input_params={
            "type": "object", "properties": properties, "required": list(properties) if required is None else required, "additionalProperties": False}))
        self.run = run

    async def invoke(self, inputs, **kwargs):
        return await asyncio.to_thread(self.run, **inputs)

    async def stream(self, inputs, **kwargs):
        yield await self.invoke(inputs)


def experience(params, context):
    documents, library, ledger = context.extras["aidc.documents"]
    execution = context.execution

    def read(ref, attachment=None):
        intake = ledger.read_intake(execution.namespace_id, execution.request_id, execution.agent_id)
        if "archive" in intake or ref not in documents:
            raise PermissionError("Experience is outside this delivery")
        return library.document(execution.namespace_id, ref, attachment=attachment)

    description = "Read one assigned Skill or knowledge document by version. Reference files are read as text. "
    ref_arg = {"type": "string"}
    if len(documents) <= 12:
        description += str(documents)
        ref_arg["enum"] = sorted(documents)
    else:
        description += "Use search_case_experience to obtain matching version references before reading."
    return DeliveryTool("read_case_experience", description,
                        {"ref": ref_arg, "attachment": {"type": "string", "description": "An exact file name listed by this document"}},
                        read, required=["ref"])


def search_experience(params, context):
    documents, _, ledger = context.extras["aidc.documents"]
    execution = context.execution

    def search(query, kind=None):
        intake = ledger.read_intake(execution.namespace_id, execution.request_id, execution.agent_id)
        if "archive" in intake:
            raise PermissionError("Experience is outside this delivery")
        if not query.strip() or len(query) > 300:
            raise ValueError("Provide a short query")
        terms = re.findall(r"[a-z0-9]+|[\u3400-\u9fff]+", query.casefold())
        tokens = {piece for term in terms for piece in ([term] + [term[i:i+2] for i in range(len(term)-1)]
                  if re.search(r"[\u3400-\u9fff]", term) else [term])}
        ranked = []
        for ref, doc in documents.items():
            if kind and doc["kind"] != kind:
                continue
            label = " ".join([doc["name"], doc["title"], *doc["tags"]]).casefold()
            description = (doc["summary"] + " " + doc["scope"]).casefold()
            score = sum(3 * (word in label) + (word in description) for word in tokens)
            if score:
                ranked.append((score, ref, doc))
        ranked.sort(key=lambda row: (-row[0], row[1]))
        return [{"ref": ref, **doc} for _, ref, doc in ranked[:8]]

    return DeliveryTool("search_case_experience", "Find assigned Skills or knowledge by symptom, task, or scope. "
                        "Returns up to eight version references and summaries, not body text.",
                        {"query": {"type": "string", "maxLength": 300},
                         "kind": {"type": "string", "enum": ["skill", "memory"]}}, search, required=["query"])


def attachment(params, context):
    ledger = context.extras["aidc.case.delegate"]
    def deliver(name, markdown=None, content_base64=None):
        return ledger.deliver_attachment(context.execution, name, markdown, content_base64)
    return DeliveryTool("deliver_case_attachment", "Deliver a case-member attachment. Provide a filename and exactly one of "
                        "markdown (.md) or content_base64 (file bytes).",
                        {"name": {"type": "string"}, "markdown": {"type": "string"},
                         "content_base64": {"type": "string"}}, deliver, required=["name"])


def site_action_options(actions, tenant, case, employee):
    offered = {}
    for option in actions.options(tenant, case):
        if not option["executable"]:
            continue
        server, binding = option["server"], option["binding"]
        config, entry, digest = actions.binding(tenant, case, server, binding)
        if (config.get("provider_kind") != "adx" and entry.get("method") != "command_run"
                and entry.get("agent_proposable") is True
                and employee in entry.get("employees", []) and entry.get("acknowledgement")
                and entry.get("verification", {}).get("checks")):
            policy = entry.get("decision", {})
            description = {k: v for k, v in {"description": entry["description"], "scope": entry["scope"],
                "basis": policy.get("basis"), "prerequisite": policy.get("prerequisite")}.items() if v}
            offered.setdefault(server, {})[binding] = (digest, description)
    return offered


def site_action(params, context):
    ledger, actions, offered = context.extras["aidc.site.actions"]
    execution = context.execution

    def propose(server, binding, evidence):
        tenant = execution.namespace_id
        intake = ledger.read_intake(tenant, execution.request_id, execution.agent_id)
        if "archive" in intake or binding not in offered.get(server, {}):
            raise PermissionError("Site action is outside this delivery")
        if not isinstance(evidence, str) or not evidence.strip() or len(evidence) > 2000:
            raise ValueError("Summarize the current evidence supporting this proposal")
        return {"proposal": actions.propose(tenant, intake["case"], execution.agent_id, server, binding,
                                            evidence, expected_digest=offered[server][binding][0],
                                            request_id=execution.request_id),
                "approval_required": True}

    descriptions = {server: {key: desc for key, (_, desc) in entries.items()}
                    for server, entries in offered.items()}
    return DeliveryTool("request_site_action",
                        "Propose a published site procedure based on current evidence. The operator approves "
                        "or a matching site policy authorizes execution separately. Call this tool only when "
                        "your current evidence meets the published prerequisites. A textual recommendation "
                        "does not submit an approval request. Available procedures: " + str(descriptions),
                        {"server": {"type": "string", "enum": sorted(offered)},
                         "binding": {"type": "string", "enum": sorted({key for entries in offered.values() for key in entries})},
                         "evidence": {"type": "string", "maxLength": 2000}}, propose)


def sandbox_options(actions, tenant, case, employee):
    options = {}
    for option in actions.options(tenant, case):
        if not option["executable"]:
            continue
        server, binding = option["server"], option["binding"]
        config, entry, digest = actions.binding(tenant, case, server, binding)
        args = entry.get("arguments", {})
        if (config.get("provider_kind") == "adx" and entry["method"] == "command_run" and employee in entry.get("employees", [])
                and args.get("environment_id") and args["environment_id"] == entry["scope"]
                and (args.get("command") or (entry.get("command_mode") == "proposed"
                                             and entry.get("verification", {}).get("expected_path")))
                and entry.get("action_id_argument") == "command_id"):
            options.setdefault(server, {})[binding] = (digest, entry.get("command_mode") == "proposed")
    return options


def sandbox(params, context):
    ledger, actions, offered = context.extras["aidc.sandbox"]
    execution = context.execution

    def propose(server, binding, command=None, expected=None, reassessment=""):
        tenant = execution.namespace_id
        intake = ledger.read_intake(tenant, execution.request_id, execution.agent_id)
        if "archive" in intake or binding not in offered.get(server, {}):
            raise PermissionError("Sandbox operation outside this delivery")
        return {"proposal": actions.propose(tenant, intake["case"], execution.agent_id, server, binding, reassessment,
                                            expected_digest=offered[server][binding][0], command=command, expected=expected,
                                            request_id=execution.request_id), "approval_required": True}

    choices = {s: {b: ("supply command" if mode else "fixed command") for b, (_, mode) in v.items()}
               for s, v in offered.items()}
    properties = {"server": {"type": "string", "enum": sorted(offered)},
                  "binding": {"type": "string", "enum": sorted({b for v in offered.values() for b in v})}}
    properties["reassessment"] = {"type": "string", "description": "Fresh evidence when a prior proposal was rejected or expired."}
    if any(mode for v in offered.values() for _, mode in v.values()):
        properties["command"] = {"type": "string", "description": "Exact one-line sandbox command for operator review."}
        properties["expected"] = {"type": "string", "maxLength": 500,
                                  "description": "Expected value at the approved independent verification binding."}
    return DeliveryTool("request_sandbox_command", "Request an ADX command inside the assigned "
                        "sandbox. A site approver must authorize execution. Choices: "
                        + str(choices), properties, propose, required=["server", "binding"])


register_tool_provider("aidc.case.experience", experience)
register_tool_provider("aidc.case.search_experience", search_experience)
register_tool_provider("aidc.case.attachment", attachment)
register_tool_provider("aidc.case.sandbox", sandbox)

register_tool_provider("aidc.site.action", site_action)
