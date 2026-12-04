"""Station-owned catalogue and drafts over immutable employee resources."""
from contextlib import closing, contextmanager
import json
import re
import sqlite3

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from aidc_swarm.site import starter_assets


KEY = r"^[a-z][a-z0-9-]{0,47}$"
MAX_TEXT = 96_000
MAX_FILES = 20


class Conflict(ValueError):
    pass


class AssetContent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: str = Field(pattern="^(skill|memory)$")
    name: str = Field(pattern=KEY)
    title: str = Field(default="", max_length=120)
    summary: str = Field(min_length=1, max_length=1500)
    source: str = Field(min_length=1, max_length=1000)
    scope: str = Field(default="", max_length=1500)
    tags: list[str] = Field(default_factory=list, max_length=16)
    requires: list[str] = Field(default_factory=list, max_length=20)
    body: str = Field(min_length=1, max_length=MAX_TEXT)
    files: dict[str, str] = Field(default_factory=dict, max_length=MAX_FILES)

    @field_validator("title", "summary", "source", "scope", "body")
    @classmethod
    def clean_text(cls, value: str) -> str:
        if "\0" in value:
            raise ValueError("资产须使用文本")
        return value.strip()

    @model_validator(mode="after")
    def validate_fields(self):
        if not self.body or not self.summary or not self.source:
            raise ValueError("请填写摘要、来源和正文")
        if any(not value.strip() or len(value) > 96 or "\0" in value for value in self.tags + self.requires):
            raise ValueError("每个标签与依赖应为 1 到 96 个字符")
        if sum(len(value) for value in self.files.values()) > MAX_TEXT * 2:
            raise ValueError("参考文件合计过大")
        for name, content in self.files.items():
            if (len(name) > 160 or not re.fullmatch(r"(?:references|scripts|assets)/[\w./ -]+", name)
                    or any(part in {"", ".", ".."} for part in name.split("/")) or "\0" in content):
                raise ValueError("参考文件须为 references、scripts 或 assets 下的文本文件")
        return self


def asset_key(kind: str, name: str) -> str:
    return kind + ":" + name


def split_key(key: str) -> tuple[str, str]:
    kind, _, name = key.partition(":")
    if kind not in {"skill", "memory"} or not re.fullmatch(KEY, name):
        raise KeyError("Unknown asset")
    return kind, name


def portable(content: AssetContent) -> dict:
    return content.model_dump(exclude={"kind", "name", "summary", "source", "body"}, exclude_defaults=True)


def builtin_content(row: dict) -> AssetContent:
    return AssetContent(kind=row["kind"], name=row["id"], title=row["title"], summary=row["summary"],
                        source=row["source"], body=row["body"])


class ExperienceMarket:
    def __init__(self, library):
        self.library = library
        self.builtins = {asset_key(row["kind"], row["id"]): row for row in starter_assets.documents().values()}

    @contextmanager
    def connection(self):
        with closing(sqlite3.connect(self.library.db)) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    def _versions(self, db, tenant: str, kind: str, name: str):
        return list(db.execute("SELECT l.*,c.content FROM library l LEFT JOIN experience_content c USING(ref) "
                               "WHERE tenant=? AND kind=? AND name=? ORDER BY l.rowid DESC", (tenant, kind, name)))

    def _record(self, db, tenant: str, key: str):
        kind, name = split_key(key)
        row = db.execute("SELECT * FROM experience_catalog WHERE tenant=? AND kind=? AND name=?",
                         (tenant, kind, name)).fetchone()
        return row, self._versions(db, tenant, kind, name), self.builtins.get(key)

    def _content(self, tenant: str, version, builtin=None) -> AssetContent:
        if version["content"]:
            data = json.loads(version["content"])
        else:
            raw = self.library.document(tenant, version["ref"])["document"]
            if version["kind"] == "skill":
                body = raw.split("\n---\n\n", 1)[-1]
            else:
                head = f"# {version['name']}\n\n{version['summary']}\n\n"
                body = raw.removeprefix(head).removesuffix("\n\n来源：" + version["source"])
            data = {"body": body}
        if builtin:
            data.setdefault("title", builtin["title"])
        return AssetContent(kind=version["kind"], name=version["name"], summary=version["summary"],
                            source=version["source"], **data)

    @staticmethod
    def _origin(source: str) -> str:
        if re.match(r"^OPS-[\w-]+#event-\d+", source):
            return "case"
        return "import" if source.startswith("文件 · ") else "site"

    def _describe(self, tenant: str, key: str, record, *, detail=False, manage=False):
        row, versions, builtin = record
        if not (row or versions or builtin):
            raise KeyError(key)
        draft = json.loads(row["draft"]) if row and row["draft"] else None
        if not (manage or versions or builtin):
            raise KeyError(key)
        latest = versions[0] if versions else None
        if draft and manage:
            selected = AssetContent.model_validate(draft)
        elif latest and not detail:
            extra = json.loads(latest["content"] or "{}")
            selected = AssetContent(kind=latest["kind"], name=latest["name"], summary=latest["summary"],
                source=latest["source"], title=extra.get("title", builtin["title"] if builtin else ""),
                tags=extra.get("tags", []), scope=extra.get("scope", ""), requires=extra.get("requires", []), body=".")
        else:
            selected = self._content(tenant, latest, builtin) if latest else builtin_content(builtin) if builtin else None
        if selected is None:
            raise KeyError(key)
        result = selected.model_dump(exclude={"body", "files"}) | {
            "id": key, "origin": "builtin" if builtin else (row["origin"] if row and row["origin"] else self._origin(selected.source)),
            "archived": bool(row and row["archived"]), "has_draft": bool(draft and manage),
            "latest": latest["ref"] if latest else None,
            "version": len(versions), "builtin_version": builtin["version"] if builtin else None,
            "revision": f"{row['revision'] if row else 0}:{latest['ref'] if latest else ''}",
        }
        if detail:
            result["versions"] = [{"ref": v["ref"], "number": len(versions)-i, "source": v["source"]}
                                  for i, v in enumerate(versions)]
            if manage or builtin and not latest:
                result["body"] = selected.body
                result["files"] = selected.files
        return result

    def index(self, tenant: str, *, manage: bool) -> list[dict]:
        with self.connection() as db:
            catalog = {asset_key(r["kind"], r["name"]): r for r in db.execute(
                "SELECT kind,name,revision,archived,origin,json_set(json_remove(draft,'$.files'),'$.body','.') AS draft "
                "FROM experience_catalog WHERE tenant=?", (tenant,))}
            published: dict[str, list] = {}
            for item in db.execute("SELECT l.*,json_remove(c.content,'$.body','$.files') AS content FROM library l "
                                   "LEFT JOIN experience_content c USING(ref) WHERE tenant=? ORDER BY l.rowid DESC", (tenant,)):
                published.setdefault(asset_key(item["kind"], item["name"]), []).append(item)
            result = []
            for key in dict.fromkeys([*self.builtins, *catalog, *published]):
                try:
                    record = catalog.get(key), published.get(key, []), self.builtins.get(key)
                    result.append(self._describe(tenant, key, record, manage=manage))
                except KeyError:
                    continue
            return result

    def detail(self, tenant: str, key: str, *, manage: bool) -> dict:
        with self.connection() as db:
            return self._describe(tenant, key, self._record(db, tenant, key), detail=True, manage=manage)

    @staticmethod
    def _update(db, tenant: str, kind: str, name: str, *, draft=None, archived=False, origin=None):
        db.execute("INSERT INTO experience_catalog(tenant,kind,name,revision,archived,draft,origin) VALUES(?,?,?,1,?,?,?) "
                   "ON CONFLICT(tenant,kind,name) DO UPDATE SET revision=revision+1, archived=excluded.archived, draft=excluded.draft",
                   (tenant, kind, name, int(archived), json.dumps(draft, ensure_ascii=False) if draft is not None else None, origin))

    @staticmethod
    def _check(record, revision: str | None):
        row, versions, _ = record
        actual = f"{row['revision'] if row else 0}:{versions[0]['ref'] if versions else ''}"
        if revision != actual:
            raise Conflict("此资产已变更，请重新载入后再操作")

    def _save_draft(self, db, tenant: str, content: AssetContent, revision: str | None, *, origin="site"):
        key = asset_key(content.kind, content.name)
        row, versions, builtin = self._record(db, tenant, key)
        if builtin or row and row["archived"]:
            raise Conflict("请复制内置资产，或先恢复已归档的资产")
        if row or versions:
            self._check((row, versions, builtin), revision)
        elif revision is not None:
            raise Conflict("此资产已不存在，请重新载入")
        if versions and not row:
            origin = self._origin(versions[0]["source"])
        self._update(db, tenant, content.kind, content.name, draft=content.model_dump(), origin=origin)
        return self._describe(tenant, key, self._record(db, tenant, key), detail=True, manage=True)

    def draft(self, tenant: str, content: AssetContent, revision: str | None):
        with self.library.lock, self.connection() as db:
            return self._save_draft(db, tenant, content, revision)

    def _release(self, db, tenant: str, content: AssetContent):
        return self.library.publish(tenant, content.kind, content.name, content.summary, content.source,
                                    content.body, metadata=portable(content), db=db)

    def change(self, tenant: str, key: str, operation: str, revision: str, *, usages=None):
        kind, name = split_key(key)
        with self.library.lock, self.connection() as db:
            record = self._record(db, tenant, key)
            row, versions, builtin = record
            if not (row or versions or builtin):
                raise KeyError(key)
            self._check(record, revision)
            draft = row["draft"] if row else None
            archived = bool(row and row["archived"])
            if operation == "publish" and draft and not archived:
                self._release(db, tenant, AssetContent.model_validate_json(draft))
                self._update(db, tenant, kind, name)
            elif operation == "install" and builtin:
                doc = builtin_content(builtin)
                self.library.publish(tenant, doc.kind, doc.name, doc.summary, doc.source, doc.body, db=db)
            elif operation == "discard" and draft:
                if not versions:
                    db.execute("DELETE FROM experience_catalog WHERE tenant=? AND kind=? AND name=?", (tenant, kind, name))
                    return {"deleted": True}
                self._update(db, tenant, kind, name)
            elif operation == "archive" and not (builtin or archived or draft) and versions:
                if usages and usages({v["ref"] for v in versions}):
                    raise Conflict("仍有员工引用此资产。请先解除引用或替换版本")
                self._update(db, tenant, kind, name, archived=True)
            elif operation == "restore" and archived:
                self._update(db, tenant, kind, name)
            else:
                raise Conflict("当前状态无法执行此操作")
            return self._describe(tenant, key, self._record(db, tenant, key), detail=True, manage=True)

    def preview(self, tenant: str, documents: list[AssetContent]) -> list[dict]:
        with self.connection() as db:
            return [self._preview_one(db, tenant, doc) for doc in documents]

    def _preview_one(self, db, tenant: str, doc: AssetContent):
        key = asset_key(doc.kind, doc.name)
        record = self._record(db, tenant, key)
        row, versions, builtin = record
        status = "new"
        revision = None
        if row or versions or builtin:
            item = self._describe(tenant, key, record, manage=True)
            revision = item["revision"]
            duplicate = (row and row["draft"] and doc == AssetContent.model_validate_json(row["draft"])) or any(
                doc == self._content(tenant, version, builtin) for version in versions)
            status = "duplicate" if duplicate else "copy_only" if builtin or item["archived"] else "conflict"
        return {"asset": doc.model_dump(), "status": status, "revision": revision}

    def import_documents(self, tenant: str, entries: list[tuple[AssetContent, str, str | None]]):
        result = []
        with self.library.lock, self.connection() as db:
            for content, action, revision in entries:
                if action == "skip":
                    continue
                preview = self._preview_one(db, tenant, content)
                if preview["status"] == "duplicate" and action != "copy":
                    continue
                if action == "copy":
                    base = content.name[:36]
                    for number in range(1, 101):
                        name = f"{base}-copy-{number}"
                        if not any(self._record(db, tenant, asset_key(content.kind, name))):
                            content = content.model_copy(update={"name": name, "title": (content.title or content.name)[:110]+" · 副本"})
                            break
                    else:
                        raise Conflict("副本名称冲突，请修改名称")
                    revision = None
                elif (action == "new" and preview["status"] != "new" or
                      action == "version" and preview["status"] != "conflict"):
                    raise Conflict("导入目标已变更，请重新预览")
                result.append(self._save_draft(db, tenant, content, revision, origin="import"))
        return result

    def export(self, tenant: str, keys: list[str]) -> list[AssetContent]:
        with self.connection() as db:
            result = []
            for key in dict.fromkeys(keys):
                row, versions, builtin = self._record(db, tenant, key)
                if versions:
                    result.append(self._content(tenant, versions[0], builtin))
                elif builtin:
                    result.append(builtin_content(builtin))
                elif row and row["draft"]:
                    result.append(AssetContent.model_validate_json(row["draft"]))
                else:
                    raise KeyError(key)
            return result
