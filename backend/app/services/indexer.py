"""Sync pipeline: full rebuilds and the diff-driven incremental cascade
(spec sections 5-7.4 stages 1-8, I-1, I-11 through I-15)."""

import asyncio
import shutil
import tempfile
import uuid
from pathlib import Path

import httpx
from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import session_factory
from app.models import Chunk, RepoFile, Repository, Snapshot, Symbol, SymbolReference
from app.services.chunking.engine import ChunkAssembler
from app.services.chunking.grammars import detect_language
from app.services.chunking.regions import RegionExtractor
from app.services.embeddings import EmbeddingClient
from app.services.ingestion.walker import FileSelector, extract_tarball
from app.services.sync.diff import DiffUnavailable, resolve_diff
from app.services.sync.reconcile import ActiveChunkInfo, DraftInfo, plan_reconciliation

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
    from app.services.usage import enforce_budget, maybe_unpause, record_usage

    repo = await db.get(Repository, repo_id)
    if repo is None or not repo.full_name:
        raise RuntimeError("repository not found")

    if repo.sync_state == "paused" and trigger != "repair":
        await maybe_unpause(db, repo)
        await db.commit()
        if repo.sync_state == "paused":
            return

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

    base_sha = repo.indexed_commit_sha
    changes = None
    if base_sha and trigger not in ("initial", "repair"):
        async with _github_client() as client:
            try:
                changes = await resolve_diff(
                    client,
                    repo.full_name,
                    base_sha,
                    head_sha,
                    settings.compare_api_file_cap,
                )
            except DiffUnavailable:
                trigger = "repair"
                changes = None
        if changes is not None and changes.truncated:
            changes = None

    tarball_path = workspace / f"{repo_id}-{head_sha[:12]}.tar.gz"
    async with _github_client() as client:
        await download_tarball(client, repo.full_name, repo.default_branch, tarball_path)

    extract_root = None
    # I-11 idempotency: a repair at a head that already has a snapshot row
    # reuses it (reset to building) instead of violating the per-commit
    # uniqueness constraint.
    snapshot = await db.scalar(
        select(Snapshot).where(Snapshot.repo_id == repo_id, Snapshot.commit_sha == head_sha)
    )
    if snapshot is None:
        snapshot = Snapshot(
            repo_id=repo_id,
            commit_sha=head_sha,
            parent_snapshot_id=None,
            status="building",
            trigger=trigger if changes is None else f"{trigger}+diff",
        )
        db.add(snapshot)
    else:
        snapshot.status = "building"
        snapshot.trigger = trigger if changes is None else f"{trigger}+diff"
    await db.flush()

    try:
        extract_dir = tempfile.mkdtemp(prefix="codeatlas-", dir=str(workspace))
        extract_root, files = extract_tarball(str(tarball_path), extract_dir)

        selector = FileSelector(max_file_bytes=settings.max_file_bytes)
        selected = selector.select(extract_root, files)
        selected_map = {item.path: item for item in selected}

        if changes is None:
            stats = await _apply_full_rebuild(db, repo_id, snapshot.id, selected, repo.full_name)
            symbol_scope = set(selected_map.keys())
            symbol_contents = dict(selected_map.items()) and {
                p: item.content for p, item in selected_map.items()
            }
        else:
            stats = await _apply_incremental(
                db,
                repo_id,
                snapshot.id,
                changes,
                selected_map,
                repo.full_name,
            )
            symbol_scope = stats["touched_paths"]
            symbol_contents = {
                p: item.content for p, item in selected_map.items() if p in symbol_scope
            }

        snapshot.files_added = stats["files_added"]
        snapshot.files_modified = stats["files_modified"]
        snapshot.files_deleted = stats["files_deleted"]
        snapshot.chunks_reused = stats["chunks_reused"]
        snapshot.chunks_embedded = stats["chunks_embedded"]

        await record_usage(
            db,
            repo_id,
            "embed_batches",
            -(-stats["chunks_embedded"] // settings.embed_batch_size),
        )
        await db.commit()

        await _refresh_symbols(
            db,
            repo_id,
            snapshot.id,
            symbol_contents,
            symbol_scope,
        )

        await _activate(db, repo_id, snapshot.id, head_sha)

        from app.services.docs.graph import run_docs_generation

        if settings.docs_enabled:
            try:
                await run_docs_generation(repo_id, snapshot.id, trigger)
            except Exception:
                await db.rollback()

        await _finish_sync(db, repo_id)

        # Cost gate for subsequent syncs (spec 13.2): the completed sync
        # stays live and readable, but a breached ceiling pauses the repo
        # with a visible reason instead of silently continuing.
        fresh = await db.get(Repository, repo_id)
        if fresh is not None:
            await enforce_budget(db, fresh)
            await db.commit()
    finally:
        if extract_root:
            shutil.rmtree(extract_root, ignore_errors=True)
        tarball_path.unlink(missing_ok=True)


async def _assemble_selected(
    repo_id: uuid.UUID, full_name: str, selected_map: dict[str, object], paths: set[str]
) -> list:
    assembler = ChunkAssembler(str(repo_id), full_name)
    drafts: list = []
    for path in sorted(paths):
        item = selected_map.get(path)
        if item is not None:
            drafts.extend(assembler.assemble(path, item.content))
    return drafts


async def _apply_full_rebuild(
    db: AsyncSession,
    repo_id: uuid.UUID,
    snapshot_id: uuid.UUID,
    selected,
    full_name: str,
) -> dict:
    await _replace_repo_files(db, repo_id, selected)

    drafts = await _assemble_selected(
        repo_id, full_name, {item.path: item for item in selected}, {i.path for i in selected}
    )

    await db.execute(
        update(Chunk)
        .where(Chunk.repo_id == repo_id, Chunk.retired_at_snapshot.is_(None))
        .values(retired_at_snapshot=snapshot_id)
    )
    reuse_map = await _insert_chunks(db, repo_id, snapshot_id, drafts)
    embedded = await _embed_missing(db, drafts, reuse_map)

    return {
        "files_added": len(selected),
        "files_modified": 0,
        "files_deleted": 0,
        "chunks_reused": len(reuse_map),
        "chunks_embedded": embedded,
        "touched_paths": {item.path for item in selected},
    }


async def _apply_incremental(
    db: AsyncSession,
    repo_id: uuid.UUID,
    snapshot_id: uuid.UUID,
    changes,
    selected_map: dict[str, object],
    full_name: str,
) -> dict:
    affected = changes.changed_paths | changes.retired_paths

    active_rows = (
        await db.execute(
            select(Chunk.chunk_key, Chunk.file_path, Chunk.content_hash).where(
                Chunk.repo_id == repo_id,
                Chunk.retired_at_snapshot.is_(None),
                Chunk.file_path.in_(affected),
            )
        )
    ).all()
    active_infos = [ActiveChunkInfo(k, f, h) for k, f, h in active_rows]

    parseable = changes.changed_paths & set(selected_map.keys())
    drafts = await _assemble_selected(repo_id, full_name, selected_map, parseable)
    draft_infos = [DraftInfo(d.chunk_key, d.file_path, d.content_hash) for d in drafts]

    plan = plan_reconciliation(changes, active_infos, draft_infos)

    if plan.retire_keys:
        await db.execute(
            update(Chunk)
            .where(Chunk.repo_id == repo_id, Chunk.chunk_key.in_(plan.retire_keys))
            .values(retired_at_snapshot=snapshot_id)
        )
    if plan.touch_keys:
        await db.execute(
            update(Chunk)
            .where(Chunk.repo_id == repo_id, Chunk.chunk_key.in_(plan.touch_keys))
            .values(last_seen_snapshot=snapshot_id)
        )

    inserts = [d for d in drafts if d.chunk_key in {i.chunk_key for i in plan.insert_drafts}]
    reuse_map = await _insert_chunks(db, repo_id, snapshot_id, inserts)
    embedded = await _embed_missing(db, inserts, reuse_map)

    if changes.retired_paths:
        await db.execute(
            delete(RepoFile).where(
                RepoFile.repo_id == repo_id, RepoFile.path.in_(changes.retired_paths)
            )
        )
    for path in sorted(parseable):
        await db.execute(delete(RepoFile).where(RepoFile.repo_id == repo_id, RepoFile.path == path))
        item = selected_map[path]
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

    touched = changes.changed_paths & set(selected_map.keys())
    return {
        "files_added": len(changes.added) + len(changes.renamed),
        "files_modified": len(changes.modified),
        "files_deleted": len(changes.deleted) + len(changes.renamed),
        "chunks_reused": len(reuse_map),
        "chunks_embedded": embedded,
        "touched_paths": touched | changes.retired_paths,
    }


async def _replace_repo_files(db, repo_id, selected) -> None:
    await db.execute(delete(RepoFile).where(RepoFile.repo_id == repo_id))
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


async def _insert_chunks(
    db: AsyncSession, repo_id: uuid.UUID, snapshot_id: uuid.UUID, drafts
) -> dict[str, list[float]]:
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

    seen: set[str] = set()
    for draft in drafts:
        if draft.chunk_key in seen:
            continue
        seen.add(draft.chunk_key)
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


async def _refresh_symbols(
    db: AsyncSession,
    repo_id: uuid.UUID,
    snapshot_id: uuid.UUID,
    file_contents: dict[str, str],
    scope_paths: set[str],
) -> None:
    """Stage 5-lite: definition rows for changed files plus naive name-match
    references (explicitly approximate per spec section 4.3)."""
    scope = sorted(scope_paths)
    if not scope:
        return

    await db.execute(
        delete(SymbolReference).where(
            SymbolReference.repo_id == repo_id,
            SymbolReference.referencing_file.in_(scope),
        )
    )
    await db.execute(delete(Symbol).where(Symbol.repo_id == repo_id, Symbol.file_path.in_(scope)))

    defined: dict[str, list[Symbol]] = {}
    for path in scope:
        content = file_contents.get(path)
        if content is None:
            continue
        language = detect_language(path)
        if (
            language is None
            or language
            not in __import__("app.services.chunking.grammars", fromlist=["SPECS"]).SPECS
        ):
            continue
        try:
            regions = RegionExtractor().extract(language, content.encode("utf-8"))
        except Exception:
            continue
        for region in regions:
            symbol = Symbol(
                repo_id=repo_id,
                name=region.name,
                symbol_path=region.symbol_path,
                kind=region.kind,
                file_path=path,
                start_line=region.start_line,
                end_line=region.end_line,
                is_exported=region.exported,
                snapshot_id=snapshot_id,
            )
            db.add(symbol)
            defined.setdefault(region.name, []).append(symbol)
    await db.flush()

    if not defined:
        await db.commit()
        return

    import re as regex_module

    patterns = {name: regex_module.compile(rf"\b{regex_module.escape(name)}\b") for name in defined}
    reference_cap = 500
    inserted = 0
    for other_path, content in file_contents.items():
        if inserted >= reference_cap:
            break
        for line_no, line in enumerate(content.split("\n"), start=1):
            for name, pattern in patterns.items():
                if inserted >= reference_cap:
                    break
                if not pattern.search(line):
                    continue
                for symbol in defined[name]:
                    if (
                        symbol.file_path == other_path
                        and symbol.start_line <= line_no <= symbol.end_line
                    ):
                        continue
                    db.add(
                        SymbolReference(
                            repo_id=repo_id,
                            symbol_id=symbol.id,
                            referencing_file=other_path,
                            line=line_no,
                            snapshot_id=snapshot_id,
                        )
                    )
                    inserted += 1

    # Link graph rows to chunks so retrieval stage D can walk edges
    # (spec section 10.1): definitions resolve by symbol_path, references
    # by line containment in the referencing file's active chunks.
    await db.execute(
        text(
            """
            update symbols s set defining_chunk_id = c.id
            from chunks c
            where c.repo_id = s.repo_id and s.defining_chunk_id is null
              and c.file_path = s.file_path and c.retired_at_snapshot is null
              and c.symbol_path = s.symbol_path
            """
        )
    )
    await db.execute(
        text(
            """
            update symbol_references r set referencing_chunk_id = c.id
            from chunks c
            where c.repo_id = r.repo_id and r.referencing_chunk_id is null
              and c.file_path = r.referencing_file and c.retired_at_snapshot is null
              and r.line between c.start_line and c.end_line
            """
        )
    )
    await db.commit()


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


async def _finish_sync(db: AsyncSession, repo_id: uuid.UUID) -> None:
    await db.rollback()
    await db.execute(
        update(Repository)
        .where(Repository.id == repo_id)
        .values(sync_state="idle", sync_error=None)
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

    if not settings.docs_enabled:
        await _finish_sync(db, repo_id)
        return

    try:
        await run_docs_generation(repo_id, active_snapshot_id, "manual")
    except Exception:
        await db.rollback()
    await _finish_sync(db, repo_id)


async def reap_interrupted_syncs() -> None:
    """Startup reaper: single-worker beta assumption — any 'building' snapshot
    at boot belongs to a dead process (spec section 14, worker crash row)."""
    async with session_factory() as db:
        await db.execute(
            update(Snapshot).where(Snapshot.status == "building").values(status="failed")
        )
        await db.execute(
            update(Repository)
            .where(Repository.sync_state.in_(("syncing", "queued")))
            .values(sync_state="idle", sync_error="interrupted by restart — re-sync to retry")
        )
        await db.commit()
