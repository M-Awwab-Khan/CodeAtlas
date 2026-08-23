"""Webhook receiver: HMAC verification before any work, idempotent on delivery
id, rule-5 same-head skip, min-interval gate, debounced enqueue
(spec sections 7.2-7.3)."""

import hashlib
import hmac
import json
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Header, HTTPException, Request, status
from sqlalchemy import func as sa_func
from sqlalchemy import select

from app.core.db import session_factory
from app.models import Repository, Snapshot
from app.services.sync.scheduler import schedule_sync
from app.services.usage import min_interval_for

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
        body = json.loads(payload)
    except ValueError:
        raise HTTPException(status_code=400, detail="invalid JSON") from None

    full_name = body.get("repository", {}).get("full_name")
    if not isinstance(full_name, str):
        raise HTTPException(status_code=400, detail="missing repository.full_name")

    async with session_factory() as db:
        candidates = (
            await db.scalars(
                select(Repository).where(
                    Repository.full_name == full_name,
                    Repository.webhook_secret.is_not(None),
                )
            )
        ).all()
        if not candidates:
            return {"status": "ignored"}

        # Constant-time verification against every holder of this repo.
        # Any valid signature authorises the delivery; all-invalid → 401
        # before any work is scheduled (spec section 7.2 rule 1).
        verified = [
            repo
            for repo in candidates
            if _verify_signature(repo.webhook_secret, payload, x_hub_signature_256)
        ]
        if not verified:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED)

        _processed_deliveries.add(x_github_delivery)

        if x_github_event != "push":
            return {"status": f"event {x_github_event} ignored"}
        ref = body.get("ref")
        verified = [
            r for r in verified
            if not ref or ref == f"refs/heads/{r.default_branch}"
        ]
        if not verified:
            return {"status": "non-default branch ignored"}

        head = (body.get("after") or "")[:40]

        scheduled = 0
        already_indexed = 0
        coalesced = 0

        for repo in verified:
            if head and repo.indexed_commit_sha and head == repo.indexed_commit_sha:
                already_indexed += 1
                continue

            interval_seconds = min_interval_for(repo)
            if interval_seconds > 0:
                latest_started = await db.scalar(
                    select(sa_func.max(Snapshot.started_at)).where(Snapshot.repo_id == repo.id)
                )
                if latest_started is not None:
                    age = datetime.now(UTC) - latest_started
                    interval = timedelta(seconds=interval_seconds)
                    if age < interval:
                        remaining = int((interval - age).total_seconds())
                        repo.sync_state = "queued"
                        schedule_sync(repo.id, delay_seconds=max(1, remaining))
                        scheduled += 1
                        continue

            if repo.sync_state in ("queued", "syncing"):
                coalesced += 1
                continue

            repo.sync_state = "queued"
            schedule_sync(repo.id)
            scheduled += 1

        await db.commit()

    return {
        "status": "accepted",
        "scheduled": scheduled,
        "coalesced": coalesced,
        "already_indexed": already_indexed,
    }
