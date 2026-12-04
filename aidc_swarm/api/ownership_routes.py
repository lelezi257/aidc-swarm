from __future__ import annotations
from fastapi import Depends, FastAPI, HTTPException, Request
from aidc_swarm.api.schemas import Handoff, Input


def register(app, *, actions, case_access, case_rights, ledger, members, principal, roles):
    @app.get("/api/cases/{case_id}/access")
    def access_info(case_id: str, person=Depends(principal)):
        rights=case_rights(person,case_id)
        if rights["manage"]:
            rights["handoff_candidates"]=ledger.handoff_candidates(case_id, [m for m in members() if m["tenant"]==person["tenant"]
                                         and m["role"] in {"admin","edit"} and m["id"]!=person["id"]])
        return rights

    @app.get("/api/cases/{case_id}/assignments")
    def assignments(case_id: str, person=Depends(principal)):
        tenant = case_access(person, case_id)
        try:
            return ledger.assignments(tenant, case_id)
        except KeyError as exc:
            raise HTTPException(404) from exc

    @app.post("/api/cases/{case_id}/messages")
    def reply(case_id: str,body: Input,t=Depends(roles("admin","edit")),person=Depends(principal)):
        case_access(person,case_id,edit=True)
        try:
            return {"id":ledger.reply(t,case_id,ledger.key(person["id"],body.key),body.text,person["id"])}
        except KeyError as exc:
            raise HTTPException(404) from exc
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc

    @app.post("/api/cases/{case_id}/assignments/{assignment}/messages")
    def reply_to_assignment(case_id: str, assignment: str, body: Input, person=Depends(principal)):
        tenant = case_access(person, case_id, edit=True)
        try:
            message = ledger.assignment_followup(tenant, case_id, assignment,
                                                ledger.key(person["id"], body.key), body.text, person["id"],
                                                site_admin=person["role"] == "admin",
                                                source_event={"kind": "web.assignment_followup", "id": body.key})
            return {"id": message}
        except KeyError as exc:
            raise HTTPException(404, "找不到本案委派") from exc
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.put("/api/cases/{case_id}/members/{member}")
    def share(case_id: str, member: str, level: str, person=Depends(principal)):
        t = case_access(person,case_id,edit=True)
        if not any(m["tenant"]==t and m["id"]==member and m["role"] in {"admin","edit","view"} for m in members()):
            raise HTTPException(404)
        try:
            ledger.share(t,case_id,person["id"],member,level)
        except PermissionError as exc:
            raise HTTPException(403,str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(422,str(exc)) from exc
        return {"member":member,"level":level}

    @app.post("/api/cases/{case_id}/claim")
    def claim(case_id: str,t=Depends(roles("admin","edit")),person=Depends(principal)):
        case_access(person,case_id,edit=True)
        try:
            ledger.claim(t,case_id,person["id"],require_member=person["role"]!="admin")
        except PermissionError as exc:
            raise HTTPException(403,str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(404) from exc
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc
        return {"owner":person["id"]}

    @app.post("/api/cases/{case_id}/handoff")
    def handoff(case_id: str,body: Handoff,person=Depends(principal)):
        t=case_access(person,case_id,edit=True)
        recipient = next((m for m in members() if m["tenant"]==t and m["id"]==body.key and m["role"] in {"admin","edit"}),None)
        if not recipient:
            raise HTTPException(404)
        try:
            seq = ledger.handoff(t,case_id,person["id"],body.key,body.text,may_approve="approve" in recipient.get("grants", []))
        except PermissionError as exc:
            raise HTTPException(403,str(exc)) from exc
        return {"awaiting_member":body.key, "offer_seq":seq}

    @app.post("/api/cases/{case_id}/handoff/{seq}")
    def answer_handoff(case_id: str, seq: int, accept: bool, person=Depends(principal)):
        tenant = case_access(person, case_id)
        if person["role"] not in {"edit","admin"}:
            raise HTTPException(403)
        try:
            return {"owner":ledger.answer_handoff(tenant,case_id,person["id"],seq,accept,may_approve="approve" in person.get("grants", []))}
        except PermissionError as exc:
            raise HTTPException(409,str(exc)) from exc

    @app.put("/api/cases/{case_id}/takeover")
    def takeover(case_id: str, enabled: bool, person=Depends(principal)):
        tenant = case_access(person, case_id, edit=True)
        if person["role"] != "admin" and ledger.level(tenant, case_id, person["id"]) != "owner":
            raise HTTPException(403)
        try:
            return actions.takeover(case_id, person["id"], enabled)
        except PermissionError as exc:
            raise HTTPException(409, str(exc)) from exc
