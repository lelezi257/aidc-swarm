from __future__ import annotations
import secrets
from typing import Literal
from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field
from aidc_swarm.cases import decisions
from aidc_swarm.actions import manual_recovery
from aidc_swarm.actions.verification import close_diagnosis, verification_progress, verify
from aidc_swarm.api.schemas import DecisionReason, ProposalReview, Input, Observation


class ManualActionReview(BaseModel):
    outcome: Literal["executed", "not_executed", "unknown"]
    source: str = Field(min_length=1, max_length=500)
    reason: str = Field(min_length=1, max_length=2000)
    evidence_seq: int | None = Field(default=None, ge=1)


def register(app, *, actions, case_access, executions, ledger, principal, reviewers):
    @app.get("/api/cases/{case_id}/manual-recovery")
    def manual_options(case_id: str, person=Depends(principal)):
        tenant = case_access(person, case_id, edit=True)
        return [{k: row[k] for k in ("server", "binding", "scope", "signature")}
                for row in manual_recovery.verification_options(ledger, tenant, case_id)]

    @app.post("/api/cases/{case_id}/manual-recovery")
    def record_manual_recovery(case_id: str, body: Input, person=Depends(principal)):
        tenant = case_access(person, case_id, edit=True)
        try:
            return manual_recovery.record(ledger, tenant, case_id, person["id"], body.text.strip(), body.key)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(404) from exc

    @app.post("/api/cases/{case_id}/verify")
    def verify_case(case_id: str,person=Depends(principal)):
        t=case_access(person,case_id,edit=True)
        try:
            return verify(ledger,t,case_id,person["id"],host_reads=executions(case_id,person))
        except KeyError as exc:
            raise HTTPException(404) from exc
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc

    @app.post("/api/cases/{case_id}/close-diagnosis")
    def close_without_action(case_id: str, body: DecisionReason, person=Depends(principal)):
        tenant = case_access(person, case_id, edit=True)
        try:
            return close_diagnosis(ledger, tenant, case_id, person["id"], body.reason.strip(),
                                   host_reads=executions(case_id, person))
        except KeyError as exc:
            raise HTTPException(404) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/cases/{case_id}/decision")
    def decision_state(case_id:str,person=Depends(principal)):
        t=case_access(person,case_id)
        with ledger.transaction() as db:
            state=decisions.snapshot(db,case_id)
            chief = db.execute("SELECT chief FROM cases WHERE id=?", (case_id,)).fetchone()[0]
            state["verification"] = verification_progress(db, case_id, chief)
        return {**state,"reviewers":reviewers(t,case_id)}

    @app.post("/api/cases/{case_id}/review")
    def send_review(case_id:str,body:Input,person=Depends(principal)):
        t=case_access(person,case_id,edit=True)
        if body.text not in reviewers(t,case_id):
            raise HTTPException(409,"接收人缺少本案审批资格")
        try:
            return decisions.request_review(ledger,case_id,person["id"],body.key,body.text)
        except (ValueError,PermissionError) as exc:
            raise HTTPException(409,str(exc)) from exc

    @app.post("/api/cases/{case_id}/replan")
    def replan_case(case_id: str, body: Input, person=Depends(principal)):
        tenant = case_access(person, case_id, edit=True)
        if person["role"] != "admin" and ledger.level(tenant, case_id, person["id"]) != "owner":
            raise HTTPException(403, "只有本案负责人或站点管理员能调整调查目标")
        if not body.text.strip():
            raise HTTPException(422, "请填写新的调查目标")
        try:
            return actions.replan(case_id, person["id"], body.key, body.text.strip())
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/cases/{case_id}/observe")
    def schedule_observation(case_id:str,body:Observation,person=Depends(principal)):
        case_access(person,case_id,edit=True)
        try:
            return decisions.observe(ledger,case_id,person["id"],body.deadline,body.condition)
        except (ValueError,PermissionError) as exc:
            raise HTTPException(409,str(exc)) from exc

    @app.get("/api/cases/{case_id}/actions")
    def action_options(case_id: str,person=Depends(principal)):
        return actions.options(case_access(person,case_id),case_id)

    @app.put("/api/cases/{case_id}/scene")
    def scene(case_id: str,enabled: bool,request: Request,person=Depends(principal)):
        case_access(person,case_id,edit=True)
        if enabled and "approve" not in person.get("grants", []):
            raise HTTPException(403, "开启现场 Edit 需要本案编辑权和动作批准权限")
        try:
            session = request.headers.get("X-AIDC-Scene") or secrets.token_urlsafe(24)
            if not session.isascii() or not 16 <= len(session) <= 128:
                raise HTTPException(422, "现场会话标识无效")
            actions.edit(case_id,person["id"],enabled,session)
        except PermissionError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"edit":enabled, "session":session}

    @app.post("/api/cases/{case_id}/proposals")
    def propose(case_id: str,server: str,binding: str,body: ProposalReview | None = None,
                takeover: bool = False, person=Depends(principal)):
        t=case_access(person,case_id,edit=True)
        if takeover and "approve" not in person.get("grants", []):
            raise HTTPException(403, "接管处置需要本案批准权限")
        try:
            return {"id":actions.propose(t,case_id,person["id"],server,binding,body.reason.strip() if body else "",
                                         command=body.command if body else None, expected=body.expected if body else None,
                                         by_takeover=takeover)}
        except PermissionError as exc:
            raise HTTPException(403,str(exc)) from exc

        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/cases/{case_id}/actions/{action_id}/reject")
    def reject(case_id: str, action_id: str, body: DecisionReason, person=Depends(principal)):
        case_access(person, case_id, edit=True)
        if "approve" not in person.get("grants", []):
            raise HTTPException(403, "退回方案需要动作批准权限")
        try:
            return actions.reject(case_id, person["id"], action_id, body.reason.strip())
        except KeyError as exc:
            raise HTTPException(404) from exc
        except (PermissionError, ValueError) as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/cases/{case_id}/actions/{action_id}/approve")
    async def approve(case_id: str,action_id: str,request: Request,person=Depends(principal)):
        return await human_execute(case_id, action_id, request, person, by_takeover=False)

    @app.post("/api/cases/{case_id}/actions/{action_id}/takeover-execute")
    async def takeover_execute(case_id: str, action_id: str, request: Request, person=Depends(principal)):
        return await human_execute(case_id, action_id, request, person, by_takeover=True)

    async def human_execute(case_id, action_id, request, person, *, by_takeover):
        t=case_access(person,case_id,edit=True)
        def recheck():
            try:
                current=principal(request)
                case_access(current,case_id,edit=True)
            except HTTPException as exc:
                raise PermissionError("Access revoked") from exc
            if "approve" not in current.get("grants",[]) or current["tenant"]!=t or current["id"]!=person["id"]:
                raise PermissionError("需要生产动作批准权限")
        try:
            recheck()
            return await actions.execute(t,case_id,person["id"],action_id,recheck,request.headers.get("X-AIDC-Scene",""),
                                         by_takeover=by_takeover)
        except PermissionError as exc:
            raise HTTPException(403,str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(404) from exc

    @app.post("/api/cases/{case_id}/actions/{action_id}/reconcile")
    async def reconcile(case_id: str, action_id: str, request: Request, person=Depends(principal)):
        tenant = case_access(person, case_id, edit=True)
        def recheck():
            try:
                current = principal(request)
                case_access(current, case_id, edit=True)
            except HTTPException as exc:
                raise PermissionError("案件访问权限已撤回") from exc
            if (current["tenant"], current["id"]) != (tenant, person["id"]) or "approve" not in current.get("grants", []):
                raise PermissionError("现场对账需要本案批准权限")
        try:
            recheck()
            return await actions.reconcile(tenant, case_id, person["id"], action_id, recheck)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except KeyError as exc:
            raise HTTPException(404) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/api/cases/{case_id}/actions/{action_id}/manual-review")
    def manual_review(case_id: str, action_id: str, body: ManualActionReview, person=Depends(principal)):
        tenant = case_access(person, case_id, edit=True)
        if "approve" not in person.get("grants", []):
            raise HTTPException(403, "人工核查需要本案批准权限")
        try:
            return actions.resolve_manually(tenant, case_id, person["id"], action_id, **body.model_dump())
        except KeyError as exc:
            raise HTTPException(404, "原动作不存在") from exc
        except (ValueError, PermissionError) as exc:
            raise HTTPException(409, str(exc)) from exc
