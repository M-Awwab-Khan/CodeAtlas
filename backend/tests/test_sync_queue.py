"""Unit tests for the global sync queue: bounded concurrency, FIFO
fairness across repositories, and deferred re-run when a push arrives
mid-sync."""

import asyncio
import uuid

import pytest

from app.services.sync.queue import SyncQueue


@pytest.fixture()
def fake_indexer(monkeypatch):
    calls: list[tuple[uuid.UUID, str]] = []
    first_started = asyncio.Event()
    release = asyncio.Event()

    async def index_repository(repo_id, trigger):
        calls.append((repo_id, trigger))
        if len(calls) == 1:
            first_started.set()
        await release.wait()
        return {}

    import app.services.indexer as indexer_module

    monkeypatch.setattr(indexer_module, "index_repository", index_repository)
    return calls, first_started, release


async def _wait_until(predicate, timeout: float = 5.0) -> None:
    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(0.005)


async def test_bounded_concurrency_and_all_repos_run(fake_indexer, monkeypatch):
    from app.core.config import settings

    original = settings.sync_worker_count
    settings.sync_worker_count = 2
    try:
        calls, _first, release = fake_indexer
        queue = SyncQueue()
        repos = [uuid.uuid4() for _ in range(5)]

        for repo_id in repos:
            assert queue.enqueue(repo_id, "webhook") is True

        await _wait_until(lambda: len(calls) >= 2)
        assert len({repo for repo, _ in calls}) == 2, "two distinct repos in flight"

        release.set()
        await _wait_until(lambda: queue.completed >= 5)
        assert {repo for repo, _ in calls} == set(repos)
    finally:
        settings.sync_worker_count = original


async def test_mid_sync_push_defers_not_drops(fake_indexer):
    calls, first_started, release = fake_indexer
    queue = SyncQueue()
    repo = uuid.uuid4()

    assert queue.enqueue(repo, "webhook") is True
    await _wait_until(first_started.is_set)

    # Push arriving mid-sync: not dropped — re-run after the current pass.
    queue.enqueue(repo, "webhook")
    release.set()

    await _wait_until(lambda: len([c for c in calls if c[0] == repo]) >= 2)
    triggers = [trigger for rid, trigger in calls if rid == repo]
    assert triggers.count("webhook") == 2


async def test_duplicate_pending_enqueue_is_ignored(fake_indexer):
    calls, _first, release = fake_indexer
    queue = SyncQueue()
    repo_a, repo_b = uuid.uuid4(), uuid.uuid4()

    assert queue.enqueue(repo_a) is True
    assert queue.enqueue(repo_a) is False, "duplicate pending entry rejected"
    assert queue.enqueue(repo_b) is True

    release.set()
    await _wait_until(lambda: queue.completed >= 2)
    assert sorted(r for r, _ in calls) == sorted([repo_a, repo_b])
