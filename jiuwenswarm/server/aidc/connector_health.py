"""Sample MCP discovery independently of incident traffic. A handshake never proves field recovery."""
import asyncio
from contextlib import closing
import sqlite3
import time

from jiuwenswarm.server.aidc.connectors import configured, discover_config
from jiuwenswarm.server.aidc.provider_catalog import digest


class ConnectorHealth:
    def __init__(self,root):
        self.path=root/"connector-health.sqlite3"
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("CREATE TABLE IF NOT EXISTS probes(tenant TEXT,name TEXT,version TEXT,state TEXT,at REAL,PRIMARY KEY(tenant,name))")

    def rows(self,tenant):
        with closing(sqlite3.connect(self.path)) as db:
            db.row_factory=sqlite3.Row
            return {r["name"]:dict(r) for r in db.execute("SELECT * FROM probes WHERE tenant=?",(tenant,))}

    async def sample(self,tenant,name,config):
        try:
            await discover_config(config)
            state="reachable"
        except Exception as exc:
            state="failed:"+type(exc).__name__
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("INSERT OR REPLACE INTO probes VALUES(?,?,?,?,?)",(tenant,name,digest(config),state,time.time()))

    async def tick(self,tenants):
        pending=[]
        for tenant in tenants:
            previous=self.rows(tenant)
            for name,cfg in configured(tenant).items():
                probe=previous.get(name,{})
                if probe.get("version")!=digest(cfg) or time.time()-probe.get("at",0)>90:
                    pending.append((tenant,name,cfg))
        for start in range(0,len(pending),4):
            await asyncio.gather(*(self.sample(*row) for row in pending[start:start+4]))
