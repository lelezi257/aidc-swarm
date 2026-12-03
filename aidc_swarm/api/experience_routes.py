from __future__ import annotations
import re
import json
from dataclasses import replace
from fastapi import Depends, FastAPI, HTTPException, Request
from aidc_swarm.host.models import ColleagueSettings, CapabilitySelection, PersistentAgentError
from aidc_swarm.api.schemas import Document


def register(app, *, case_access, experience_selection, ledger, library, principal, roles, service):
    @app.get("/api/library")
    def library_index(t=Depends(roles("admin","edit","view"))):
        return library.index(t)

    @app.get("/api/library/{ref}")
    def library_document(ref: str, previous: str | None = None, t=Depends(roles("admin"))):
        try:
            return library.document(t, ref, previous)
        except KeyError as exc:
            raise HTTPException(404) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/api/cases/{case_id}/experience-drafts")
    def propose_experience(case_id:str, body:Document, person=Depends(principal)):
        case_access(person,case_id,edit=True)
        if body.kind not in {"skill","memory"} or not re.fullmatch("[a-z][a-z0-9-]{0,47}",body.name):
            raise HTTPException(422,"请选择经验类型，并填写英文短名称")
        with ledger.transaction() as store:
            source=ledger.closure(store,case_id)
            if not source:
                raise HTTPException(409,"须先取得已归档报告")
            data=body.model_dump()|{"source":case_id+"#event-"+str(source),"author":person["id"]}
            key=ledger.key(case_id,json.dumps(data,sort_keys=True))
            previous=store.execute("SELECT seq FROM events WHERE case_id=? AND kind='experience.drafted' AND json_extract(payload,'$.key')=?",(case_id,key)).fetchone()
            seq=previous[0] if previous else ledger.event(store,case_id,ledger.key(case_id,"intake"),"experience.drafted",data|{"key":key})
        return {"draft":seq}

    @app.post("/api/cases/{case_id}/experience-drafts/{seq}/publish")
    def publish_experience_draft(case_id:str,seq:int, t=Depends(roles("admin")),person=Depends(principal)):
        case_access(person,case_id)
        with ledger.transaction() as store:
            previous=store.execute("SELECT payload FROM events WHERE case_id=? AND kind='experience.published' AND json_extract(payload,'$.draft')=?",(case_id,seq)).fetchone()
            if previous:
                return json.loads(previous[0])
            row=store.execute("SELECT payload FROM events WHERE case_id=? AND seq=? AND kind='experience.drafted'",(case_id,seq)).fetchone()
            if not row:
                raise HTTPException(404)
            doc=json.loads(row[0])
            ref=library.publish(t,**{k:doc[k] for k in ("kind","name","summary","source","body")})
            data={"ref":ref,"draft":seq,"reviewer":person["id"]}
            ledger.event(store,case_id,ledger.key(case_id,"intake"),"experience.published",data)
            return data

    @app.post("/api/library")
    def publish_doc(body: Document,t=Depends(roles("admin"))):
        try:
            return {"ref":library.publish(t,body.kind,body.name,body.summary,body.source,body.body)}
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from exc

    @app.get("/api/team/{agent}/experience")
    def employee_experience(agent: str, t=Depends(roles("admin"))):
        return experience_selection(t, agent)

    @app.put("/api/team/{agent}/experience")
    def bind_experience(agent: str, refs: list[str], revision: int | None = None, t=Depends(roles("admin"))):
        current = experience_selection(t, agent)
        if revision is not None and revision != current["revision"]:
            raise HTTPException(409, "员工配置已更新，请重新载入")
        try:
            bindings = library.select(t, refs)
            settings = service.read_settings(t, agent)
            service.update_settings(t, agent, replace(settings, capabilities=replace(settings.capabilities, **bindings)),
                                    expected_revision=current["revision"])
            service.publish(t, agent, expected_revision=current["revision"] + 1)
        except PersistentAgentError as exc:
            raise HTTPException(409, exc.code) from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        return experience_selection(t, agent)
