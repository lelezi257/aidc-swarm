"""Publish reviewed versions of operator-provisioned transports. Never accept commands from browsers."""
from contextlib import closing
import hashlib
import json
from aidc_swarm.config import deployment_path
import os
from pathlib import Path
import sqlite3


def catalog(tenant):
    location = deployment_path("catalog")
    return json.loads(Path(location).read_text()).get(tenant,{}) if location else {}


def digest(config):
    return hashlib.sha256(json.dumps(config, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def initialize(db):
    db.execute("""CREATE TABLE IF NOT EXISTS provider_publications(
        tenant TEXT,name TEXT,version TEXT NOT NULL,revision INTEGER NOT NULL,active INTEGER NOT NULL,
        actor TEXT NOT NULL,PRIMARY KEY(tenant,name))""")
    db.execute("""CREATE TABLE IF NOT EXISTS provider_history(
        tenant TEXT,name TEXT,version TEXT,revision INTEGER,active INTEGER,actor TEXT,at TEXT DEFAULT CURRENT_TIMESTAMP)""")


def states(path,tenant):
    if not path or not path.exists():
        return {}
    with closing(sqlite3.connect(path)) as db:
        db.row_factory=sqlite3.Row
        return {r["name"]:dict(r) for r in db.execute("SELECT * FROM provider_publications WHERE tenant=?",(tenant,))}


def services(path,tenant,base):
    candidates=catalog(tenant)
    if not candidates:
        return base
    published=states(path,tenant)
    for name,config in candidates.items():
        if name in base:
            continue
        state=published.get(name)
        if state and state["active"] and state["version"]==digest(config):
            base[name]=config
    return base


def overview(path,tenant,base):
    entries=catalog(tenant)
    published=states(path,tenant)
    return [{"name":name,"version":digest(c),"revision":published.get(name,{}).get("revision",0),
             "active":published.get(name,{}).get("active",False) and published[name]["version"]==digest(c),
             "occupied":name in base,"transport":c["transport"],
             "operations":[{"kind":kind,"id":e["id"],"method":e["method"],"scope":e.get("scope"),"employees":e.get("employees",[])}
                           for kind in ("reads","actions") for e in c.get(kind,[])]} for name,c in entries.items()]


def publish(path,tenant,name,actor,version,revision,active,base):
    config=catalog(tenant).get(name)
    if not config or name in base or digest(config)!=version:
        raise ValueError("供应方目录已更改或已有同名服务，请重新审阅")
    with closing(sqlite3.connect(path,timeout=10)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT revision FROM provider_publications WHERE tenant=? AND name=?",(tenant,name)).fetchone()
        if (row[0] if row else 0)!=revision:
            raise ValueError("该版本已被其他管理员修改")
        values=(tenant,name,version,revision+1,int(active),actor)
        db.execute("INSERT OR REPLACE INTO provider_publications VALUES(?,?,?,?,?,?)",values)
        db.execute("INSERT INTO provider_history(tenant,name,version,revision,active,actor) VALUES(?,?,?,?,?,?)",values)
