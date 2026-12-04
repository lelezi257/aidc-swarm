"""Receive authenticated issue events and bind an external discussion to a case."""
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from aidc_swarm.api.schemas import Input
from aidc_swarm.intake.tickets import routes


class TicketEvent(BaseModel):
    external_id: str = Field(min_length=1, max_length=150)
    event_id: str = Field(min_length=1, max_length=150)
    comment_id: str | None = Field(default=None, min_length=1, max_length=150)
    actor_id: str | None = Field(default=None, min_length=1, max_length=150)
    case_ref: str | None = Field(default=None, pattern=r"^OPS-[a-f0-9]{32}$")
    assignment_ref: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    text: str = Field(min_length=1, max_length=16000)
    event: Literal["opened", "updated"]


class TicketBinding(BaseModel):
    source: str = Field(min_length=1, max_length=150)
    external_id: str = Field(min_length=1, max_length=150)
    assignment: str = Field(min_length=1, max_length=150)


def register(app, *, tickets, ledger, intake, roles, principal, case_access, members):
    @app.post("/api/external-tickets")
    def receive(body: TicketEvent, tenant=Depends(roles("alert")), person=Depends(principal)):
        source = person["id"]
        config = routes().get(tenant, {}).get(source)
        if config is None:
            raise HTTPException(403, "该来源尚未登记为外部工单连接")
        actor = config.get("actors", {}).get(body.actor_id) if body.actor_id else None
        member = next((p for p in members() if p["tenant"] == tenant and p["id"] == actor), None)
        try:
            if body.case_ref or body.assignment_ref:
                if body.event != "opened" or not (body.case_ref and body.assignment_ref):
                    raise HTTPException(422, "续办引用需要同时提供原工单与原委派编号")
                if not member:
                    raise HTTPException(403, "外部参与人没有绑定到本站成员")
                case_access(member, body.case_ref, edit=True)
                tickets.link(tenant, source, body.external_id, body.case_ref, body.assignment_ref)
                return tickets.receive_message(tenant, source, body.external_id, "issue:" + body.external_id,
                                               body.text, body.actor_id, member)
            if body.event == "opened":
                case = tickets.get(tenant, source, body.external_id)
                if not case:
                    key = ledger.key("ticket", source, body.external_id)
                    case = intake(tenant, "alert", Input(key=key, text=body.text), None)["id"]
                    tickets.link(tenant, source, body.external_id, case)
                return {"id": case}
            return tickets.receive_message(tenant, source, body.external_id, body.comment_id or body.event_id,
                                           body.text, body.actor_id, member)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/api/cases/{case}/external-ticket")
    def external_ticket(case: str, person=Depends(principal)):
        return tickets.by_case(case_access(person, case), case)

    @app.get("/api/cases/{case}/external-ticket-sources")
    def ticket_sources(case: str, person=Depends(principal)):
        tenant = case_access(person, case, edit=True)
        return sorted(routes().get(tenant, {}))

    @app.post("/api/cases/{case}/external-ticket")
    def bind_ticket(case: str, body: TicketBinding, person=Depends(principal)):
        tenant = case_access(person, case, edit=True)
        if body.source not in routes().get(tenant, {}):
            raise HTTPException(404, "找不到本站外部工单连接")
        try:
            tickets.link(tenant, body.source, body.external_id, case, body.assignment)
            return tickets.by_case(tenant, case)
        except KeyError as exc:
            raise HTTPException(404, str(exc)) from exc
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
