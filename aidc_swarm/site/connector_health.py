"""Sample discovered tools and explicitly published workspace projections."""
import asyncio
from contextlib import closing
import json
import sqlite3
import time

from aidc_swarm.site.artifacts import public_result
from aidc_swarm.site.connectors import configured, connected, discover_config
from aidc_swarm.site.provider_catalog import digest


class ConnectorHealth:
    def __init__(self, root):
        self.path = root / "connector-health.sqlite3"
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS probes(tenant TEXT,name TEXT,version TEXT,state TEXT,at REAL,PRIMARY KEY(tenant,name))")
            db.execute("CREATE TABLE IF NOT EXISTS tool_categories(tenant TEXT,name TEXT,version TEXT,tool TEXT,"
                       "category TEXT,PRIMARY KEY(tenant,name,version,tool))")
            columns = {row[1] for row in db.execute("PRAGMA table_info(probes)")}
            if "inventory" not in columns:
                db.execute("ALTER TABLE probes ADD COLUMN inventory TEXT NOT NULL DEFAULT '{}'")

    def rows(self, tenant):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory = sqlite3.Row
            return {r["name"]: dict(r) for r in db.execute("SELECT * FROM probes WHERE tenant=?", (tenant,))}

    def set_category(self, tenant, name, version, tool, category):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("INSERT OR REPLACE INTO tool_categories VALUES(?,?,?,?,?)", (tenant, name, version, tool, category))

    def workspace(self, tenant):
        with closing(sqlite3.connect(self.path)) as db:
            categories = {(row[0], row[1], row[2]): row[3] for row in db.execute(
                "SELECT name,version,tool,category FROM tool_categories WHERE tenant=?", (tenant,))}
        readings = self.rows(tenant)
        result = []
        for name, config in configured(tenant).items():
            previous = readings.get(name, {})
            version = digest(config)
            if previous.get("version") != version:
                previous = {}
            inventory = json.loads(previous.get("inventory", "{}"))
            for tool in inventory.get("tools", []):
                category = categories.get((name, version, tool["name"]))
                if category:
                    tool.update(category=category, category_source="operator")
            result.append({"name": name, "discovery": previous.get("state", "pending"),
                           "checked_at": previous.get("at"), **inventory})
        return result

    async def sample(self, tenant, name, config, *, tools=None):
        inventory = {}
        try:
            if tools is None:
                tools = await discover_config(config)
            inventory["tools"] = summarize_tools(config, tools)
            state = "reachable"
        except Exception as exc:
            state = "failed:" + type(exc).__name__
        if state == "reachable":
            inventory["readings"] = await workspace_readings(config, tools)
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("INSERT OR REPLACE INTO probes (tenant,name,version,state,at,inventory) VALUES(?,?,?,?,?,?)",
                       (tenant, name, digest(config), state, time.time(), json.dumps(inventory, ensure_ascii=False)))

    async def tick(self, tenants):
        pending = []
        for tenant in tenants:
            previous = self.rows(tenant)
            for name, cfg in configured(tenant).items():
                probe = previous.get(name, {})
                if probe.get("version") != digest(cfg) or time.time() - probe.get("at", 0) > 90:
                    pending.append((tenant, name, cfg))
        for start in range(0, len(pending), 4):
            await asyncio.gather(*(self.sample(*row) for row in pending[start:start + 4]))


def summarize_tools(config, tools):
    reads = {row["method"]: row for row in config.get("reads", []) if not row.get("unavailable_reason")}
    actions = {row["method"] for row in config.get("actions", []) if not row.get("unavailable_reason")}
    result = []
    for name, tool in sorted(tools.items()):
        published = reads.get(name, {})
        hints = tool.get("annotations") or {}
        category = (published.get("workspace") or {}).get("kind", "tool")
        access = ("approval" if name in actions else "read" if name in reads and hints.get("readOnlyHint") is not False
                  else "discovered")
        result.append({"name": name, "title": str(tool.get("title") or name)[:120], "category": category,
                       "access": access})
    return result


async def workspace_readings(config, tools):
    writes = {row["method"] for row in config.get("actions", [])} | {"command_run"}
    result = []
    for row in config.get("reads", []):
        spec = row.get("workspace")
        if (not isinstance(spec, dict) or spec.get("kind") not in {"resource", "observation"}
                or not isinstance(spec.get("fields"), dict) or row.get("after_action") or row.get("cases")
                or row.get("unavailable_reason") or row["method"] in writes
                or (tools.get(row["method"], {}).get("annotations") or {}).get("readOnlyHint") is not True):
            continue
        reading = {"binding": row["id"], "kind": spec["kind"], "title": spec.get("title", row["id"]),
                   "scope": row.get("scope"), "state": "failed", "fields": {}}
        try:
            async with asyncio.timeout(12), connected(config) as session:
                receipt = await session.call_tool(row["method"], arguments=row.get("arguments", {}))
                if not receipt.isError:
                    data = receipt.model_dump(mode="json", by_alias=True, exclude_none=True)
                    if len(json.dumps(data)) <= 512000:
                        reading["fields"] = {key: value[:240] if isinstance(value, str) else value
                                             for key, value in public_result(data, spec["fields"]).items()}
                        if reading["fields"]:
                            reading["state"] = "verified"
        except Exception as exc:
            reading["reason"] = type(exc).__name__
        result.append(reading)
    return result
