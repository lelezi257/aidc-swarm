"""Publish immutable documents into WorkSwarm's native skill and knowledge formats."""
import difflib
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from pathlib import Path

from aidc_swarm.host.resource_assembly import InstalledResourceCatalog, publication_digest


class ExperienceLibrary:
    def __init__(self, root: Path):
        self.root = root / "experience"
        self.root.mkdir(parents=True,exist_ok=True)
        self.db = self.root / "index.db"
        self.catalog = InstalledResourceCatalog(skills_dir=self.root/"skills",knowledge_root=self.root/"knowledge",
                                               builtin_dir=self.root/"empty")
        with sqlite3.connect(self.db) as db:
            db.execute("CREATE TABLE IF NOT EXISTS library (ref TEXT PRIMARY KEY,tenant TEXT NOT NULL,kind TEXT "
                       "NOT NULL,name TEXT NOT NULL,summary TEXT NOT NULL,source TEXT NOT NULL,digest TEXT NOT NULL)")

    def publish(self,tenant,kind,name,summary,source,body):
        if kind not in {"skill","memory"} or not re.fullmatch("[a-z][a-z0-9-]{0,47}",name):
            raise ValueError("类型为 skill 或 memory，名称使用小写字母、数字和连字符")
        if not summary.strip() or not source.strip() or not body.strip():
            raise ValueError("经验需要摘要、来源和正文")
        tenant_key=hashlib.sha256(tenant.encode()).hexdigest()[:16]
        digest=hashlib.sha256((summary+"\0"+source+"\0"+body).encode()).hexdigest()
        ref=f"{name}-{tenant_key}-{digest[:16]}"
        if kind=="skill":
            path=self.root/"skills"/ref/"SKILL.md"
            content="---\nname: "+ref+"\ndescription: "+json.dumps(summary,ensure_ascii=False)+"\n---\n\n"+body
        else:
            ref+=".md"
            path=self.root/"knowledge"/ref
            content="# "+name+"\n\n"+summary+"\n\n"+body+"\n\n来源："+source
        path.parent.mkdir(parents=True,exist_ok=True)
        with tempfile.NamedTemporaryFile("w",dir=path.parent,delete=False,encoding="utf8") as tmp:
            tmp.write(content)
        os.replace(tmp.name,path)
        with sqlite3.connect(self.db) as db:
            db.execute("INSERT OR IGNORE INTO library VALUES(?,?,?,?,?,?,?)",(ref,tenant,kind,name,summary,source,digest))
        return ref

    def index(self,tenant):
        with sqlite3.connect(self.db) as db:
            db.row_factory=sqlite3.Row
            return [dict(r) for r in db.execute("SELECT ref,kind,name,summary,source,digest FROM library WHERE tenant=? "
                                                "ORDER BY rowid DESC",(tenant,))]

    def document(self, tenant: str, ref: str, previous: str | None = None) -> dict:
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
            if previous:
                base = original(previous)
                if (base["kind"], base["name"]) != (target["kind"], target["name"]):
                    raise ValueError("请选择同一份经验的两个版本")
                target["changes"] = "\n".join(difflib.unified_diff(base["document"].splitlines(),
                    target["document"].splitlines(), fromfile=previous, tofile=ref, lineterm=""))
            return target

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
        selected = [d for d in self.index(tenant) if d["ref"] in (skills if d["kind"] == "skill" else pages)]
        return {"documents": selected, "knowledge_copy_available": available}

    def select(self,tenant,refs):
        visible={r["ref"]:r["kind"] for r in self.index(tenant)}
        if any(r not in visible for r in refs):
            raise ValueError("经验未在本站发布")
        return {"skills":tuple(r for r in refs if visible[r]=="skill"),
                "knowledge":tuple(r for r in refs if visible[r]=="memory")}
