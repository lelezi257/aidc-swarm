"""Publish immutable documents into WorkSwarm's native skill and knowledge formats."""
import difflib
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from pathlib import Path
from contextlib import closing

from filelock import FileLock
from aidc_swarm.host.resource_assembly import InstalledResourceCatalog, publication_digest


class ExperienceLibrary:
    def __init__(self, root: Path):
        self.root = root / "experience"
        self.root.mkdir(parents=True,exist_ok=True)
        self.db = self.root / "index.db"
        self.lock = FileLock(str(self.root / "publish.lock"))
        self.catalog = InstalledResourceCatalog(skills_dir=self.root/"skills",knowledge_root=self.root/"knowledge",
                                               builtin_dir=self.root/"empty")
        with sqlite3.connect(self.db) as db:
            db.execute("CREATE TABLE IF NOT EXISTS library (ref TEXT PRIMARY KEY,tenant TEXT NOT NULL,kind TEXT "
                       "NOT NULL,name TEXT NOT NULL,summary TEXT NOT NULL,source TEXT NOT NULL,digest TEXT NOT NULL)")
            db.execute("CREATE INDEX IF NOT EXISTS experience_tenant_asset ON library(tenant,kind,name)")
            db.execute("CREATE TABLE IF NOT EXISTS experience_catalog (tenant TEXT,kind TEXT,name TEXT,"
                       "revision INTEGER NOT NULL DEFAULT 0, archived INTEGER NOT NULL DEFAULT 0, draft TEXT,origin TEXT,"
                       "PRIMARY KEY(tenant,kind,name))")
            if "origin" not in {col[1] for col in db.execute("PRAGMA table_info(experience_catalog)")}:
                db.execute("ALTER TABLE experience_catalog ADD COLUMN origin TEXT")
            db.execute("CREATE TABLE IF NOT EXISTS experience_content (ref TEXT PRIMARY KEY, content TEXT NOT NULL)")

    def publish(self,tenant,kind,name,summary,source,body, *, metadata=None, origin=None, db=None):
        if db is None:
            with self.lock, closing(sqlite3.connect(self.db)) as conn, conn:
                return self.publish(tenant,kind,name,summary,source,body,metadata=metadata,origin=origin,db=conn)
        if kind not in {"skill","memory"} or not re.fullmatch("[a-z][a-z0-9-]{0,47}",name):
            raise ValueError("类型为 skill 或 memory，名称使用小写字母、数字和连字符")
        if not summary.strip() or not source.strip() or not body.strip():
            raise ValueError("经验需要摘要、来源和正文")
        row = db.execute("SELECT archived FROM experience_catalog WHERE tenant=? AND kind=? AND name=?",
                         (tenant,kind,name)).fetchone()
        if row and row[0]:
            raise ValueError("请先恢复已归档资产")
        tenant_key=hashlib.sha256(tenant.encode()).hexdigest()[:16]
        payload = summary + "\0" + source + "\0" + body
        if metadata:
            payload += "\0" + json.dumps(metadata, sort_keys=True, ensure_ascii=False)
        digest=hashlib.sha256(payload.encode()).hexdigest()
        ref=f"{name}-{tenant_key}-{digest[:16]}"
        if kind=="skill":
            path=self.root/"skills"/ref/"SKILL.md"
            content="---\nname: "+ref+"\ndescription: "+json.dumps(summary,ensure_ascii=False)+"\n---\n\n"+body
        else:
            ref+=".md"
            path=self.root/"knowledge"/ref
            content="# "+name+"\n\n"+summary+"\n\n"+body+"\n\n来源："+source
        if db.execute("SELECT 1 FROM library WHERE ref=?", (ref,)).fetchone():
            return ref
        path.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile("w",dir=path.parent,delete=False,encoding="utf8") as tmp:
            tmp.write(content)
        os.replace(tmp.name,path)
        db.execute("INSERT INTO library VALUES(?,?,?,?,?,?,?)",(ref,tenant,kind,name,summary,source,digest))
        db.execute("INSERT INTO experience_content VALUES(?,?)", (ref, json.dumps({"body":body, **(metadata or {})}, ensure_ascii=False)))
        if origin:
            db.execute("INSERT OR IGNORE INTO experience_catalog(tenant,kind,name,origin) VALUES(?,?,?,?)", (tenant,kind,name,origin))
        return ref

    def index(self,tenant):
        with sqlite3.connect(self.db) as db:
            db.row_factory=sqlite3.Row
            return [dict(r) for r in db.execute("SELECT ref,kind,name,summary,source,digest FROM library WHERE tenant=? "
                                                "ORDER BY rowid DESC",(tenant,))]

    def document(self, tenant: str, ref: str, previous: str | None = None, *, attachment: str | None = None) -> dict:
        with sqlite3.connect(self.db) as db:
            db.row_factory = sqlite3.Row
            def original(key):
                row = db.execute("SELECT ref,kind,name,source,summary FROM library WHERE tenant=? AND ref=?",
                                 (tenant, key)).fetchone()
                if not row:
                    raise KeyError("Unknown experience version")
                path = (self.catalog.skill(key).directory / "SKILL.md" if row["kind"] == "skill"
                        else self.catalog.knowledge(key).path)
                return {**dict(row), "document": path.read_text(encoding="utf-8")}
            target = original(ref)
            content = db.execute("SELECT content FROM experience_content WHERE ref=?", (ref,)).fetchone()
            if content:
                stored = json.loads(content[0])
                target["files"] = sorted(stored.get("files", {}))
                if attachment is not None:
                    if attachment not in stored.get("files", {}):
                        raise KeyError("Unknown experience attachment")
                    return {"ref": ref, "file": attachment, "document": stored["files"][attachment]}
            elif attachment is not None:
                raise KeyError("Unknown experience attachment")
            if previous:
                base = original(previous)
                if (base["kind"], base["name"]) != (target["kind"], target["name"]):
                    raise ValueError("请选择同一份经验的两个版本")
                before = db.execute("SELECT content FROM experience_content WHERE ref=?", (previous,)).fetchone()
                left = base["document"].splitlines() + self._comparison_details(before)
                right = target["document"].splitlines() + self._comparison_details(content)
                target["changes"] = "\n".join(difflib.unified_diff(left, right, fromfile=previous, tofile=ref, lineterm=""))
            return target

    @staticmethod
    def _comparison_details(row):
        if not row:
            return []
        saved = json.loads(row[0])
        detail = [f"{label}: {saved[key]}" for key, label in (("title", "显示名称"), ("scope", "适用范围"),
                  ("tags", "标签"), ("requires", "依赖连接器")) if saved.get(key)]
        for name, text in sorted(saved.get("files", {}).items()):
            detail.extend([f"参考文件: {name}", *text.splitlines()])
        return detail

    @staticmethod
    def references(tool, summary, documents, snapshot):
        """Attribute a native read only if its typed argument matches the published resource."""
        try:
            args = json.loads(summary) if isinstance(summary, str) else summary
        except (ValueError, TypeError):
            return []
        if not isinstance(args, dict) or not snapshot:
            return []
        if tool == "read_case_experience":
            ref = args.get("ref")
            return [ref] if isinstance(ref, str) and ref in documents else []
        if tool == "skill_tool":
            name = args.get("skill_name")
            return [name] if isinstance(name,str) and documents.get(name) == "skill" and name in (snapshot.load_spec().skills or ()) else []
        if tool == "read_file" and snapshot.knowledge_root and isinstance(args.get("file_path"), str):
            path = Path(args["file_path"])
            if path.parent.as_posix() == snapshot.knowledge_root and documents.get(path.name) == "memory":
                return [path.name]
        return []

    @staticmethod
    def eligibility(documents, event, bindings):
        scopes = {item["scope"] for item in event.get("bindings", []) if item.get("scope")}
        labels = event.get("alert", {}).get("labels", {})
        active = set(bindings)
        selected = []
        for document in documents:
            scope_tags = {tag.removeprefix("scope:") for tag in document["tags"] if tag.startswith("scope:")}
            signal_tags = {tag.removeprefix("signal:") for tag in document["tags"] if tag.startswith("signal:")}
            missing = set(document.get("requires", [])) - active
            if missing:
                reason = "本案无权使用依赖连接器 " + "、".join(sorted(missing))
            elif scope_tags and not scopes & scope_tags:
                reason = "与本案已授权对象不符"
            elif signal_tags and labels.get("alertname") not in signal_tags:
                reason = "与本案告警信号不符"
            else:
                reason = ""
            selection = {"eligible": not reason, "reason": reason or
                         ("匹配本案对象或告警信号" if scope_tags or signal_tags else "通用经验，来自本轮员工发布版本")}
            selected.append({**document, **selection})
        return selected

    def candidates(self, tenant, snapshot, office):
        """Read the frozen skill IDs and inventory the actual knowledge copy for this publication."""
        spec = snapshot.load_spec()
        skills = set(spec.skills or ())
        pages = set()
        available = True
        if snapshot.knowledge_root:
            root = office / snapshot.knowledge_root
            # The publication signs the directory digest. Extra files in an old writable
            # office must never enlarge the set of authorized knowledge references.
            if (root.resolve().is_relative_to(office.resolve()) and root.is_dir()
                    and not any(p.is_symlink() for p in root.rglob("*"))
                    and publication_digest(root) == root.name):
                pages = {page.name for page in root.iterdir() if page.is_file() and not page.is_symlink()}
            else:
                available = False
        refs = skills | pages
        if not refs:
            return {"documents": [], "knowledge_copy_available": available}
        with closing(sqlite3.connect(self.db)) as db:
            db.row_factory = sqlite3.Row
            selected = [dict(d) for d in db.execute(
                "WITH versions AS (SELECT l.*, row_number() OVER(PARTITION BY kind,name ORDER BY l.rowid) AS number "
                "FROM library l WHERE tenant=?) "
                "SELECT v.*, COALESCE(json_extract(c.content,'$.title'),v.name) AS title, "
                "COALESCE(json_extract(c.content,'$.scope'),'') AS scope, "
                "COALESCE(json_extract(c.content,'$.tags'),'[]') AS tags, "
                "COALESCE(json_extract(c.content,'$.requires'),'[]') AS requires "
                "FROM versions v LEFT JOIN experience_content c USING(ref)", (tenant,))
                if d["ref"] in (skills if d["kind"] == "skill" else pages)]
        for item in selected:
            item["tags"] = json.loads(item["tags"])
            item["requires"] = json.loads(item["requires"])
        return {"documents": selected, "knowledge_copy_available": available}

    def select(self,tenant,refs):
        with closing(sqlite3.connect(self.db)) as db:
            visible = dict(db.execute("SELECT l.ref,l.kind FROM library l LEFT JOIN experience_catalog a "
                "ON (l.tenant,l.kind,l.name)=(a.tenant,a.kind,a.name) "
                "WHERE l.tenant=? AND COALESCE(a.archived,0)=0", (tenant,)))
        if any(r not in visible for r in refs):
            raise ValueError("经验未在本站发布")
        return {"skills":tuple(r for r in refs if visible[r]=="skill"),
                "knowledge":tuple(r for r in refs if visible[r]=="memory")}
