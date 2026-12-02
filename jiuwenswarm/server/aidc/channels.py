"""Bind authenticated gateway identities to site members and existing incident conversations."""
from __future__ import annotations

import hashlib
import json

from cryptography.fernet import InvalidToken

from jiuwenswarm.server.aidc.cases import CaseLedger


class ChannelBindings:
    def __init__(self,ledger: CaseLedger, cipher=None):
        self.ledger=ledger
        self.cipher=cipher
        with ledger.transaction() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS im_bindings(tenant TEXT,channel TEXT,account TEXT,member TEXT,
                    PRIMARY KEY(tenant,channel,account), CHECK(channel IN ('wechat','wecom')));
                CREATE TABLE IF NOT EXISTS im_receipts(tenant TEXT,channel TEXT,account TEXT,message TEXT,
                    case_id TEXT,delivery TEXT,member TEXT,body_digest TEXT, status TEXT NOT NULL,
                    PRIMARY KEY(tenant,channel,account,message));
                CREATE TABLE IF NOT EXISTS im_routes(delivery TEXT PRIMARY KEY, envelope BLOB NOT NULL);
                CREATE INDEX IF NOT EXISTS delivery_parent ON deliveries(parent);
                CREATE INDEX IF NOT EXISTS im_available ON im_receipts(tenant,channel,status);
                CREATE UNIQUE INDEX IF NOT EXISTS im_delivery ON im_receipts(delivery);
                CREATE TABLE IF NOT EXISTS im_gateway_health(tenant TEXT, channel TEXT, ready INTEGER,
                    seen_at TEXT, PRIMARY KEY(tenant,channel));
            """)

            receipts = {c["name"] for c in db.execute("PRAGMA table_info(im_receipts)")}
            if "gateway" not in receipts:
                db.execute("ALTER TABLE im_receipts ADD COLUMN gateway TEXT")
            columns = {c["name"] for c in db.execute("PRAGMA table_info(im_bindings)")}
            if "reply_content" not in columns:
                db.execute("ALTER TABLE im_bindings ADD COLUMN reply_content INTEGER NOT NULL DEFAULT 0")

    def bind(self,t,kind,account,member,reply_content=False):
        if kind not in {"wechat","wecom"} or not account.strip():
            raise ValueError("Invalid channel or external account")
        with self.ledger.transaction() as db:
            original = db.execute("SELECT member FROM im_bindings WHERE tenant=? AND channel=? AND account=?",
                                  (t,kind,account)).fetchone()
            if original and original["member"] != member:
                rows = db.execute("SELECT * FROM im_receipts WHERE tenant=? AND channel=? AND account=? "
                                  "AND status='accepted'", (t,kind,account)).fetchall()
                for row in rows:
                    self._state(db,row,"cancelled")
            db.execute("DELETE FROM im_bindings WHERE tenant=? AND channel=? AND account=?",(t,kind,account))
            if member:
                db.execute("INSERT INTO im_bindings(tenant,channel,account,member,reply_content) VALUES(?,?,?,?,?)",
                           (t,kind,account,member,reply_content))

    def list(self,t):
        with self.ledger.transaction() as db:
            return [dict(r) for r in db.execute("SELECT channel,account,member,reply_content FROM im_bindings WHERE tenant=?",(t,))]

    def choices(self,t,kind,account,message,members):
        """Resolve an unnumbered DM only from currently authorized cases; pin retries to the first case."""
        with self.ledger.transaction() as db:
            link=db.execute("SELECT member FROM im_bindings WHERE tenant=? AND channel=? AND account=?",(t,kind,account)).fetchone()
            actor=next((m for m in members if link and m["tenant"]==t and m["id"]==link[0]),None)
            if not actor or actor["role"] not in ("admin","edit"):
                raise PermissionError("请先绑定有案件协作权限的成员")
            old=db.execute("SELECT case_id FROM im_receipts WHERE tenant=? AND channel=? AND account=? AND message=? AND member=?",
                           (t,kind,account,message,link[0])).fetchone()
            rows=db.execute("""SELECT c.id FROM cases c WHERE c.tenant=? AND
                (? OR EXISTS(SELECT 1 FROM members m WHERE m.case_id=c.id AND m.principal=? AND m.level IN ('owner','edit')))
                AND ((? IS NOT NULL AND c.id=?) OR (? IS NULL AND NOT EXISTS(
                SELECT 1 FROM events e WHERE e.case_id=c.id AND e.kind='case.closed')))
                ORDER BY c.rowid DESC LIMIT 10""",(t,actor["role"]=="admin",link[0],old[0] if old else None,
                                                    old[0] if old else None,old[0] if old else None))
            return [r[0] for r in rows]

    def deliver(self,t,kind,account,msg,case,body,members,route=None,gateway=None):
        digest=hashlib.sha256(body.encode()).hexdigest()
        with self.ledger.transaction() as db:
            row=db.execute("SELECT member FROM im_bindings WHERE tenant=? AND channel=? AND account=?",
                           (t,kind,account)).fetchone()
            if not row:
                raise PermissionError("External account is not bound")
            actor=next((p for p in members if p['tenant']==t and p['id']==row[0]),None)
            scope=db.execute("SELECT c.chief,m.level FROM cases c LEFT JOIN members m ON m.case_id=c.id AND "
                             "m.principal=? WHERE c.tenant=? AND c.id=?",(row[0],t,case)).fetchone()
            if not actor or not scope or actor['role'] not in {'admin','edit'} or (
                    actor['role']!='admin' and scope['level'] not in {'owner','edit'}):
                raise PermissionError("No permission to continue this incident")
            old=db.execute("SELECT * FROM im_receipts WHERE tenant=? AND channel=? AND account=? AND message=?",
                           (t,kind,account,msg)).fetchone()
            if old:
                if (old['member'],old['body_digest'],old['case_id'])!=(row[0],digest,case):
                    raise ValueError("Conflicting channel message")
                if old['gateway'] is not None and old['gateway'] != gateway:
                    raise PermissionError("This message belongs to another gateway")
                if route is not None and old['status'] == 'accepted':
                    db.execute("UPDATE im_receipts SET gateway=? WHERE delivery=?", (gateway,old['delivery']))
                    self._save_route(db,old['delivery'],route)
                return old['delivery']
            key=self.ledger.key(t,kind,account,msg)
            self.ledger.enqueue(db,case,key,scope['chief'],case,body,None,"followup",row[0])
            db.execute("INSERT INTO im_receipts(tenant,channel,account,message,case_id,delivery,member,body_digest,status,gateway) "
                       "VALUES(?,?,?,?,?,?,?,?,?,?)",(t,kind,account,msg,case,key,row[0],digest,"accepted",gateway))
            if route is not None:
                self._save_route(db,key,route)
            self.ledger.event(db,case,key,"channel.accepted",{"member":row[0],"channel":kind,"external_message":msg})
            return key

    def _save_route(self, db, delivery, route):
        encrypted = self.cipher.encrypt(json.dumps(route).encode())
        db.execute("INSERT OR IGNORE INTO im_routes VALUES(?,?)", (delivery,encrypted))

    def _state(self, db, row, state):
        db.execute("UPDATE im_receipts SET status=? WHERE delivery=?", (state,row["delivery"]))
        if state != "accepted":
            db.execute("DELETE FROM im_routes WHERE delivery=?", (row["delivery"],))
        self.ledger.event(db,row["case_id"],row["delivery"],"channel."+state,
                          {"channel":row["channel"],"member":row["member"],"external_message":row["message"]})

    @staticmethod
    def _authorized(row, members):
        actor = next((p for p in members if p["tenant"]==row["tenant"] and p["id"]==row["member"]),None)
        return bool(actor and row["current_member"] == row["member"] and
                    (actor["role"] == "admin" or (actor["role"] == "edit" and row["level"] in {"owner","edit"})))

    _fields = "r.*,b.member AS current_member,b.reply_content,d.terminal,m.level"
    _joined = """ FROM im_receipts r LEFT JOIN im_bindings b USING(tenant,channel,account)
                JOIN deliveries d ON d.id=r.delivery LEFT JOIN members m ON
                m.case_id=r.case_id AND m.principal=r.member """

    _family = """WITH RECURSIVE family(root,id,terminal,kind) AS (
        SELECT d.id,d.id,d.terminal,d.kind FROM im_receipts r JOIN deliveries d ON d.id=r.delivery
        WHERE r.tenant=? AND r.channel=? AND r.status='accepted'
        UNION ALL SELECT f.root,d.id,d.terminal,d.kind FROM family f JOIN deliveries d ON d.parent=f.id
    ), finished AS (
        SELECT root,MIN(terminal='completed') AS successful FROM family
        GROUP BY root HAVING COUNT(*)=COUNT(terminal)
    ) """

    def _reply(self, db, row):
        sql = self._family + """SELECT e.payload FROM family f JOIN events e ON e.delivery=f.id
            WHERE f.root=? AND f.kind IN ('followup','report') AND e.kind='host.ended' ORDER BY e.seq DESC LIMIT 1"""
        event = db.execute(sql,(row["tenant"],row["channel"],row["delivery"])).fetchone()
        replies = json.loads(event["payload"]).get("replies",[]) if event else []
        return "\n".join(text for text in replies if isinstance(text,str) and text.strip())[:1200]

    def poll(self, tenant: str, channel: str, ready: bool, members: list[dict], gateway: str | None) -> dict:
        with self.ledger.transaction() as db:
            db.execute("INSERT INTO im_gateway_health VALUES(?,?,?,CURRENT_TIMESTAMP) ON CONFLICT(tenant,channel) "
                       "DO UPDATE SET ready=excluded.ready,seen_at=excluded.seen_at", (tenant,channel,ready))
            if not ready or not gateway:
                return {"submit":False}
            rows = db.execute(self._family + "SELECT f.successful," + self._fields + self._joined
                              + " JOIN finished f ON f.root=r.delivery JOIN im_routes a ON a.delivery=r.delivery WHERE "
                              "r.tenant=? AND r.channel=? AND r.gateway=? AND r.status='accepted' AND d.terminal IS NOT NULL "
                              "ORDER BY r.rowid LIMIT 32", (tenant,channel,tenant,channel,gateway)).fetchall()
            for row in rows:
                if not self._authorized(row,members):
                    self._state(db,row,"cancelled")
                    continue
                if not row["successful"]:
                    self._state(db,row,"agent_failed")
                    continue
                encrypted = db.execute("SELECT envelope FROM im_routes WHERE delivery=?", (row["delivery"],)).fetchone()[0]
                try:
                    route = json.loads(self.cipher.decrypt(encrypted))
                except InvalidToken:
                    self._state(db,row,"route_unavailable")
                    continue
                text = self._reply(db,row) if row["reply_content"] else ""
                self._state(db,row,"dispatching")
                return {"submit":True,"route":route,"account":row["account"],"case":row["case_id"],
                        "message":row["message"],"delivery":row["delivery"],"text":text}
            return {"submit":False}

    def health(self,tenant):
        with self.ledger.transaction() as db:
            return [dict(r) for r in db.execute("SELECT channel,ready,seen_at, "
                "unixepoch('now')-unixepoch(seen_at) < 60 AS recent FROM im_gateway_health WHERE tenant=?",(tenant,))]

    def confirm(self, tenant, channel, account, case, code, members, gateway):
        with self.ledger.transaction() as db:
            row = db.execute("SELECT "+self._fields+self._joined + " WHERE r.tenant=? AND r.channel=? AND r.account=? "
                             "AND r.case_id=? AND r.delivery=?", (tenant,channel,account,case,code)).fetchone()
            if not row or row["gateway"] != gateway or not self._authorized(row,members):
                raise PermissionError("No access to this channel receipt")
            if row["status"] not in {"dispatching","submitted_unverified","unknown","confirmed"}:
                raise ValueError("No submitted reply for this message")
            if row["status"] != "confirmed":
                self._state(db,row,"confirmed")
            return {"status":"confirmed"}

    def outbound(self,t,kind,account,msg,members,operation,gateway=None):
        with self.ledger.transaction() as db:
            row=db.execute("SELECT "+self._fields+self._joined + " WHERE r.tenant=? AND r.channel=? AND r.account=? AND r.message=?",
                           (t,kind,account,msg)).fetchone()
            if not row or row["gateway"] != gateway or not self._authorized(row,members):
                raise PermissionError("Channel access changed")
            state=row["status"]
            if state == "accepted":
                finished = db.execute(self._family + "SELECT successful FROM finished WHERE root=?",
                                      (t,kind,row["delivery"])).fetchone()
                if not finished:
                    return {"status":"waiting","submit":False}
                if not finished["successful"]:
                    self._state(db,row,"agent_failed")
                    return {"status":"agent_failed","submit":False}
            if operation == "claim" and row["gateway"] is not None:
                return {"status":state,"submit":False}
            if operation=="claim" and state=="accepted":
                next_state="dispatching"
            elif operation in {"submitted","unknown"} and state=="dispatching":
                next_state="submitted_unverified" if operation=="submitted" else "unknown"
            else:
                return {"status":state,"submit":False}
            self._state(db,row,next_state)
            return {"status":next_state,"submit":next_state=="dispatching","case":row["case_id"]}
