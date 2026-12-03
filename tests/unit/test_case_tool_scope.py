import asyncio
from types import SimpleNamespace

import pytest

from aidc_swarm.actions.actions import Actions
from aidc_swarm.agents.case_tools import sandbox_options
from aidc_swarm.cases.cases import CaseLedger
from aidc_swarm.site.connectors import allowed


def test_sandbox_command_scope_and_approval_identity(tmp_path, monkeypatch):
    ledger = CaseLedger(tmp_path / "ledger.db")
    case = ledger.open("west", "web", "test", "sample", "chief", {})
    actions = Actions(ledger)
    entry = {"id": "probe", "method": "command_run", "cases": [case], "scope": "sandbox-one",
             "description": "Scoped probe", "command_mode": "proposed", "employees": ["investigator"],
             "action_id_argument": "command_id", "arguments": {"environment_id": "sandbox-one"},
             "verification": {"expected_path": ["text"]}}
    cfg = {"provider_kind": "adx", "actions": [entry], "reads": [entry]}
    monkeypatch.setattr("aidc_swarm.actions.actions.configured", lambda tenant: {"site": cfg})
    assert not allowed("site", cfg, "investigator", case, set())
    assert not sandbox_options(actions, "west", case, "other")
    assert not sandbox_options(actions, "west", "other-case", "investigator")
    grant = sandbox_options(actions, "west", case, "investigator")["site"]["probe"][0]
    def propose(text):
        return actions.propose("west", case, "investigator", "site", "probe", expected_digest=grant, command=text, expected="test")
    first = propose("printf one")
    assert propose("printf one") == first
    with pytest.raises(ValueError, match="已有未处理"):
        propose("printf two")
    entry["employees"] = []
    with pytest.raises(PermissionError):
        propose("printf one")
    actions.edit(case, "approver", True)
    with pytest.raises(PermissionError):
        asyncio.run(actions.execute("west", case, "approver", first, lambda: None))
    assert not any(e["kind"] == "action.dispatching" for e in ledger.history("west", case))
    entry["employees"] = ["investigator"]
    cfg["provider_kind"] = "monitor"
    assert not sandbox_options(actions, "west", case, "investigator")
    cfg["provider_kind"] = "adx"
    entry.pop("command_mode")
    entry["arguments"]["command"] = "printf fixed"
    with pytest.raises(PermissionError):
        actions.propose("west", case, "investigator", "site", "probe", command="printf different")


def test_unbound_execution_cannot_fall_back_to_host_tools():
    from aidc_swarm.agents.runtime import prepare_case_tools
    record = SimpleNamespace(access=SimpleNamespace(policy_revision="unbound", principal_ref="outside"))
    with pytest.raises(PermissionError):
        asyncio.run(prepare_case_tools(None, None, record, ledger=None, library=None, service=None, actions=None))


def test_legacy_office_cannot_expand_published_knowledge(tmp_path):
    from aidc_swarm.agents.experience import ExperienceLibrary
    from aidc_swarm.host.resource_assembly import publication_digest

    library = ExperienceLibrary(tmp_path / "site")
    selected = library.publish("west", "memory", "selected", "first", "case1", "selected evidence")
    extra = library.publish("west", "memory", "extra", "second", "case2", "unassigned evidence")
    office = tmp_path / "office"
    draft = office / "draft"
    draft.mkdir(parents=True)
    (draft / selected).write_bytes(library.catalog.knowledge(selected).path.read_bytes())
    published = office / publication_digest(draft)
    draft.rename(published)
    snapshot = SimpleNamespace(knowledge_root=published.name, load_spec=lambda: SimpleNamespace(skills=[]))
    original = library.candidates("west", snapshot, office)
    assert [page["ref"] for page in original["documents"]] == [selected]
    (published / extra).write_bytes(library.catalog.knowledge(extra).path.read_bytes())
    assert library.candidates("west", snapshot, office) == {"documents": [], "knowledge_copy_available": False}


def test_site_actions_only_offer_explicit_grants(tmp_path, monkeypatch):
    from aidc_swarm.agents.case_tools import site_action_options

    ledger = CaseLedger(tmp_path / "ledger.db")
    case = ledger.open("west", "web", "test", "sample", "chief", {})
    entry = {"id": "restore", "method": "restore_workload", "cases": [case], "scope": "workload",
             "description": "Restore assigned workload", "employees": ["investigator"], "agent_proposable": True,
             "acknowledgement": [{"path": ["state"], "equals": "accepted"}],
             "verification": {"checks": [{"path": ["ok"], "equals": True}]}}
    config = {"actions": [entry], "reads": [entry]}
    monkeypatch.setattr("aidc_swarm.actions.actions.configured", lambda tenant: {"site": config})
    actions = Actions(ledger)

    assert "restore" in site_action_options(actions, "west", case, "investigator")["site"]
    assert not site_action_options(actions, "west", case, "verifier")
    assert not site_action_options(actions, "west", "other-case", "investigator")
    assert not allowed("site", config, "investigator", case, set())
    entry["agent_proposable"] = False
    assert not site_action_options(actions, "west", case, "investigator")


def test_site_roles_are_resolved_without_mutating_catalog():
    from aidc_swarm.site.provider_catalog import resolve_assignments

    action = {"employee_slots": ["operator"], "verification": {"employee_slots": ["verifier"]}}
    catalog = {"actions": [action]}
    with pytest.raises(ValueError):
        resolve_assignments(catalog, {"operator": "one", "verifier": "one"})
    with pytest.raises(ValueError):
        resolve_assignments(catalog, {"operator": "one"})
    resolved, = resolve_assignments(catalog, {"operator": "one", "verifier": "two"})["actions"]
    assert resolved == {"employees": ["one"], "verification": {"employees": ["two"]}}
    assert action["employee_slots"] == ["operator"]
