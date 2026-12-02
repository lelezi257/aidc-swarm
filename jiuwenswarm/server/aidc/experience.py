"""Publish immutable documents into WorkSwarm's native skill and knowledge formats."""
import hashlib
import os
import re
import sqlite3
import tempfile
from pathlib import Path

from jiuwenswarm.server.jiuwenmate.resource_assembly import InstalledResourceCatalog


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
            import json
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

    def select(self,tenant,refs):
        visible={r["ref"]:r["kind"] for r in self.index(tenant)}
        if any(r not in visible for r in refs):
            raise ValueError("经验未在本站发布")
        return {"skills":tuple(r for r in refs if visible[r]=="skill"),
                "knowledge":tuple(r for r in refs if visible[r]=="memory")}
