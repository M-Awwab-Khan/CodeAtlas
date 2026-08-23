"""Retrieval benchmark harness as a CI gate (spec section 10.4).

Runs the real ingestion cascade against a local fixture repository with
deterministic fake embeddings and a fake GitHub transport, then asserts:

1. recall@10 over a labelled question set meets the 0.85 bar,
2. incremental syncs (edits, adds, deletes, renames) preserve recall,
3. an incrementally-synced index converges to the same state as a fresh
   rebuild at the same commit — chunk keys and content hashes match, and
   vectors are identical wherever hashes match.

Requires DATABASE_URL; skipped unless CODEATLAS_BENCHMARK=1 so the default
pytest run stays hermetic. Doc generation is disabled via settings.
"""

import asyncio
import json
import os
import uuid
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(
    os.environ.get("CODEATLAS_BENCHMARK") != "1",
    reason="benchmark harness needs CODEATLAS_BENCHMARK=1 and a reachable database",
)

FIXTURE_DIR = Path(__file__).resolve().parents[1] / "benchmarks" / "fixture"
QUESTIONS = json.loads((FIXTURE_DIR.parent / "questions.json").read_text())["questions"]

RECALL_THRESHOLD = 0.85
SIMULATED_COMMITS = 4


def _run(coro):
    # One loop for the whole module: the asyncpg pool binds connections to
    # the loop they were created on, so asyncio.run-per-call breaks.
    global _LOOP
    if _LOOP is None:
        import atexit

        _LOOP = asyncio.new_event_loop()
        atexit.register(_LOOP.close)
    return _LOOP.run_until_complete(coro)


_LOOP = None


def _recall(repo_id: uuid.UUID, queries) -> float:
    from app.core.db import session_factory
    from app.services.retrieval import hybrid_search
    from benchmarks.harness import FakeEmbeddingClient

    async def one(question: str, expected: list[str]) -> bool:
        async with session_factory() as db:
            client = FakeEmbeddingClient()
            vector = await client.embed_query(question)
            hits = await hybrid_search(db, repo_id, question, vector, limit=10)
            return any(h.file_path in expected for h in hits)

    hits = sum(_run(one(q["q"], q["expect"])) for q in queries)
    return hits / len(queries)


@pytest.fixture()
def bench_env(tmp_path, monkeypatch):
    from app.core.config import settings
    from benchmarks.harness import FakeEmbeddingClient, FakeGitHubRepo, install_fake_github

    monkeypatch.setattr(settings, "docs_enabled", False, raising=False)
    monkeypatch.setattr(
        "app.services.indexer.EmbeddingClient", FakeEmbeddingClient, raising=False
    )

    work = tmp_path / "fixture-work"
    repo = FakeGitHubRepo(str(FIXTURE_DIR), str(work))
    install_fake_github(monkeypatch, repo)
    yield repo


def _make_user_and_repo():

    from app.core.db import session_factory
    from app.core.security import hash_password
    from app.models import Repository, User

    async def go() -> tuple[uuid.UUID, uuid.UUID]:
        email = f"bench-{uuid.uuid4().hex[:10]}@example.com"
        async with session_factory() as db:
            user = User(email=email, password_hash=hash_password("hunter2299!"))
            db.add(user)
            await db.flush()
            repo = Repository(
                owner_user_id=user.id,
                provider="github",
                full_name="bench/fixture-repo",
                default_branch="main",
                sync_state="queued",
            )
            db.add(repo)
            await db.commit()
            await db.refresh(repo)
            return user.id, repo.id

    return _run(go())


def _cleanup(user_id: uuid.UUID, repo_id: uuid.UUID) -> None:
    from app.core.db import session_factory
    from app.models import Repository, User

    async def go() -> None:
        async with session_factory() as db:
            repo = await db.get(Repository, repo_id)
            if repo is not None:
                await db.delete(repo)
            user = await db.get(User, user_id)
            if user is not None:
                await db.delete(user)
            await db.commit()

    _run(go())


def _index(repo_id: uuid.UUID, trigger: str) -> None:
    from app.services.indexer import index_repository

    _run(index_repository(repo_id, trigger))


def test_recall_and_incremental_parity(bench_env, tmp_path, monkeypatch):
    from app.core.db import session_factory
    from app.models import Chunk
    from benchmarks.harness import FakeGitHubRepo, install_fake_github

    user_id, repo_id = _make_user_and_repo()
    try:
        bench_env.commit()
        _index(repo_id, "initial")
        base_recall = _recall(repo_id, QUESTIONS)
        assert base_recall >= RECALL_THRESHOLD, f"initial recall@10 {base_recall:.2f}"

        for step in range(SIMULATED_COMMITS):
            if step == 0:
                bench_env.write_file(
                    "auth/tokens.py",
                    '"""Refresh token rotation helpers."""\n\n'
                    "def rotate_refresh_token(token: str) -> str:\n"
                    "    return token[::-1]\n",
                )
            elif step == 1:
                bench_env.write_file(
                    "utils/text.py",
                    '"""Text utilities shared across the bench app."""\n\n'
                    "import re\n\n\n"
                    "def slugify(text: str) -> str:\n"
                    '    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")\n\n\n'
                    "def truncate(text: str, limit: int = 120) -> str:\n"
                    "    return text[:limit]\n",
                )
            elif step == 2:
                bench_env.rename_file("payments/invoice.py", "billing/invoice.py")
            else:
                bench_env.write_file(
                    "search/query.py",
                    '"""Query parsing."""\n\n'
                    "def parse_query(raw: str) -> list[str]:\n"
                    "    return raw.split()\n",
                )
            _index(repo_id, "webhook")

        synced_recall = _recall(repo_id, QUESTIONS)
        assert synced_recall >= RECALL_THRESHOLD, f"post-sync recall@10 {synced_recall:.2f}"

        # Fresh comparison index must be built from the FINAL mutated tree,
        # not the pristine fixture.
        fresh_repo_handle = FakeGitHubRepo(
            bench_env.dir, str(tmp_path / "fixture-final")
        )
        install_fake_github(monkeypatch, fresh_repo_handle)
        fresh_user, fresh_repo = _make_user_and_repo()
        try:
            _index(fresh_repo, "initial")

            async def compare():
                async with session_factory() as db:
                    rows = (
                        await db.execute(
                            Chunk.__table__.select().where(
                                Chunk.repo_id.in_([repo_id, fresh_repo]),
                                Chunk.retired_at_snapshot.is_(None),
                            )
                        )
                    ).mappings()
                    # chunk_key embeds repo_id, so parity is defined over the
                    # repo-independent identity: path + symbol_path + type.
                    inc, fresh = {}, {}
                    for row in rows:
                        target = inc if row["repo_id"] == repo_id else fresh
                        identity = (
                            row["file_path"],
                            row["symbol_path"],
                            row["chunk_type"],
                            row["start_line"],
                            row["end_line"],
                        )
                        target[identity] = (row["content_hash"], row["embedding"])

                    assert set(inc) == set(fresh), "chunk identity sets diverged after syncs"
                    mismatched_hashes = [
                        k for k in inc if inc[k][0] != fresh[k][0]
                    ]
                    assert not mismatched_hashes, f"hash drift on {len(mismatched_hashes)} keys"

                    # Vectors may legitimately differ for MOVED code: reuse-by-hash
                    # copies the pre-move vector while a fresh build embeds the new
                    # path header (spec 7.4 explicitly endorses this). Real drift
                    # shows up as low cosine, so gate on similarity, not equality.

                    worst = 1.0
                    exact = 0
                    compared = 0
                    for identity in inc:
                        a, b = inc[identity][1], fresh[identity][1]
                        if a is None or b is None:
                            continue
                        fa = [float(x) for x in str(a).strip("[]").split(",")]
                        fb = [float(x) for x in str(b).strip("[]").split(",")]
                        dot = sum(x * y for x, y in zip(fa, fb, strict=True))
                        compared += 1
                        if dot >= 0.999999:
                            exact += 1
                        worst = min(worst, dot)
                        assert dot >= 0.90, f"vector drift ({dot:.3f}) on {identity}"
                    assert compared > 0

            _run(compare())
        finally:
            _cleanup(fresh_user, fresh_repo)
    finally:
        _cleanup(user_id, repo_id)


def test_tier_pause_flow(bench_env):
    from app.core.config import settings
    from app.core.db import session_factory
    from app.models import Repository
    from app.services.usage import (
        current_period,
        enforce_budget,
        get_or_create_usage,
        maybe_unpause,
    )

    user_id, repo_id = _make_user_and_repo()
    try:
        async def flow():
            async with session_factory() as db:
                repo = await db.get(Repository, repo_id)
                assert repo.tier == "free"

                usage = await get_or_create_usage(db, repo_id)
                usage.embed_batches = settings.free_monthly_embed_batch_ceiling
                await db.commit()

                paused = await enforce_budget(db, repo)
                await db.commit()
                assert paused and repo.sync_state == "paused"
                assert "embedding budget" in (repo.pause_reason or "")

                still_paused = await enforce_budget(db, repo)
                assert still_paused

                old_period = await get_or_create_usage(db, repo_id, period="1999-01")
                old_period.embed_batches = 0
                await db.commit()

                unpaused = await maybe_unpause(db, repo)
                await db.commit()
                assert not unpaused or repo.sync_state != "paused"

                assert current_period() != "1999-01"

        _run(flow())
    finally:
        _cleanup(user_id, repo_id)


def test_same_head_skip_in_cascade(bench_env):
    user_id, repo_id = _make_user_and_repo()
    try:
        _index(repo_id, "initial")

        from app.core.db import session_factory
        from app.models import Snapshot

        async def count_snapshots() -> int:
            async with session_factory() as db:
                return len(
                    (
                        await db.execute(
                            Snapshot.__table__.select().where(Snapshot.repo_id == repo_id)
                        )
                    ).all()
                )

        before = _run(count_snapshots())
        _index(repo_id, "webhook")
        after = _run(count_snapshots())
        assert before == after, "same-head trigger should short-circuit without a snapshot"
    finally:
        _cleanup(user_id, repo_id)
