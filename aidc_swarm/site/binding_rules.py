"""Persist operator-owned alert selectors separately from deployment-owned MCP transports."""
from __future__ import annotations

import json
from aidc_swarm.config import deployment_path
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from aidc_swarm.config import SiteSettings
from aidc_swarm.site.site_scope import signature
from aidc_swarm.site import provider_catalog


def deployment(tenant: str) -> dict:
    path = deployment_path("connectors")
    return json.loads(Path(path).read_text()).get(tenant, {}) if path else {}


def database() -> Path:
    return SiteSettings.load().data / "aidc" / "binding_rules.sqlite3"


def effective(tenant: str) -> dict:
    path = database()
    services = provider_catalog.services(path,tenant,deployment(tenant))
    if path is None or not path.exists():
        return services
    with closing(sqlite3.connect(path)) as db:
        overrides = dict(db.execute("SELECT base,rule FROM binding_rules WHERE tenant=?", (tenant,)))
    for server, config in services.items():
        for kind in ("reads","actions"):
            for entry in config.get(kind, []):
                base = signature(server, config, kind, entry)
                if base in overrides:
                    entry["alert_match"] = json.loads(overrides[base])
    return services


def initialize(root: Path) -> None:
    with closing(sqlite3.connect(root / "binding_rules.sqlite3")) as db, db:
        provider_catalog.initialize(db)
        db.execute("CREATE TABLE IF NOT EXISTS binding_rule_changes (tenant TEXT NOT NULL,actor TEXT NOT NULL,"
                   "server TEXT NOT NULL,kind TEXT NOT NULL,binding TEXT NOT NULL,previous TEXT NOT NULL,"
                   "mode TEXT NOT NULL,rule TEXT,at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)")
        db.execute("CREATE TABLE IF NOT EXISTS binding_rules (tenant TEXT NOT NULL,base TEXT NOT NULL,"
                   "rule TEXT NOT NULL,PRIMARY KEY(tenant,base))")


def rows(tenant: str) -> list[dict]:
    services = effective(tenant)
    return [{"server": server, "kind": kind, "id": entry["id"], "scope": entry.get("scope"),
             "method": entry["method"], "employees": entry.get("employees", []), "rule": entry.get("alert_match"),
             "revision": signature(server,config,kind,entry)}
            for server, config in services.items() for kind in ("reads","actions") for entry in config.get(kind,[])]


def update(tenant: str, actor: str, server: str, kind: str, binding: str, expected: str, rule: dict | None,
           *, revert: bool = False) -> None:
    if kind not in {"reads","actions"}:
        raise KeyError("Unknown binding kind")
    with closing(sqlite3.connect(database(), timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        config = provider_catalog.services(database(),tenant,deployment(tenant)).get(server, {})
        found = [e for e in config.get(kind, []) if e["id"] == binding]
        if len(found) != 1:
            raise KeyError("Unknown or ambiguous binding")
        entry = found[0]
        base = signature(server, config, kind, entry)
        current = db.execute("SELECT rule FROM binding_rules WHERE tenant=? AND base=?", (tenant,base)).fetchone()
        if current:
            entry = {**entry,"alert_match":json.loads(current[0])}
        if signature(server, config, kind, entry) != expected:
            raise ValueError("绑定已经修改，请重新载入")
        mode = "deployment" if revert else ("override" if rule else "disabled")
        db.execute("INSERT INTO binding_rule_changes(tenant,actor,server,kind,binding,previous,mode,rule) "
                   "VALUES(?,?,?,?,?,?,?,?)", (tenant,actor,server,kind,binding,expected,mode,json.dumps(rule)))
        if revert:
            db.execute("DELETE FROM binding_rules WHERE tenant=? AND base=?", (tenant,base))
        else:
            db.execute("INSERT INTO binding_rules VALUES(?,?,?) ON CONFLICT(tenant,base) "
                       "DO UPDATE SET rule=excluded.rule", (tenant,base,json.dumps(rule,sort_keys=True)))
