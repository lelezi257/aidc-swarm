"""Web endpoints for station configuration and actual connector inventory."""
import asyncio

from fastapi import Depends, HTTPException

from aidc_swarm.site import initialization, starter_assets, tool_categories
from aidc_swarm.site.connectors import configured


def register(app, *, admission, station, principal, roles):
    @app.get("/api/site/initialization")
    def read(t=Depends(roles("admin"))):
        return station.read(t)

    @app.post("/api/site/initialization")
    async def apply(body: initialization.Template, t=Depends(roles("admin")), person=Depends(principal)):
        try:
            return await station.apply(t, person["id"], body)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/site/initialization/connector")
    async def connector(body: initialization.Template, t=Depends(roles("admin")), person=Depends(principal)):
        try:
            return await station.apply(t, person["id"], body, single=True)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/site/starter-assets")
    def assets(t=Depends(roles("admin", "edit", "view"))):
        return list(starter_assets.documents().values())

    @app.get("/api/site/workspace")
    def workspace(t=Depends(roles("admin", "edit", "view"))):
        return overview(t)

    @app.post("/api/site/workspace/refresh")
    async def refresh(t=Depends(roles("admin"))):
        async with asyncio.TaskGroup() as group:
            for name, config in configured(t).items():
                group.create_task(station.health.sample(t, name, config))
        return overview(t)

    @app.post("/api/site/workspace/{server}/suggest-category")
    async def suggest_category(server: str, body: tool_categories.CategoryChange, t=Depends(roles("admin"))):
        try:
            _, tool = await tool_categories.active_tool(t, server, body.tool)
            return {"category": await tool_categories.suggest(station.profiles, t, tool)}
        except KeyError as exc:
            raise HTTPException(404, "连接器或工具已不存在") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        except Exception as exc:
            raise HTTPException(502, "工具分类暂时不可用") from exc

    @app.post("/api/site/workspace/{server}/category")
    async def save_category(server: str, body: tool_categories.CategoryChange, t=Depends(roles("admin"))):
        try:
            version, _ = await tool_categories.active_tool(t, server, body.tool)
        except KeyError as exc:
            raise HTTPException(404, "连接器或工具已不存在") from exc
        except Exception as exc:
            raise HTTPException(502, "无法确认当前工具目录") from exc
        station.health.set_category(t, server, version, body.tool, body.category)
        return overview(t)

    def overview(tenant):
        config = initialization.policy(tenant)
        alerts = initialization.alert_activity(station.path, tenant)
        observations = [
            {"source": row["source"], "status": "resolved" if row["resolved"] else row["mode"],
             "at": row["created_at"]}
            for row in admission.recent(tenant) if not row["case_id"]
        ]
        latest = max([*alerts, *observations], key=lambda row: row["at"], default=None)
        return {"connectors": station.health.workspace(tenant), "alert": {
            "enabled": config["ingress"]["enabled"] if config else
            ("chief" in station.team_ids(tenant) and
             any(p["tenant"] == tenant and p["role"] == "alert" for p in station.members())),
            "received": len(alerts) + len(observations), "latest": latest,
        }}
