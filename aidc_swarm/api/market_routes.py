"""Administer the station asset catalogue without changing an existing employee release."""
from typing import Literal

from fastapi import Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from aidc_swarm.agents.experience_market import AssetContent, Conflict, ExperienceMarket
from aidc_swarm.agents.experience_packages import MAX_ASSETS, MAX_PACKAGE, pack, parse_uploads
from aidc_swarm.site.connectors import configured


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class Draft(Input):
    asset: AssetContent
    revision: str | None = Field(default=None, max_length=200)


class Transition(Input):
    operation: Literal["publish", "install", "discard", "archive", "restore"]
    revision: str = Field(max_length=200)


class Upload(Input):
    name: str = Field(min_length=1, max_length=240)
    content: str = Field(max_length=(MAX_PACKAGE + 2) // 3 * 4)


class Preflight(Input):
    files: list[Upload] = Field(min_length=1, max_length=MAX_ASSETS)


class ImportEntry(Draft):
    action: Literal["new", "version", "copy", "skip"]


class Import(Input):
    entries: list[ImportEntry] = Field(min_length=1, max_length=MAX_ASSETS)


class Export(Input):
    keys: list[str] = Field(min_length=1, max_length=MAX_ASSETS)


def register(app, *, library, roles, principal, employees):
    market = ExperienceMarket(library)

    def usages(tenant, refs):
        result = []
        for person in employees.list(tenant):
            if person.hidden:
                continue
            snapshot = person.published_settings
            current = set(snapshot.capabilities.skills + snapshot.capabilities.knowledge) if snapshot else set()
            pending = set(person.settings.capabilities.skills + person.settings.capabilities.knowledge) - current
            if (current | pending) & refs:
                result.append({"agent": person.agent_id, "name": person.settings.name,
                               "version": person.current_version, "refs": sorted(current & refs),
                               "pending": sorted(pending & refs)})
        return result

    def detail(t, key, *, manage):
        data = market.detail(t, key, manage=manage)
        if manage:
            data["usages"] = usages(t, {row["ref"] for row in data["versions"]})
            data["missing_requires"] = sorted(set(data["requires"]) - configured(t).keys())
        return data

    def translate(fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except KeyError as exc:
            raise HTTPException(404, "资产不存在") from exc
        except Conflict as exc:
            raise HTTPException(409, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.get("/api/experience/assets")
    def assets(t=Depends(roles("admin", "edit", "view")), person=Depends(principal)):
        return translate(market.index, t, manage=person["role"] == "admin")

    @app.get("/api/experience/assets/{key}")
    def asset(key: str, t=Depends(roles("admin", "edit", "view")), person=Depends(principal)):
        return translate(detail, t, key, manage=person["role"] == "admin")

    @app.post("/api/experience/drafts")
    def draft(body: Draft, t=Depends(roles("admin"))):
        return translate(market.draft, t, body.asset, body.revision)

    @app.post("/api/experience/assets/{key}/transition")
    def transition(key: str, body: Transition, t=Depends(roles("admin"))):
        return translate(market.change, t, key, body.operation, body.revision, usages=lambda refs: usages(t, refs))

    @app.post("/api/experience/import/preview")
    def preflight(body: Preflight, t=Depends(roles("admin"))):
        if sum(len(item.content) for item in body.files) > (MAX_PACKAGE + 2) // 3 * 4 + MAX_ASSETS * 4:
            raise HTTPException(422, "导入数据过大")
        docs = translate(parse_uploads, body.files)
        return translate(market.preview, t, docs)

    @app.post("/api/experience/import")
    def import_package(body: Import, t=Depends(roles("admin"))):
        if sum(len(item.asset.model_dump_json().encode()) for item in body.entries) > MAX_PACKAGE * 2:
            raise HTTPException(422, "导入数据过大")
        return translate(market.import_documents, t, [(item.asset, item.action, item.revision) for item in body.entries])

    @app.post("/api/experience/export")
    def export_package(body: Export, t=Depends(roles("admin"))):
        documents = translate(market.export, t, body.keys)
        if sum(len(item.model_dump_json().encode()) for item in documents) > MAX_PACKAGE:
            raise HTTPException(422, "导出数据过大，请缩小选中范围")
        return Response(pack(documents), media_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="aidc-assets.zip"', "Cache-Control": "no-store"})
