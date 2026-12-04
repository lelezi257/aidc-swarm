"""Publish reviewed versions of operator-provisioned transports. Never accept commands from browsers."""
from contextlib import closing
from copy import deepcopy
import hashlib
import json
from aidc_swarm.config import deployment_path
import os
from pathlib import Path
import sqlite3

from aidc_swarm.site.action_contract import validate_reconciliation


def deployed_catalog(tenant):
    location = deployment_path("catalog")
    return json.loads(Path(location).read_text()).get(tenant,{}) if location else {}


def candidates(path, tenant):
    entries = deployed_catalog(tenant)
    if path and path.exists():
        with closing(sqlite3.connect(path)) as db:
            rows = db.execute("SELECT name,config FROM pack_connections WHERE tenant=?", (tenant,))
            for name, config in rows:
                entries.setdefault(name, json.loads(config))
    return entries


def catalog(tenant):
    from aidc_swarm.site.binding_rules import database

    return candidates(database(), tenant)


def digest(config):
    return hashlib.sha256(json.dumps(config, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS pack_connections(
        tenant TEXT,name TEXT,pack TEXT NOT NULL,config TEXT NOT NULL,
        PRIMARY KEY(tenant,name))""")
    db.execute("""CREATE TABLE IF NOT EXISTS provider_publications(
        tenant TEXT,name TEXT,version TEXT NOT NULL,revision INTEGER NOT NULL,active INTEGER NOT NULL,
        actor TEXT NOT NULL,PRIMARY KEY(tenant,name))""")
    db.execute("""CREATE TABLE IF NOT EXISTS provider_history(
        tenant TEXT,name TEXT,version TEXT,revision INTEGER,active INTEGER,actor TEXT,at TEXT DEFAULT CURRENT_TIMESTAMP)""")

    for table in ("provider_publications", "provider_history"):
        columns = {row[1] for row in db.execute(f"PRAGMA table_info({table})")}
        if "assignments" not in columns:
            db.execute(f"ALTER TABLE {table} ADD COLUMN assignments TEXT NOT NULL DEFAULT '{{}}'")


def employee_slots(config):
    return {slot for kind in ("reads", "actions") for entry in config.get(kind, [])
            for owner in (entry, entry.get("verification", {})) for slot in owner.get("employee_slots", [])}


def resolve_assignments(config, assignments):
    slots_to_assign = employee_slots(config)
    if set(assignments) != slots_to_assign:
        raise ValueError("请为每个现场角色选择一位员工")
    resolved = deepcopy(config)
    for kind in ("reads", "actions"):
        for entry in resolved.get(kind, []):
            for owner in (entry, entry.get("verification", {})):
                slots = owner.pop("employee_slots", [])
                if slots:
                    owner["employees"] = sorted(set(owner.get("employees", [])) | {assignments[slot] for slot in slots})
            if slots_to_assign and set(entry.get("employees", [])) & set(entry.get("verification", {}).get("employees", [])):
                raise ValueError("操作申请人与独立复验员必须由不同员工担任")
    return resolved


def states(path,tenant):
    if not path or not path.exists():
        return {}
    with closing(sqlite3.connect(path)) as db:
        db.row_factory=sqlite3.Row
        return {r["name"]:dict(r) for r in db.execute("SELECT * FROM provider_publications WHERE tenant=?",(tenant,))}


def services(path,tenant,base):
    entries=candidates(path,tenant)
    if not entries:
        return base
    published=states(path,tenant)
    for name,config in entries.items():
        if name in base:
            continue
        state=published.get(name)
        if state and state["active"] and state["version"]==digest(config):
            base[name]=resolve_assignments(config, json.loads(state["assignments"]))
    return base


def overview(path,tenant,base):
    entries=candidates(path,tenant)
    published=states(path,tenant)
    return [{"name":name,"version":digest(c),"revision":published.get(name,{}).get("revision",0),
             "active":published.get(name,{}).get("active",False) and published[name]["version"]==digest(c),
             "occupied":name in base,"transport":c["transport"], "employee_slots":sorted(employee_slots(c)),
             "assignments":json.loads(published.get(name,{}).get("assignments","{}")),
             "operations":[{"kind":kind,"id":e["id"],"method":e["method"],"scope":e.get("scope"),"employees":e.get("employees",[]),"employee_slots":e.get("employee_slots",[])}
                           for kind in ("reads","actions") for e in c.get(kind,[])]} for name,c in entries.items()]


def publish(path,tenant,name,actor,version,revision,active,base,assignments=None):
    config=candidates(path,tenant).get(name)
    if not config or name in base or digest(config)!=version:
        raise ValueError("供应方目录已更改或已有同名服务，请重新审阅")
    assignments = assignments or {}
    if active:
        validate_reconciliation(config)
        resolve_assignments(config, assignments)
    with closing(sqlite3.connect(path,timeout=10)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT revision FROM provider_publications WHERE tenant=? AND name=?",(tenant,name)).fetchone()
        if (row[0] if row else 0)!=revision:
            raise ValueError("该版本已被其他管理员修改")
        values=(tenant,name,version,revision+1,int(active),actor)
        db.execute("INSERT OR REPLACE INTO provider_publications(tenant,name,version,revision,active,actor,assignments) "
                   "VALUES(?,?,?,?,?,?,?)", (*values, json.dumps(assignments, sort_keys=True)))
        db.execute("INSERT INTO provider_history(tenant,name,version,revision,active,actor,assignments) VALUES(?,?,?,?,?,?,?)",
                   (*values, json.dumps(assignments, sort_keys=True)))


def publish_pack(path, tenant, name, actor, config, pack, assignments):
    validate_reconciliation(config)
    resolve_assignments(config, assignments)
    version = digest(config)
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute("SELECT version,revision,active,assignments FROM provider_publications "
                           "WHERE tenant=? AND name=?", (tenant, name)).fetchone()
        if prior and prior[0] != version:
            raise ValueError("接入版本已变化，请重新审阅")
        assigned = json.dumps(assignments, sort_keys=True)
        db.execute("INSERT INTO pack_connections VALUES(?,?,?,?) "
                   "ON CONFLICT(tenant,name) DO UPDATE SET pack=excluded.pack",
                   (tenant, name, pack, json.dumps(config, ensure_ascii=False)))
        if prior and prior[2] and prior[3] == assigned:
            return
        published = (tenant, name, version, prior[1] + 1 if prior else 1, 1, actor, assigned)
        db.execute("INSERT OR REPLACE INTO provider_publications "
                   "(tenant,name,version,revision,active,actor,assignments) VALUES(?,?,?,?,?,?,?)", published)
        db.execute("INSERT INTO provider_history "
                   "(tenant,name,version,revision,active,actor,assignments) VALUES(?,?,?,?,?,?,?)", published)


def station_connection(path, tenant, name, actor, config, assignments):
    """Only update rows owned by the station template, preserving other provider publications."""
    if config is not None:
        validate_reconciliation(config)
    if config is not None and (name in deployed_catalog(tenant) or name in _deployed_names(tenant)):
        raise ValueError("该名称已被部署连接器使用，请填写独立的连接名称")
    with closing(sqlite3.connect(path, timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        prior = db.execute("SELECT c.pack,p.version,p.revision,p.active,p.assignments FROM pack_connections c "
                           "LEFT JOIN provider_publications p USING(tenant,name) WHERE c.tenant=? AND c.name=?",
                           (tenant, name)).fetchone()
        if prior and prior[0] != "station-template":
            if config is None:
                return
            raise ValueError("该名称由其他入口管理")
        if config is None:
            if not prior or not prior[3]:
                return
            version, assigned, active = prior[1], prior[4], 0
        else:
            version, assigned, active = digest(config), json.dumps(assignments, sort_keys=True), 1
            if prior and (prior[1], prior[4], prior[3]) == (version, assigned, active):
                return
            db.execute("INSERT INTO pack_connections VALUES(?,?,?,?) "
                       "ON CONFLICT(tenant,name) DO UPDATE SET config=excluded.config",
                       (tenant, name, "station-template", json.dumps(config, ensure_ascii=False)))
        update = (tenant, name, version, (prior[2] if prior and prior[2] else 0) + 1, active, actor, assigned)
        db.execute("INSERT OR REPLACE INTO provider_publications "
                   "(tenant,name,version,revision,active,actor,assignments) VALUES(?,?,?,?,?,?,?)", update)
        db.execute("INSERT INTO provider_history "
                   "(tenant,name,version,revision,active,actor,assignments) VALUES(?,?,?,?,?,?,?)", update)


def _deployed_names(tenant):
    from aidc_swarm.site.binding_rules import deployment

    return deployment(tenant)
