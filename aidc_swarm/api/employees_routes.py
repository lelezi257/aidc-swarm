from __future__ import annotations
from aidc_swarm.config import initial_model_name
import os
from dataclasses import replace
from fastapi import Depends, FastAPI, HTTPException, Request
from aidc_swarm.host.models import ColleagueSettings, CapabilitySelection, PersistentAgentError
from aidc_swarm.agents.identity import CHIEF, PERSONA
from aidc_swarm.api.schemas import Employee, ModelCredential, ModelInput, WorkerRole


def register(app, *, library, profiles, published_team, roles, selection, service, specialist, worker_persona):
    @app.get("/api/models")
    def model_list(t=Depends(roles("admin","edit","view"))):
        return {"bootstrap":initial_model_name(),"profiles":profiles.list(t)}

    @app.post("/api/models")
    def add_model(body: ModelInput,t=Depends(roles("admin"))):
        try:
            return {"id":profiles.add(t,body.label,body.model,body.endpoint,body.api_key.get_secret_value())}
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from exc

    @app.post("/api/models/{ident}/revisions")
    def revise_model(ident: int, body: ModelInput, t=Depends(roles("admin"))):
        try:
            return {"id":profiles.new_revision(t,ident,body.label,body.model,body.endpoint,body.api_key.get_secret_value())}
        except KeyError as exc:
            raise HTTPException(404) from exc
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from exc

    @app.post("/api/models/{ident}/credential")
    async def rotate_credential(ident: int, body: ModelCredential, t=Depends(roles("admin"))):
        try:
            return await profiles.rotate(t, ident, body.api_key.get_secret_value())
        except KeyError as exc:
            raise HTTPException(404) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/models/{ident}/discard")
    def discard_model(ident: int, t=Depends(roles("admin"))):
        try:
            profiles.delete_draft(t,ident)
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc
        return {"removed":True}

    @app.post("/api/models/validate")
    async def validate_draft(body: ModelInput, t=Depends(roles("admin"))):
        try:
            return await profiles.check_connection(body.endpoint, body.model, body.api_key.get_secret_value())
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from exc

    @app.post("/api/models/{ident}/probe")
    async def probe_model(ident: int,t=Depends(roles("admin"))):
        try:
            return await profiles.probe(t,ident)
        except KeyError as exc:
            raise HTTPException(404) from exc

    @app.post("/api/models/{ident}/activate")
    def activate_model(ident: int,t=Depends(roles("admin"))):
        try:
            profiles.activate(t,ident)
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc
        return {"active":True}

    @app.post("/api/team/{agent}/model/{profile_id}")
    def publish_employee_model(agent: str, profile_id: int, t=Depends(roles("admin"))):
        if agent not in {worker.agent_id for worker in service.list_colleagues(t)}:
            raise HTTPException(404)
        chosen = selection(t, profile_id)
        version = service.publish(t, agent, replace_model=chosen.model)
        return {"version": version.config_version, "model": chosen.model}

    @app.get("/api/team")
    def team(t=Depends(roles("admin","edit","view"))):
        return published_team(t)

    @app.post("/api/team/{agent}/role")
    def update_worker(agent: str, body: WorkerRole, t=Depends(roles("admin"))):
        specialist(t, agent)
        settings = service.read_settings(t, agent)
        try:
            service.update_settings(t, agent, replace(settings, name=body.name, description=body.specialty,
                                    persona=worker_persona(body.specialty)), expected_revision=body.revision)
            service.publish(t, agent, expected_revision=body.revision + 1)
        except PersistentAgentError as exc:
            raise HTTPException(409, exc.code) from exc
        return specialist(t, agent)

    @app.post("/api/team/{agent}/availability")
    def worker_availability(agent: str, enabled: bool, t=Depends(roles("admin"))):
        specialist(t, agent)
        service.set_enabled(t, agent, enabled=enabled)
        return {"enabled": enabled}

    @app.post("/api/team/chief")
    def init_chief(t=Depends(roles("admin"))):
        for w in service.list_colleagues(t):
            if w.source_template_id == CHIEF:
                return {"id": w.agent_id}
        w = service.create_colleague(t, ColleagueSettings(name="HyperAgent", persona=PERSONA, capabilities=selection(t)),
                                     source_template_id=CHIEF, unique_source=True)
        return {"id": w.agent_id}

    @app.post("/api/team")
    def worker(body: Employee,t=Depends(roles("admin"))):
        try:
            with library.lock:
                capabilities = replace(selection(t, body.model_profile), **library.select(t, body.experience))
                person = service.create_colleague(t, ColleagueSettings(name=body.name, description=body.specialty,
                    capabilities=capabilities, persona=worker_persona(body.specialty)))
                return {"id": person.agent_id}
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
