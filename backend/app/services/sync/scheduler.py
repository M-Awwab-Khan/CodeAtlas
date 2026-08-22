"""Debounce and coalescing for webhook-triggered syncs (spec section 7.3).

A newly scheduled push cancels and replaces any pending waiter for the same
repository, so a burst of pushes coalesces into one sync targeting the newest
head (fetched fresh at run time). One in-flight sync per repository is still
enforced by the indexer lock.
"""

import asyncio
import uuid

from app.core.config import settings

_waiters: dict[str, asyncio.Task] = {}


def schedule_sync(repo_id: uuid.UUID, delay_seconds: int | None = None) -> None:
    key = str(repo_id)
    existing = _waiters.pop(key, None)
    if existing is not None and not existing.done():
        existing.cancel()

    delay = settings.sync_debounce_seconds if delay_seconds is None else delay_seconds
    _waiters[key] = asyncio.create_task(_debounced_run(key, max(0, delay)))


async def _debounced_run(key: str, delay: int) -> None:
    try:
        await asyncio.sleep(delay)
    except asyncio.CancelledError:
        return
    _waiters.pop(key, None)

    from app.services.indexer import index_repository

    await index_repository(uuid.UUID(key), "push")
