"""Operator-managed bot configuration; the gateway may read only its own tenant's credentials."""
import json
import sqlite3
from contextlib import closing
import time


class ChannelSetup:
    def __init__(self,root,cipher):
        self.path=root/"channels.sqlite3"
        self.cipher=cipher
        self.logins={}
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("CREATE TABLE IF NOT EXISTS wecom(tenant TEXT PRIMARY KEY, revision INTEGER, envelope BLOB)")

    def credential(self,tenant,*,private=False):
        with closing(sqlite3.connect(self.path)) as db:
            row=db.execute("SELECT revision,envelope FROM wecom WHERE tenant=?",(tenant,)).fetchone()
        if not row:
            return {"revision":0}
        return {"revision":row[0],**(json.loads(self.cipher.decrypt(row[1])) if private else {})}

    def configure(self,tenant,revision,bot,secret):
        envelope=self.cipher.encrypt(json.dumps({"bot_id":bot,"secret":secret}).encode())
        with closing(sqlite3.connect(self.path)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            last=db.execute("SELECT revision FROM wecom WHERE tenant=?",(tenant,)).fetchone()
            if revision!=(last[0] if last else 0):
                raise ValueError("配置已变更，须重新载入")
            db.execute("INSERT OR REPLACE INTO wecom VALUES(?,?,?)",(tenant,revision+1,envelope))
        return {"revision":revision+1}

    def qr(self,tenant,update=None):
        if update is not None:
            self.logins[tenant]=(time.monotonic(),update)
        item=self.logins.get(tenant)
        return item[1] if item and time.monotonic()-item[0]<12 else {"phase":"offline","qr":None}
