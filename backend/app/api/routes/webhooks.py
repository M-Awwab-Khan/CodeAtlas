"""Webhook receiver: HMAC verification before any work, idempotent on delivery
id (spec section 7.2)."""

import hashlib
import hmac
import uuid

from fastapi import APIRouter, Header, HTTPException, Request, status
from sqlalchemy import select

from app.core.db import session_factory
from app.models import Repository
from app.services.indexer import index_repository

router = APIRouter(tags=["webhooks"])

_processed_deliveries: set[str] = set()


def _verify_signature(secret: str, payload: bytes, signature_header: str) -> bool:
    expected = "sha256=" + hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


@router.post("/webhooks/github", status_code=status.HTTP_202_ACCEPTED)
async def github_webhook(
    request: Request,
    x_hub_signature_256: str = Header(),
    x_github_delivery: str = Header(),
    x_github_event: str = Header(default="push"),
) -> dict:
    payload = await request.body()

    if x_github_delivery in _processed_deliveries:
        return {"status": "duplicate ignored"}

    body: dict = {}
    try:
        import json

        body = json.loads(payload)
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid JSON") from None

    full_name = body.get("repository", {}).get("full_name")
    if not isinstance(full_name, str):
        raise HTTPException(status_code=400, detail="missing repository.full_name")

    async with session_factory() as db:
        repo = await db.scalar(select(Repository).where(Repository.full_name == full_name))
        if repo is None or not repo.webhook_secret:
            return {"status": "ignored"}

        if not _verify_signature(repo.webhook_secret, payload, x_hub_signature_256):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)

        if x_github_event != "push":
            return {"status": f"event {x_github_event} ignored"}
        if body.get("ref") != f"refs/heads/{repo.default_branch}":
            return {"status": "non-default branch ignored"}
        head = (body.get("after") or "")[:40]
        if head and head == repo.indexed_commit_sha:
            return {"status": "already indexed"}

        if repo.sync_state in ("queued", "syncing"):
            _processed_deliveries.add(x_github_delivery)
            return {"status": "sync already in flight"}

        repo.sync_state = "queued"
        await db.commit()

    _processed_deliveries.add(x_github_delivery)
    asyncio_create(str(repo.id))
    return {"status": "accepted"}


def asyncio_create(repo_id: str) -> None:
    import asyncio

    asyncio.get_running_loop().create_task(index_repository(uuid.UUID(repo_id), "push"))
