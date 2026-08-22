"""Full-index pipeline: ingestion, chunking, hash-reuse, embedding, and the
transactional snapshot activation that keeps readers consistent (spec sections
5, 6, 7.4 stages 1-4 and 8, I-1, I-12)."""

import asyncio
import shutil
import tempfile
import uuid
from pathlib import Path

import httpx
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import session_factory
from app.models import Chunk, RepoFile, Repository, Snapshot
from app.services.chunking.engine import ChunkAssembler
from app.services.embeddings import EmbeddingClient
from app.services.ingestion.walker import FileSelector, extract_tarball

_repo_locks: dict[str, asyncio.Lock] = {}


def _lock_for(repo_id: uuid.UUID) -> asyncio.Lock:
    return _repo_locks.setdefault(str(repo_id), asyncio.Lock())


class GitHubError(RuntimeError):
    pass


async def fetch_head_sha(client: httpx.AsyncClient, full_name: str, branch: str) -> str:
    response = await client.get(
        f"https://api.github.com/repos/{full_name}/commits/{branch}",
        headers={"Accept": "application/vnd.github+json"},
    )
    if response.status_code != 200:
        raise GitHubError(f"could not resolve {full_name}@{branch}: HTTP {response.status_code}")
    return response.json()["sha"]


async def download_tarball(
    client: httpx.AsyncClient, full_name: str, branch: str, destination: Path
) -> None:
    async with client.stream(
        "GET", f"https://codeload.github.com/{full_name}/tar.gz/refs/heads/{branch}"
    ) as response:
        if response.status_code != 200:
            raise GitHubError(
                f"could not download archive for {full_name}@{branch}: HTTP {response.status_code}"
            )
        with destination.open("wb") as fh:
            async for chunk in response.aiter_bytes():
                fh.write(chunk)


def _github_client() -> httpx.AsyncClient:
    headers = {"Accept": "application/vnd.github+json"}
    if settings.github_token:
        headers["Authorization"] = f"Bearer {settings.github_token}"
    return httpx.AsyncClient(headers=headers, timeout=60.0, follow_redirects=True)


async def index_repository(repo_id: uuid.UUID, trigger: str) -> None:
    async with _lock_for(repo_id), session_factory() as db:
        try:
            await _run_index(db, repo_id, trigger)
        except Exception as error:
            await db.rollback()
            await _mark_failed(db, repo_id, error)


async def _mark_failed(db: AsyncSession, repo_id: uuid.UUID, error: Exception) -> None:
    await db.execute(
        update(Snapshot)
        .where(Snapshot.repo_id == repo_id, Snapshot.status == "building")
        .values(status="failed")
    )
    await db.execute(
        update(Repository)
        .where(Repository.id == repo_id)
        .values(sync_state="failed", sync_error=str(error)[:500])
    )
    await db.commit()


async def _run_index(db: AsyncSession, repo_id: uuid.UUID, trigger: str) -> None:
    repo = await db.get(Repository, repo_id)
    if repo is None or not repo.full_name:
        raise RuntimeError("repository not found")

    await db.execute(
        update(Repository).where(Repository.id == repo_id).values(sync_state="syncing")
    )
    await db.commit()

    workspace = Path(settings.workspace_dir)
    workspace.mkdir(parents=True, exist_ok=True)

    async with _github_client() as client:
        head_sha = await fetch_head_sha(client, repo.full_name, repo.default_branch)

    if head_sha == repo.indexed_commit_sha and trigger != "repair":
        await _run_pending_docs_if_any(db, repo_id, trigger)
        return

    tarball_path = workspace / f"{repo_id}-{head_sha[:12]}.tar.gz"
    async with _github_client() as client:
        await download_tarball(client, repo.full_name, repo.default_branch, tarball_path)

    extract_root = None
    snapshot = Snapshot(
        repo_id=repo_id,
        commit_sha=head_sha,
        parent_snapshot_id=None,
        status="building",
        trigger=trigger,
    )
    db.add(snapshot)
    await db.flush()

    try:
        extract_dir = tempfile.mkdtemp(prefix="codeatlas-", dir=str(workspace))
        extract_root, files = extract_tarball(str(tarball_path), extract_dir)

        selector = FileSelector(max_file_bytes=settings.max_file_bytes)
        selected = selector.select(extract_root, files)

        await _replace_repo_files(db, repo_id, snapshot.id, selected)

        assembler = ChunkAssembler(str(repo_id), repo.full_name)
        drafts = []
        for item in selected:
            drafts.extend(assembler.assemble(item.path, item.content))

        reused_vectors = await _retire_and_reuse(db, repo_id, snapshot.id, drafts)
        embedded_count = await _embed_missing(db, drafts, reused_vectors)

        snapshot.files_added = len(selected)
        snapshot.chunks_reused = len(reused_vectors)
        snapshot.chunks_embedded = embedded_count
        await _activate(db, repo_id, snapshot.id, head_sha)

        from app.services.docs.graph import run_docs_generation

        try:
            await run_docs_generation(repo_id, snapshot.id, trigger)
        except Exception:
            await db.rollback()

        await _finish_sync(db, repo_id)
    finally:
        if extract_root:
            shutil.rmtree(extract_root, ignore_errors=True)
        tarball_path.unlink(missing_ok=True)


async def _replace_repo_files(db, repo_id, snapshot_id, selected) -> None:
    await db.execute(RepoFile.__table__.delete().where(RepoFile.__table__.c.repo_id == repo_id))
    for item in selected:
        db.add(
            RepoFile(
                repo_id=repo_id,
                path=item.path,
                content_sha256=item.content_sha256,
                content=item.content,
                byte_size=item.byte_size,
                line_count=item.line_count,
            )
        )


async def _retire_and_reuse(
    db: AsyncSession, repo_id: uuid.UUID, snapshot_id: uuid.UUID, drafts
) -> dict[str, list[float]]:
    await db.execute(
        update(Chunk)
        .where(Chunk.repo_id == repo_id, Chunk.retired_at_snapshot.is_(None))
        .values(retired_at_snapshot=snapshot_id)
    )

    hashes = {d.content_hash for d in drafts}
    reuse_map: dict[str, list[float]] = {}
    if hashes:
        result = await db.execute(
            select(Chunk.content_hash, Chunk.embedding)
            .where(
                Chunk.repo_id == repo_id,
                Chunk.content_hash.in_(hashes),
                Chunk.embedding.is_not(None),
            )
            .distinct()
        )
        for content_hash_value, embedding in result:
            if embedding is not None and content_hash_value not in reuse_map:
                reuse_map[content_hash_value] = list(embedding)

    seen_keys: set[str] = set()
    for draft in drafts:
        if draft.chunk_key in seen_keys:
            continue
        seen_keys.add(draft.chunk_key)
        db.add(
            Chunk(
                repo_id=repo_id,
                chunk_key=draft.chunk_key,
                content_hash=draft.content_hash,
                file_path=draft.file_path,
                language=draft.language,
                chunk_type=draft.chunk_type,
                symbol_path=draft.symbol_path,
                start_line=draft.start_line,
                end_line=draft.end_line,
                content=draft.content,
                embed_text=draft.embed_text,
                embedding=reuse_map.get(draft.content_hash),
                first_seen_snapshot=snapshot_id,
                last_seen_snapshot=snapshot_id,
            )
        )
    await db.flush()
    return reuse_map


async def _embed_missing(db: AsyncSession, drafts, reuse_map) -> int:
    pending_keys = sorted({d.chunk_key for d in drafts if d.content_hash not in reuse_map})
    if not pending_keys:
        return 0

    by_key = {d.chunk_key: d for d in drafts}
    texts = [by_key[key].embed_text for key in pending_keys]

    try:
        client = EmbeddingClient()
        vectors = await client.embed_documents(texts)
    except Exception:
        return 0

    key_to_id = {
        chunk_key: chunk_id
        for chunk_id, chunk_key in (
            await db.execute(
                select(Chunk.id, Chunk.chunk_key).where(Chunk.chunk_key.in_(pending_keys))
            )
        )
    }

    from sqlalchemy import text

    stmt = text("update chunks set embedding = cast(:embedding as vector) where id = :chunk_id")
    params = [
        {
            "chunk_id": str(key_to_id[key]),
            "embedding": "[" + ",".join(f"{v:g}" for v in vector) + "]",
        }
        for key, vector in zip(pending_keys, vectors, strict=True)
        if key in key_to_id
    ]
    if params:
        await db.execute(stmt, params)
    await db.flush()
    return len(params)


async def _activate(db: AsyncSession, repo_id: uuid.UUID, snapshot_id: uuid.UUID, sha: str) -> None:
    """Stage 8 snapshot swap. Keeps sync_state='syncing' — doc generation
    owns the final transition to idle (§12.2 lifecycle)."""
    await db.execute(
        update(Snapshot)
        .where(Snapshot.repo_id == repo_id, Snapshot.status == "active")
        .values(status="superseded")
    )
    await db.execute(update(Snapshot).where(Snapshot.id == snapshot_id).values(status="active"))
    await db.execute(
        update(Repository)
        .where(Repository.id == repo_id)
        .values(indexed_commit_sha=sha, sync_state="syncing")
    )
    await db.commit()


async def _run_pending_docs_if_any(db: AsyncSession, repo_id: uuid.UUID, trigger: str) -> None:
    """Same-commit sync: skip re-indexing, but finish any incomplete docs."""
    from sqlalchemy import func as sa_func

    from app.models import DocSection
    from app.services.docs.graph import run_docs_generation

    pending = await db.scalar(
        select(sa_func.count(DocSection.id)).where(
            DocSection.repo_id == repo_id,
            DocSection.state.in_(("stale", "regenerating", "failed")),
        )
    )
    active_snapshot_id = await db.scalar(
        select(Snapshot.id).where(Snapshot.repo_id == repo_id, Snapshot.status == "active")
    )

    if not pending or not active_snapshot_id:
        await db.execute(
            update(Repository)
            .where(Repository.id == repo_id)
            .values(sync_state="idle", sync_error=None)
        )
        await db.commit()
        return

    try:
        await run_docs_generation(repo_id, active_snapshot_id, "manual")
    except Exception:
        await db.rollback()
    await _finish_sync(db, repo_id)


async def _finish_sync(db: AsyncSession, repo_id: uuid.UUID) -> None:
    await db.rollback()
    await db.execute(
        update(Repository)
        .where(Repository.id == repo_id)
        .values(sync_state="idle", sync_error=None)
    )
    await db.commit()
