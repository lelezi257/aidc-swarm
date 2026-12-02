"""Case-bound, operator-approved actions with no implicit retry of external writes."""
import hashlib
import json

from jiuwenswarm.server.aidc.connectors import configured, connected


class Actions:
    def __init__(self, ledger):
        self.ledger = ledger
        with ledger.transaction() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS site_actions (
                    id TEXT PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id), server TEXT NOT NULL,
                    binding TEXT NOT NULL, digest TEXT NOT NULL, state TEXT NOT NULL, requester TEXT NOT NULL,
                    approver TEXT, receipt TEXT, UNIQUE(case_id,server,binding,digest));
                CREATE TABLE IF NOT EXISTS site_takeovers (
                    case_id TEXT PRIMARY KEY REFERENCES cases(id), actor TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS scene_edit (
                    case_id TEXT NOT NULL REFERENCES cases(id), member TEXT NOT NULL, enabled INTEGER NOT NULL,
                    PRIMARY KEY(case_id,member));
            """)

    def options(self,t,case):
        return [{"server":name,"binding":a["id"],"description":a["description"],"scope":a["scope"]}
                for name,c in configured(t).items() for a in c.get("actions",[]) if case in a.get("cases",[])]

    def binding(self,t,case,server,binding):
        c=configured(t).get(server,{})
        for a in c.get("actions",[]):
            if a["id"]==binding and case in a.get("cases",[]):
                digest=hashlib.sha256(json.dumps([c.get("url"),c.get("command"),c.get("args"),a],
                                                sort_keys=True).encode()).hexdigest()
                return c,a,digest
        raise PermissionError("此动作没有绑定到本案")

    def takeover(self, case, actor, enabled):
        with self.ledger.transaction() as db:
            existing = db.execute("SELECT actor FROM site_takeovers WHERE case_id=?", (case,)).fetchone()
            if enabled and existing and existing[0] != actor:
                raise PermissionError("已有其他值班人接管")
            if enabled:
                db.execute("INSERT OR IGNORE INTO site_takeovers VALUES(?,?)", (case, actor))
                db.execute("UPDATE scene_edit SET enabled=0 WHERE case_id=?", (case,))
            elif existing:
                db.execute("DELETE FROM site_takeovers WHERE case_id=?", (case,))
            if bool(existing) != enabled:
                self.ledger.event(db, case, self.ledger.key(case, "intake"), "site.takeover",
                                  {"actor": actor, "enabled": enabled})
        return {"enabled": enabled}

    @staticmethod
    def require_auto(db, case):
        if db.execute("SELECT 1 FROM site_takeovers WHERE case_id=?", (case,)).fetchone():
            raise PermissionError("现场已由人工接管，新的处置指令已暂停")

    def edit(self,case,actor,enabled):
        with self.ledger.transaction() as db:
            if enabled:
                self.require_auto(db, case)
            db.execute("INSERT INTO scene_edit VALUES(?,?,?) ON CONFLICT(case_id,member) "
                       "DO UPDATE SET enabled=excluded.enabled",(case,actor,int(enabled)))
            self.ledger.event(db,case,self.ledger.key(case,"intake"),"scene.mode",{"actor":actor,"edit":enabled})

    def propose(self,t,case,actor,server,binding):
        _,entry,digest=self.binding(t,case,server,binding)
        ident=self.ledger.key(case,server,binding,digest)
        with self.ledger.transaction() as db:
            new=db.execute("INSERT OR IGNORE INTO site_actions VALUES(?,?,?,?,?,'proposed',?,NULL,NULL)",
                           (ident,case,server,binding,digest,actor)).rowcount
            if new:
                self.ledger.event(db,case,self.ledger.key(case,"intake"),"action.proposed",
                                  {"id":ident,"scope":entry["scope"],"description":entry["description"],
                                   "verification":entry.get("verification",{})})
        return ident

    async def execute(self,t,case,actor,ident,recheck):
        with self.ledger.transaction() as db:
            row=db.execute("SELECT * FROM site_actions WHERE id=? AND case_id=?", (ident,case)).fetchone()
            if not row:
                raise KeyError("Unknown action")
            config,a,digest=self.binding(t,case,row["server"],row["binding"])
            if digest!=row["digest"]:
                raise PermissionError("动作配置已变化，请重新生成提案")
            self.require_auto(db, case)
            mode=db.execute("SELECT enabled FROM scene_edit WHERE case_id=? AND member=?", (case,actor)).fetchone()
            if not mode or not mode[0]:
                raise PermissionError("请先在本案切换现场 Edit")
            if row["state"]!="proposed":
                return {"state":row["state"],"id":ident}
            db.execute("UPDATE site_actions SET state='sending',approver=? WHERE id=?", (actor,ident))
            self.ledger.event(db,case,self.ledger.key(case,"intake"),"action.approved",{"id":ident,"by":actor})
        try:
            async with connected(config) as client:
                recheck()
                with self.ledger.transaction() as db:
                    self.require_auto(db, case)
                    if not db.execute("SELECT enabled FROM scene_edit WHERE case_id=? AND member=?",(case,actor)).fetchone()[0]:
                        raise PermissionError("现场已切回 View")
                if self.binding(t,case,row["server"],row["binding"])[2]!=digest:
                    raise PermissionError("动作绑定已变更")
                result=await client.call_tool(a["method"],arguments=a["arguments"])
                receipt=result.model_dump(mode="json",by_alias=True,exclude_none=True)
                state="failed" if result.isError else "executed"
        except PermissionError:
            state,receipt="denied",{"reason":"authorization changed before dispatch"}
        except Exception as exc:
            state,receipt="unknown",{"reason":type(exc).__name__}
        with self.ledger.transaction() as db:
            db.execute("UPDATE site_actions SET state=?,receipt=? WHERE id=?", (state,json.dumps(receipt),ident))
            self.ledger.event(db,case,self.ledger.key(case,"intake"),"action."+state,{"id":ident,"receipt":receipt})
        return {"state":state,"id":ident}

    def recover(self):
        """A process may have died on either side of an external acknowledgement."""
        with self.ledger.transaction() as db:
            pending = db.execute("SELECT id,case_id FROM site_actions WHERE state='sending'").fetchall()
            for row in pending:
                db.execute("UPDATE site_actions SET state='unknown' WHERE id=?",(row["id"],))
                self.ledger.event(db,row["case_id"],self.ledger.key(row["case_id"],"intake"),
                                  "action.unknown",{"id":row["id"],"reason":"dispatcher restarted; verify external effect"})
