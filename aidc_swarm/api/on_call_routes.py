from __future__ import annotations
from fastapi import Depends, FastAPI, HTTPException, Request
from aidc_swarm.intake.duty import Duty, Fallback, Shift, notification_routes


def register(app, *, duty, members, principal, roles):
    @app.get("/api/duty/shifts")
    def shifts(t=Depends(roles("admin"))):
        with duty.ledger.transaction() as db:
            fallback = duty.fallback(db, t, members())
        return {"fallback": fallback, "shifts": duty.shifts(t), "members": [m["id"] for m in members() if m["tenant"]==t and m["role"] in ("admin","edit")]}

    @app.post("/api/duty/fallback")
    def set_fallback(body: Fallback, t=Depends(roles("admin"))):
        try:
            duty.set_fallback(t, body, members())
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"saved": True}

    @app.post("/api/duty/shifts")
    def add_shift(body: Shift, t=Depends(roles("admin"))):
        try:
            return {"id": duty.schedule(t, body, members())}
        except ValueError as exc:
            raise HTTPException(409,str(exc)) from exc

    @app.post("/api/duty/shifts/{shift}/cancel")
    def cancel_shift(shift:str,t=Depends(roles("admin")),person=Depends(principal)):
        try:
            duty.cancel(t,shift,person["id"])
        except KeyError as exc:
            raise HTTPException(404) from exc
        return {"cancelled":True}

    @app.get("/api/duty/inbox")
    def duty_inbox(t=Depends(roles("admin","edit","view")),person=Depends(principal)):
        return duty.inbox(t, person["id"])
