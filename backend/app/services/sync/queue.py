"""Global sync queue with bounded concurrency and fairness across
repositories. Webhook bursts and manual triggers no longer spawn unbounded
tasks: at most `sync_worker_count` syncs run at once, and pending work is
picked FIFO with one pending entry per repository — a repository pushing
twenty times in a minute cannot starve other repositories' syncs.

A push arriving while its repository is mid-sync is not dropped (spec 7.3):
it is deferred and re-enqueued automatically once the running sync finishes,
so the follow-up pass diffs against the then-current indexed commit."""

import asyncio
import uuid
from collections import deque


class SyncQueue:
    def __init__(self) -> None:
        self._pending: deque[tuple[uuid.UUID, str]] = deque()
        self._pending_repos: set[str] = set()
        self._in_flight: set[str] = set()
        self._deferred: dict[str, tuple[uuid.UUID, str]] = {}
        self._wakeup = asyncio.Event()
        self._workers: list[asyncio.Task] = []
        self._started = False
        self.completed = 0

    def ensure_workers(self) -> None:
        if self._started:
            return
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return
        from app.core.config import settings

        self._started = True
        for index in range(max(1, settings.sync_worker_count)):
            self._workers.append(asyncio.create_task(self._worker(index)))

    def enqueue(self, repo_id: uuid.UUID, trigger: str = "queued") -> bool:
        """Schedule a sync; returns False when one is already pending for
        this repository (mid-sync arrivals are deferred, see module doc)."""
        key = str(repo_id)
        if key in self._pending_repos:
            return False
        self._pending_repos.add(key)
        self._pending.append((repo_id, trigger))
        self.ensure_workers()
        self._wakeup.set()
        return True

    def stats(self) -> dict:
        return {
            "workers": len(self._workers),
            "pending": len(self._pending),
            "in_flight": sorted(self._in_flight),
            "completed": self.completed,
        }

    async def _worker(self, _index: int) -> None:
        while True:
            await self._wakeup.wait()

            item = None
            while self._pending:
                candidate = self._pending.popleft()
                candidate_key = str(candidate[0])
                if candidate_key in self._in_flight:
                    self._deferred[candidate_key] = candidate
                    continue
                item = candidate
                break

            if item is None:
                self._wakeup.clear()
                continue

            repo_id, trigger = item
            key = str(repo_id)
            self._pending_repos.discard(key)
            self._in_flight.add(key)
            try:
                from app.services.indexer import index_repository

                await index_repository(repo_id, trigger)
                self.completed += 1
            except Exception:
                pass
            finally:
                self._in_flight.discard(key)
                rerun = self._deferred.pop(key, None)
                if rerun is not None:
                    self._pending.append(rerun)
                    self._pending_repos.add(key)
                    self._wakeup.set()
                elif self._pending:
                    self._wakeup.set()


sync_queue = SyncQueue()
