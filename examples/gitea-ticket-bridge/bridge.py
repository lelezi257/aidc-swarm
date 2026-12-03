"""Forward one Gitea repository's issues and write Swarm status comments back."""
import hashlib
import hmac
import os
from urllib.parse import quote

import httpx
from fastapi import FastAPI, HTTPException, Request

app = FastAPI()
repository = os.environ["GITEA_REPOSITORY"]
gitea = os.environ["GITEA_URL"].rstrip("/")
site = os.environ["AIDC_SITE_URL"].rstrip("/")
marker = "<!-- aidc-event:"


@app.post("/gitea")
async def receive(request: Request):
    raw = await request.body()
    digest = hmac.new(os.environ["GITEA_WEBHOOK_SECRET"].encode(), raw, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(digest, request.headers.get("X-Gitea-Signature", "")):
        raise HTTPException(401)
    payload = await request.json()
    if payload.get("repository", {}).get("full_name") != repository:
        raise HTTPException(403)
    event = request.headers.get("X-Gitea-Event", request.headers.get("X-Gitea-Event-Type", ""))
    issue = payload.get("issue", {})
    if event == "issues" and payload.get("action") == "opened":
        kind = "opened"
        text = f"{issue.get('title', '')}\n{issue.get('body', '')}".strip()
    elif event == "issue_comment" and payload.get("action") == "created":
        kind = "updated"
        text = payload.get("comment", {}).get("body", "").strip()
        if marker in text:
            return {"ignored": True}
    else:
        return {"ignored": True}
    if not issue.get("number") or not text or not request.headers.get("X-Gitea-Delivery"):
        raise HTTPException(422)
    async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
        reply = await client.post(site + "/api/external-tickets",
            headers={"Authorization": "Bearer " + os.environ["AIDC_TICKET_TOKEN"]}, json={
                "external_id": str(issue["number"]), "event_id": request.headers["X-Gitea-Delivery"],
                "event": kind, "text": text[:16000],
            })
        if not reply.is_success:
            raise HTTPException(reply.status_code, "Swarm could not accept the issue event")
        return reply.json()


@app.post("/status")
async def status(request: Request):
    if not hmac.compare_digest(request.headers.get("Authorization", ""), "Bearer " + os.environ["AIDC_STATUS_TOKEN"]):
        raise HTTPException(401)
    event = await request.json()
    issue_number = event.get("external_id", "")
    event_id = request.headers.get("Idempotency-Key", "")
    if not issue_number.isdecimal() or not event_id or event_id != event.get("event_id"):
        raise HTTPException(422)
    owner, repo = repository.split("/", 1)
    path = f"{gitea}/api/v1/repos/{quote(owner, safe='')}/{quote(repo, safe='')}/issues/{issue_number}/comments"
    tag = f"{marker}{event_id} -->"
    async with httpx.AsyncClient(timeout=8, trust_env=False,
                                 headers={"Authorization": "token " + os.environ["GITEA_API_TOKEN"]}) as client:
        page = 1
        while True:
            previous = await client.get(path, params={"page": page, "limit": 50})
            if not previous.is_success:
                raise HTTPException(502, "Gitea comments could not be checked")
            comments = previous.json()
            if any(tag in comment.get("body", "") for comment in comments):
                return {"synced": True}
            if len(comments) < 50:
                break
            page += 1
        reply = await client.post(path, json={"body": f"AIDC Swarm {event['case']} · {event['phase']} · {event['at']}\n\n{tag}"})
        if not reply.is_success:
            raise HTTPException(502, "Gitea comment could not be created")
        return {"synced": True}
