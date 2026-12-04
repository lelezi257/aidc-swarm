"""Versioned tenant model connections; response bodies and credentials stay out of receipts."""
import os
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit
from aidc_swarm.config import deployment_path

from cryptography.fernet import Fernet
from openai import AsyncOpenAI


class ModelProfiles:
    def __init__(self, root: Path):
        self.db = root / "models.sqlite3"
        configured_key = deployment_path("model_key")
        path = configured_key or root / "model.key"
        if not path.exists():
            if configured_key:
                raise ValueError("Provision the configured model encryption key")
            try:
                with os.fdopen(os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as file:
                    file.write(Fernet.generate_key())
            except FileExistsError:
                pass
        self.cipher = Fernet(path.read_bytes())
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS profiles (
                   id INTEGER PRIMARY KEY, tenant TEXT NOT NULL, label TEXT NOT NULL,
                   model TEXT NOT NULL, endpoint TEXT NOT NULL, credential BLOB NOT NULL,
                   status TEXT NOT NULL DEFAULT 'draft', probe TEXT);
                CREATE TABLE IF NOT EXISTS defaults (tenant TEXT PRIMARY KEY, profile INTEGER NOT NULL);
            """)

    def connect(self):
        con = sqlite3.connect(self.db, timeout=15)
        con.row_factory = sqlite3.Row
        return con

    def validate_endpoint(self, endpoint):
        url = urlsplit(endpoint)
        if url.scheme not in {"http","https"} or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("模型端点须是无凭据的 HTTP(S) 服务地址")
        _ = url.port
        if url.hostname in {"localhost", "127.0.0.1", "::1"}:
            return
        configured = os.getenv("AIDC_MODEL_HOSTS", "api.deepseek.com").split(",")
        allowed = {value.strip().lower().rstrip("/") for value in configured if value.strip()}
        origin = f"{url.scheme}://{url.netloc.lower()}"
        if url.scheme != "https":
            isolated = {value.strip().lower().rstrip("/")
                        for value in os.getenv("AIDC_MODEL_HTTP_ORIGINS", "").split(",") if value.strip()}
            if origin not in isolated:
                raise ValueError("远端模型须使用 HTTPS。隔离实验可由部署人单独许可原址")

        if url.hostname not in allowed and origin not in allowed:
            raise ValueError("模型端点未获站点许可，请检查 AIDC_MODEL_HOSTS")


    def add(self, tenant, label, model, endpoint, key):
        self.validate_endpoint(endpoint)
        if not key.strip() or not model.strip() or not label.strip():
            raise ValueError("模型、名称和凭据不能为空")
        with self.connect() as db:
            return db.execute("INSERT INTO profiles(tenant,label,model,endpoint,credential) VALUES(?,?,?,?,?)",
                              (tenant,label,model,endpoint,self.cipher.encrypt(key.strip().encode()))).lastrowid

    def list(self, tenant):
        with self.connect() as db:
            return [dict(r) for r in db.execute("SELECT p.id,label,model,endpoint,status,probe,"
                      "coalesce(d.profile=p.id,0) AS is_default FROM profiles p LEFT JOIN defaults d "
                      "ON d.tenant=p.tenant WHERE p.tenant=? ORDER BY p.id",(tenant,))]

    def row(self, tenant, ident):
        with self.connect() as db:
            row=db.execute("SELECT * FROM profiles WHERE id=? AND tenant=?",(ident,tenant)).fetchone()
            if not row:
                raise KeyError("Unknown model profile")
            return row

    def new_revision(self, tenant, ident, label, model, endpoint, key):
        previous = self.row(tenant, ident)
        if not key:
            if previous["endpoint"] != endpoint:
                raise ValueError("更换端点时必须重新输入凭据")
            key = self.cipher.decrypt(previous["credential"]).decode()
        return self.add(tenant, label, model, endpoint, key)

    def delete_draft(self, tenant, ident):
        with self.connect() as db:
            row = db.execute("DELETE FROM profiles WHERE tenant=? AND id=? AND status='draft'", (tenant, ident))
            if row.rowcount != 1:
                raise ValueError("只能移除本站尚未启用的草稿")

    async def probe(self,tenant,ident):
        row=self.row(tenant,ident)
        api_key=self.cipher.decrypt(row["credential"]).decode()
        verdict = await self.check_connection(row["endpoint"], row["model"], api_key)
        with self.connect() as db:
            db.execute("UPDATE profiles SET probe=? WHERE tenant=? AND id=?", (verdict["result"],tenant,ident))
        return verdict

    async def check_connection(self, endpoint, model, api_key):
        self.validate_endpoint(endpoint)
        try:
            async with AsyncOpenAI(api_key=api_key,base_url=endpoint,timeout=20,max_retries=0) as client:
                reply=await client.chat.completions.create(model=model,messages=[
                    {"role":"user","content":"Use the site_connection_check tool."}],
                    tools=[{"type":"function","function":{"name":"site_connection_check","parameters":{
                        "type":"object","properties":{},"additionalProperties":False}}}])
            ok=any(c.function.name=="site_connection_check" for c in reply.choices[0].message.tool_calls or [])
            result="tool_call_ok" if ok else "missing_tool_call"
        except Exception as exc:
            ok=False
            result=f"HTTP {exc.status_code}" if hasattr(exc,"status_code") else type(exc).__name__
        return {"ok":ok,"result":result}

    def activate(self,tenant,ident):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT probe,endpoint FROM profiles WHERE tenant=? AND id=?",(tenant,ident)).fetchone()
            if not row or row["probe"]!="tool_call_ok":
                raise ValueError("请先通过工具调用测试")
            self.validate_endpoint(row["endpoint"])
            db.execute("UPDATE profiles SET status='active' WHERE id=?", (ident,))
            db.execute("INSERT INTO defaults VALUES(?,?) ON CONFLICT(tenant) DO UPDATE SET profile=excluded.profile",
                       (tenant,ident))

    def selection(self,tenant,ident=None):
        with self.connect() as db:
            if ident is None:
                row=db.execute("SELECT profile FROM defaults WHERE tenant=?",(tenant,)).fetchone()
                if not row:
                    return None
                ident=row["profile"]
            row=db.execute("SELECT model,endpoint FROM profiles WHERE tenant=? AND id=? AND status='active'",
                           (tenant,ident)).fetchone()
            if not row:
                raise ValueError("此站点没有该启用的模型")
            self.validate_endpoint(row["endpoint"])
            return f"{row['model']}#{ident}"

    def entries(self,bootstrap):
        entries=[next(iter(bootstrap()), {})]
        with self.connect() as db:
            for row in db.execute("SELECT * FROM profiles ORDER BY id"):
                while len(entries)<=row["id"]:
                    entries.append({})
                if row["status"]=="active":
                    try:
                        self.validate_endpoint(row["endpoint"])
                    except ValueError:
                        continue
                    entries[row["id"]]={"model_client_config":{"client_provider":"OpenAI","model_name":row["model"],
                        "api_base":row["endpoint"],"api_key":self.cipher.decrypt(row["credential"]).decode()}}
        return entries

    def legacy_profile(self, tenant, spec, bootstrap, published_model=None) -> int | None:
        client = (spec.get("model") or {}).get("model_client_config") or {}
        original = client.get("api_key")
        if not original:
            return None
        identity = (client.get("model_name"), (client.get("api_base") or "").rstrip("/"))
        with self.connect() as db:
            rows = db.execute("SELECT id,endpoint,credential FROM profiles "
                              "WHERE tenant=? AND model=? AND status='active'", (tenant, identity[0])).fetchall()
        matching = [row for row in rows if row["endpoint"].rstrip("/") == identity[1]]
        initial = next(iter(bootstrap()), {}).get("model_client_config", {})
        initial_matches = (initial.get("model_name"), (initial.get("api_base") or "").rstrip("/")) == identity
        candidates = [row["id"] for row in matching] + ([0] if initial_matches else [])
        _, _, selector = (published_model or "").rpartition("#")
        if selector.isdecimal() and int(selector) in candidates:
            return int(selector)
        exact = [row["id"] for row in matching if self.cipher.decrypt(row["credential"]).decode() == original]
        if len(exact) == 1 and not (initial_matches and initial.get("api_key") == original):
            return exact[0]
        if initial_matches and initial.get("api_key") == original and not exact:
            return 0
        return candidates[0] if len(candidates) == 1 else None

    def active_key(self, tenant, ident, bootstrap) -> str:
        if ident == 0:
            return next(iter(bootstrap()), {})["model_client_config"]["api_key"]
        profile = self.row(tenant, ident)
        if profile["status"] != "active":
            raise ValueError("本案的模型连接不可用")
        return self.cipher.decrypt(profile["credential"]).decode()

    async def rotate(self, tenant, ident, key) -> dict:
        row = self.row(tenant, ident)
        if row["status"] != "active" or not key.strip():
            raise ValueError("仅可为已启用的模型连接轮换有效密钥")
        verdict = await self.check_connection(row["endpoint"], row["model"], key.strip())
        if verdict["ok"]:
            with self.connect() as db:
                changed = db.execute("UPDATE profiles SET credential=? WHERE tenant=? AND id=? "
                                     "AND status='active' AND credential=?",
                                     (self.cipher.encrypt(key.strip().encode()), tenant, ident, row["credential"]))
                if not changed.rowcount:
                    raise ValueError("站点凭据已更改，请重新加载后再试")
        return verdict
