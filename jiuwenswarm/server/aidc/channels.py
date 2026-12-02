"""Bind authenticated gateway identities to site members and existing incident conversations."""
import hashlib

from jiuwenswarm.server.aidc.cases import CaseLedger


class ChannelBindings:
    def __init__(self,ledger: CaseLedger):
        self.ledger=ledger
        with ledger.transaction() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS im_bindings(tenant TEXT,channel TEXT,account TEXT,member TEXT,
                    PRIMARY KEY(tenant,channel,account), CHECK(channel IN ('wechat','wecom')));
                CREATE TABLE IF NOT EXISTS im_receipts(tenant TEXT,channel TEXT,account TEXT,message TEXT,
                    case_id TEXT,delivery TEXT,member TEXT,body_digest TEXT, status TEXT NOT NULL,
                    PRIMARY KEY(tenant,channel,account,message));
            """)

    def bind(self,t,kind,account,member):
        if kind not in {"wechat","wecom"} or not account.strip():
            raise ValueError("Invalid channel or external account")
        with self.ledger.transaction() as db:
            db.execute("DELETE FROM im_bindings WHERE tenant=? AND channel=? AND account=?",(t,kind,account))
            if member:
                db.execute("INSERT INTO im_bindings VALUES(?,?,?,?)",(t,kind,account,member))

    def list(self,t):
        with self.ledger.transaction() as db:
            return [dict(r) for r in db.execute("SELECT channel,account,member FROM im_bindings WHERE tenant=?",(t,))]

    def deliver(self,t,kind,account,msg,case,body,members):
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
                return old['delivery']
            key=self.ledger.key(t,kind,account,msg)
            self.ledger.enqueue(db,case,key,scope['chief'],case,body,None,"followup",row[0])
            db.execute("INSERT INTO im_receipts VALUES(?,?,?,?,?,?,?,?,?)",(t,kind,account,msg,case,key,row[0],digest,"accepted"))
            self.ledger.event(db,case,key,"channel.accepted",{"member":row[0],"channel":kind,"external_message":msg})
            return key

    def outbound(self,t,kind,account,msg,members,operation):
        with self.ledger.transaction() as db:
            row=db.execute("SELECT r.*,b.member AS current_member,d.terminal,m.level FROM im_receipts r "
                           "JOIN im_bindings b USING(tenant,channel,account) JOIN deliveries d ON d.id=r.delivery "
                           "LEFT JOIN members m ON m.case_id=r.case_id AND m.principal=r.member "
                           "WHERE r.tenant=? AND r.channel=? AND r.account=? AND r.message=?",
                           (t,kind,account,msg)).fetchone()
            actor=next((p for p in members if row and p["tenant"]==t and p["id"]==row["member"]),None)
            if not row or row["current_member"]!=row["member"] or not actor or actor['role'] not in {'admin','edit'} or (
                    actor['role']!='admin' and row['level'] not in {'owner','edit'}):
                raise PermissionError("Channel access changed")
            state=row["status"]
            if row["terminal"]!="completed":
                return {"status":"waiting","submit":False}
            if operation=="claim" and state=="accepted":
                next_state="dispatching"
            elif operation=="submitted" and state=="dispatching":
                next_state="submitted_unverified"
            else:
                return {"status":state,"submit":False}
            db.execute("UPDATE im_receipts SET status=? WHERE delivery=?",(next_state,row["delivery"]))
            self.ledger.event(db,row['case_id'],row['delivery'],"channel."+next_state,{"channel":kind,"member":row['member']})
            return {"status":next_state,"submit":next_state=="dispatching","case":row["case_id"]}
