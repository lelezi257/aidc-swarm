from __future__ import annotations
import hashlib
import re
import json
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response


def register(app, *, case_access, ledger, principal):
    @app.post("/api/cases/{case_id}/report-files")
    async def attach_report_file(case_id:str,name:str,sha256:str,grant:str,request:Request,person=Depends(principal)):
        case_access(person,case_id,edit=True)
        if person["role"]!="admin" or not grant.startswith("source:") or grant not in person.get("grants",[]):
            raise HTTPException(403)
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,100}",name) or not re.fullmatch(r"[a-f0-9]{64}",sha256):
            raise HTTPException(422,"文件名或 SHA-256 无效")
        raw=bytearray()
        async for chunk in request.stream():
            if len(raw)+len(chunk)>4*1024*1024:
                raise HTTPException(413,"单个附档上限为 4 MiB")
            raw.extend(chunk)
        if hashlib.sha256(raw).hexdigest()!=sha256:
            raise HTTPException(409,"文件内容与来源校验值不符")
        person = principal(request)
        case_access(person,case_id,edit=True)
        if person["role"]!="admin" or grant not in person.get("grants",[]):
            raise HTTPException(403)
        with ledger.transaction() as store:
            if not ledger.closure(store,case_id):
                raise HTTPException(409,"此入口用于已归档的报告")
            previous=store.execute("SELECT seq FROM events e JOIN evidence_originals o USING(seq) WHERE e.case_id=? AND "
                        "e.kind='report.attached' AND json_extract(e.payload,'$.name')=? AND json_extract(e.payload,'$.sha256')=? "
                        "AND o.required_grant=?",(case_id,name,sha256,grant)).fetchone()
            seq=previous[0] if previous else ledger.event(store,case_id,ledger.key(case_id,"intake"),"report.attached",
                 {"name":name,"sha256":sha256,"bytes":len(raw),"by":person["id"]},original=(grant,bytes(raw)))
        return {"seq":seq,"sha256":sha256}

    @app.get("/api/cases/{case_id}/report-files/{seq}")
    def download_report_file(case_id:str,seq:int,person=Depends(principal)):
        tenant=case_access(person,case_id)
        with ledger.transaction() as store:
            row=store.execute("SELECT payload FROM events WHERE seq=? AND case_id=? AND kind='report.attached'",(seq,case_id)).fetchone()
        if not row:
            raise HTTPException(404)
        try:
            content=ledger.original(tenant,case_id,seq,[*person.get("grants",[]), "case:member"])
        except PermissionError as exc:
            raise HTTPException(403,str(exc)) from exc
        name=json.loads(row[0])["name"]
        return Response(content,media_type="application/octet-stream",headers={"Content-Disposition":f'attachment; filename="{name}"'})

    @app.get("/api/cases/{case_id}/evidence/{seq}/original")
    def original_evidence(case_id: str, seq: int, person=Depends(principal)):
        tenant = case_access(person, case_id)
        try:
            content = ledger.original(tenant, case_id, seq, person.get("grants", []))
        except KeyError as exc:
            raise HTTPException(404) from exc
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from exc
        return Response(content, media_type="application/json",
                        headers={"Content-Disposition": f'attachment; filename="evidence-{seq}.json"'})
