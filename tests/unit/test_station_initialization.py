import json

import pytest
from pydantic import ValidationError

from aidc_swarm.site import binding_rules, initialization, provider_catalog, starter_assets
from aidc_swarm.site.connector_health import summarize_tools, workspace_readings


def test_defaults_publish_portable_assets_without_credentials():
    value = initialization.defaults()
    value.model.api_key = type(value.model.api_key)("private")
    exported = initialization.template_dict(value)
    assert exported["model"]["api_key"] == ""
    assert "private" not in json.dumps(exported)
    assert set(value.assets) == set(starter_assets.documents())
    assert len(starter_assets.SKILLS) == 5
    assert len(starter_assets.MEMORY) == 4
    assert {row.name for row in value.connectors} == {"adx", "kubernetes", "prometheus", "loki", "grafana", "slurm"}
    assert not any(row.enabled for row in value.connectors)
    assert not value.ingress.enabled
    with pytest.raises(ValidationError):
        initialization.Connection(name="sample", url="http://127.0.0.1:8080/mcp?private=key")


def test_connection_revisions_are_idempotent_and_other_publications_are_retained(tmp_path, monkeypatch):
    monkeypatch.setenv("AIDC_DATA_DIR", str(tmp_path))
    root = tmp_path / "aidc"
    root.mkdir()
    binding_rules.initialize(root)
    path = binding_rules.database()
    config = {"transport": "streamable-http", "url": "http://127.0.0.1:12300/mcp"}
    provider_catalog.publish_pack(path, "demo", "old", "member", config, "legacy", {})
    provider_catalog.station_connection(path, "demo", "new", "member", config, {})
    provider_catalog.station_connection(path, "demo", "new", "member", config, {})
    assert provider_catalog.states(path, "demo")["new"]["revision"] == 1
    provider_catalog.station_connection(path, "demo", "new", "member", None, {})
    provider_catalog.station_connection(path, "demo", "old", "member", None, {})
    assert binding_rules.effective("demo") == {"old": config}
    new = {**config, "url": "http://127.0.0.1:12301/mcp"}
    provider_catalog.station_connection(path, "demo", "new", "member", new, {})
    assert binding_rules.effective("demo") == {"old": config, "new": new}


async def test_metadata_does_not_grant_or_trigger_reads():
    config = {"reads": [{"id": "unsafe", "method": "log", "workspace": {"kind": "observation", "fields": {}},
                         "after_action": {"binding": "approved"}}], "actions": [{"id": "mutation", "method": "write"}]}
    tools = {"log": {"annotations": {"readOnlyHint": True}}, "write": {"annotations": {"readOnlyHint": False}},
             "unbound": {"annotations": {"readOnlyHint": True}}}
    access = {tool["name"]: tool["access"] for tool in summarize_tools(config, tools)}
    assert access == {"log": "read", "unbound": "discovered", "write": "approval"}
    assert await workspace_readings(config, tools) == []


def test_write_publication_rejects_missing_or_cross_scope_receipt(tmp_path, monkeypatch):
    monkeypatch.setenv("AIDC_DATA_DIR", str(tmp_path))
    root = tmp_path / "aidc"
    root.mkdir()
    binding_rules.initialize(root)
    path = binding_rules.database()
    transport = {"transport": "streamable-http", "url": "http://127.0.0.1:12300/mcp"}
    action = {"id": "repair", "method": "fix", "scope": "site/device", "action_id_argument": "operation"}
    with pytest.raises(ValueError, match="按原动作编号"):
        provider_catalog.publish_pack(path, "demo", "site", "member", {**transport, "actions": [action]}, "demo", {})
    action["reconciliation"] = {"read_binding": "journal", "id_argument": "operation",
        "id_path": ["operation"], "scope_path": ["scope"], "checks": [{"path": ["state"], "equals": "executed"}]}
    read = {"id": "journal", "method": "lookup", "scope": "different/device"}
    config = {**transport, "reads": [read], "actions": [action]}
    with pytest.raises(ValueError, match="同一对象"):
        provider_catalog.station_connection(path, "demo", "site", "member", config, {})
    read["scope"] = action["scope"]
    provider_catalog.station_connection(path, "demo", "site", "member", config, {})
    assert binding_rules.effective("demo")["site"] == config


def test_existing_enabled_ingress_retains_automatic_intake(tmp_path):
    from sqlite3 import connect

    path = tmp_path / "binding_rules.sqlite3"
    initialization.initialize(path)
    old = initialization.template_dict(initialization.defaults())
    old["ingress"] = {"enabled": True, "source": "monitor"}
    with connect(path) as db:
        db.execute("INSERT INTO station_templates VALUES(?,?)", ("site", json.dumps({"template": old, "results": {}})))
    saved = initialization.saved(path, "site")["template"]
    assert saved["ingress"] == {"enabled": True, "source": "monitor", "admission": "auto",
                                "rules": [{"name": "沿用原自动接单", "labels": {}}]}
    assert initialization.defaults().ingress.admission == "observe"
