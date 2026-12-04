"""Receive create and append events tagged with an external ticket identity."""
from typing import Literal

from fastapi import Depends, HTTPException
from pydantic import BaseModel, Field

from aidc_swarm.api.schemas import Input
from aidc_swarm.intake.tickets import routes


class TicketEvent(BaseModel):
    external_id: str = Field(min_length=1, max_length=150)
    event_id: str = Field(min_length=1, max_length=150)
    text: str = Field(min_length=1, max_length=16000)
    event: Literal["opened", "updated"]


def register(app, *, tickets, ledger, intake, roles, principal, case_access):
    @app.post("/api/external-tickets")
    def receive(body: TicketEvent, tenant=Depends(roles("alert")), person=Depends(principal)):
        source = person["id"]
        if source not in routes().get(tenant, {}):
            raise HTTPException(403, "该来源尚未登记为外部工单连接")
        key = ledger.key("ticket", source, body.external_id)
        case = tickets.get(tenant, source, body.external_id)
        if body.event == "opened":
            if not case:
                case = intake(tenant, "alert", Input(key=key, text=body.text), None)["id"]
                tickets.link(tenant, source, body.external_id, case)
        else:
            if not case:
                raise HTTPException(404, "找不到来源工单")
            try:
                ledger.reply(tenant, case, ledger.key(key, body.event_id), body.text, "外部工单",
                             source_event={"kind": "ticket.updated", "source": source,
                                           "id": body.event_id, "object": body.external_id})
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from exc
        return {"id": case}

    @app.get("/api/cases/{case}/external-ticket")
    def external_ticket(case: str, person=Depends(principal)):
        return tickets.by_case(case_access(person, case), case)
