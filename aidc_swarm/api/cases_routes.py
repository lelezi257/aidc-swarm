from __future__ import annotations
from fastapi import Depends, FastAPI, HTTPException, Request
from aidc_swarm.cases.overview import overview as shift_overview


def register(app, *, case_access, ledger, principal, roles):
    @app.get("/api/cases")
    def cases(t=Depends(roles("admin","edit","view")), person=Depends(principal)):
        return [c for c in ledger.list_cases(t) if person["role"] == "admin" or ledger.level(t,c["id"],person["id"])]

    @app.get("/api/overview")
    def overview(t=Depends(roles("admin","edit","view")),person=Depends(principal)):
        return shift_overview(ledger, t, person["id"], person["role"] == "admin",
                              editable_role=person["role"] == "edit",
                              approval_grant="approve" in person.get("grants", []))

    @app.get("/api/cases/{case_id}")
    def history(case_id: str, person=Depends(principal)):
        t = case_access(person,case_id)
        events=ledger.history(t,case_id)
        if not events:
            raise HTTPException(404)
        return events
