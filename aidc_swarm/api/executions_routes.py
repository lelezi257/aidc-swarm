from __future__ import annotations
import json
from datetime import timezone
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response
from aidc_swarm.cases.report import render_report
from aidc_swarm.actions.verification import verification_progress
from aidc_swarm.host.execution_repository import ExecutionRepository


def register(app, *, case_access, db, employees, ledger, library, principal, service):
    @app.get("/api/cases/{case_id}/executions")
    def executions(case_id: str, person=Depends(principal)):
        t = case_access(person,case_id)
        repo = ExecutionRepository(db)
        assets = {a["ref"]: a["kind"] for a in library.index(t)}
        versions = {}
        result = []
        for request_id in ledger.request_ids(t,case_id):
            state = repo.get_request(t,request_id)
            for run in repo.executions(t,request_id):
                events = repo.read_execution_log(t,state.record.session_id,request_id,run.execution_id)
                for event in events:
                    kind = event.event_type.value
                    if kind not in {"tool.intent","tool.completed","execution.final","execution.paused"}:
                        continue
                    payload = event.payload.model_dump(mode="json")
                    refs = []
                    key = (state.record.agent_id, state.record.config_version)
                    if payload.get("tool_name") in {"read_file", "skill_tool", "read_case_experience"}:
                        if key not in versions:
                            saved = employees.get_version(t, *key)
                            versions[key] = saved[0] if saved else None
                        refs = library.references(payload["tool_name"], payload.get("args_summary"), assets, versions[key])
                    result.append({"request":request_id,"execution":run.execution_id,"event":event.event_id,
                                   "agent":state.record.agent_id,"version":state.record.config_version,
                                   "occurred_at":event.occurred_at.astimezone(timezone.utc).isoformat(timespec="microseconds"),
                                   "local_seq":event.local_seq,
                                   "kind":kind,"tool":payload.get("tool_name"),"call":payload.get("tool_call_id"),
                                   "referenced_documents":refs,
                                   "status":payload.get("status") or payload.get("reason")})
        return sorted(result,key=lambda r:(r["occurred_at"],r["execution"],r["local_seq"]))

    @app.get("/api/cases/{case_id}/experience/{request_id}")
    def experience_trace(case_id: str, request_id: str, person=Depends(principal)):
        tenant = case_access(person, case_id)
        if request_id not in ledger.request_ids(tenant, case_id):
            raise HTTPException(404)
        record = ExecutionRepository(db).get_request(tenant, request_id).record
        saved = employees.get_version(tenant, record.agent_id, record.config_version)
        if saved is None:
            raise HTTPException(409, "缺少本轮的员工发布快照")
        available = library.candidates(tenant, saved[0], service.workspaces.path(tenant, record.agent_id))
        steps = [r for r in executions(case_id, person) if r["request"] == request_id
                 and r["kind"] in {"tool.intent", "tool.completed"}]
        reads = [r for r in steps if r["kind"] == "tool.completed"
                 and r["status"] == "succeeded" and r["referenced_documents"]]
        with ledger.transaction(write=False) as store:
            receipts = []
            for row in store.execute("""
                SELECT e.seq,e.kind,e.payload FROM events e JOIN deliveries d ON d.id=e.delivery
                WHERE e.case_id=? AND d.request_id=? AND e.kind IN ('evidence.collected','evidence.failed')
                ORDER BY e.seq
            """, (case_id, request_id)):
                value = json.loads(row["payload"])
                receipts.append({"seq": row["seq"], "kind": row["kind"],
                                 **{key: value[key] for key in ("server", "binding", "scope") if key in value}})
        return {**available, "agent": record.agent_id, "version": record.config_version,
                "reads": reads, "steps": steps, "receipts": receipts}

    @app.get("/api/cases/{case_id}/report",response_class=PlainTextResponse)
    def report(case_id: str, person=Depends(principal)):
        tenant = case_access(person, case_id)
        archive = ledger.archive(tenant, case_id)
        if archive and archive[1] is not None:
            return archive[1]
        events = ledger.history(tenant, case_id)
        reads = executions(case_id, person)
        if archive:
            # Existing sites may have closed before report snapshots were introduced.
            events = [event for event in events if event["seq"] <= archive[0]]
            requests = {json.loads(event["payload"])["request_id"] for event in events if event["kind"] == "host.ended"}
            reads = [event for event in reads if event["request"] in requests]
        attempts = {}
        if not archive:
            with ledger.transaction(write=False) as db:
                chief = db.execute("SELECT chief FROM cases WHERE id=?", (case_id,)).fetchone()[0]
                verification_progress(db, case_id, chief, attempts=attempts)
        return render_report(case_id, events, reads, attempts=attempts)
    return executions
