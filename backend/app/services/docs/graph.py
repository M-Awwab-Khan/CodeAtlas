"""Doc-generation pipeline as a LangGraph state machine (spec section 8.1).

Fresh mode:  START → plan → generate → commit → END
Stale mode:  START → generate(only stale targets) → commit → END
"""

import hashlib
import uuid
from typing import Any, TypedDict

from langgraph.graph import END, START, StateGraph
from sqlalchemy import func, select

from app.core.config import settings
from app.core.db import session_factory
from app.models import (
    Citation,
    DocChapter,
    DocSection,
    Repository,
    SectionProvenance,
    Snapshot,
)
from app.services.docs.generator import compute_input_digest, generate_section_content
from app.services.docs.planner import PlannedSection, plan_chapters


class DocsState(TypedDict, total=False):
    repo_id: str
    full_name: str
    snapshot_id: str
    commit_sha: str
    targets: list[str] | None


async def _doc_model() -> str:
    if settings.llm_provider == "nvidia":
        return f"nvidia/{settings.nvidia_model}"
    return f"gemini/{settings.gemini_chat_model}"


async def plan_node(state: DocsState) -> dict[str, Any]:
    repo_id = uuid.UUID(state["repo_id"])

    async with session_factory() as db:
        repo = await db.get(Repository, repo_id)
        existing = await db.scalar(select(DocChapter.id).where(DocChapter.repo_id == repo_id))
        if existing is not None:
            return {}

        chapters = await plan_chapters(
            db,
            repo_id,
            repo.full_name,
            branch=repo.default_branch,
            tier=repo.tier,
        )
        for planned in chapters:
            chapter = DocChapter(
                repo_id=repo_id,
                slug=planned.slug,
                title=planned.title,
                kind=planned.kind,
                ordering=planned.ordering,
            )
            db.add(chapter)
            await db.flush()
            for order, section in enumerate(planned.sections):
                db.add(
                    DocSection(
                        repo_id=repo_id,
                        chapter_id=chapter.id,
                        slug=section.slug,
                        title=section.title,
                        content_md="",
                        state="regenerating",
                        generated_at_commit=state["commit_sha"],
                        generator=f"codeatlas/{await _doc_model()}",
                        input_digest="",
                        ordering=order,
                    )
                )
        await db.commit()
    return {}


async def generate_node(state: DocsState) -> dict[str, Any]:
    from app.services.usage import record_usage

    repo_id = uuid.UUID(state["repo_id"])
    commit_sha = state["commit_sha"]
    targets = state.get("targets")
    generated = 0
    failed = 0
    errors: list[str] = []

    async with session_factory() as db:
        rows = (
            await db.execute(
                select(DocSection, DocChapter)
                .join(DocChapter, DocSection.chapter_id == DocChapter.id)
                .where(DocSection.repo_id == repo_id)
                .order_by(DocChapter.ordering, DocSection.ordering)
            )
        ).all()
        # Stage 7 dependency order: overview last — it may summarise the
        # other sections (§7.4).
        rows.sort(key=lambda pair: (pair[1].kind == "overview", pair[1].ordering))

        for section, chapter in rows:
            if targets is not None and f"{chapter.slug}/{section.slug}" not in targets:
                continue

            planned = PlannedSection(slug=section.slug, title=section.title)
            section_id = section.id
            try:
                content_md, hits, citations, low_confidence = await generate_section_content(
                    db, repo_id, state["full_name"], planned, chapter.title
                )

                provenance_keys = {h.chunk_key for h in hits[:5]}
                for citation in citations:
                    overlapping = [
                        h.chunk_key
                        for h in hits
                        if h.file_path == citation["path"]
                        and h.start_line <= citation["end"]
                        and citation["start"] <= h.end_line
                    ]
                    provenance_keys.update(overlapping[:3])

                digest = await compute_input_digest(db, repo_id, provenance_keys)

                await db.execute(
                    SectionProvenance.__table__.delete().where(
                        SectionProvenance.section_id == section.id
                    )
                )
                for key in provenance_keys:
                    db.add(SectionProvenance(section_id=section.id, chunk_key=key, weight=1.0))

                await db.execute(
                    Citation.__table__.delete().where(Citation.section_id == section.id)
                )
                for citation in citations:
                    db.add(
                        Citation(
                            section_id=section.id,
                            file_path=citation["path"],
                            start_line=citation["start"],
                            end_line=citation["end"],
                            commit_sha=commit_sha,
                            verified=True,
                        )
                    )

                section.content_md = content_md
                section.state = "fresh"
                section.low_confidence = low_confidence
                section.generated_at_commit = commit_sha
                section.input_digest = digest
                section.generator = f"codeatlas/{await _doc_model()}"
                await record_usage(db, repo_id, "doc_sections", 1)
                await db.commit()
                generated += 1
            except Exception as error:
                await db.rollback()
                failed += 1
                errors.append(f"{section.slug}: {str(error)[:150]}")

                if "RESOURCE_EXHAUSTED" in str(error) or "429" in str(error):
                    errors.append("quota exhausted — remaining sections deferred")
                    await _defer_remaining(db, repo_id, targets)
                    break

                section = await db.get(DocSection, section_id)
                if section is not None:
                    section.state = "failed"
                    await db.commit()

    return {"generated": generated, "failed": failed, "errors": errors}


async def _defer_remaining(db, repo_id: uuid.UUID, targets) -> None:
    """Mark untouched placeholder sections as stale so a later sync picks them up."""
    placeholders = (
        await db.scalars(
            select(DocSection).where(
                DocSection.repo_id == repo_id,
                DocSection.state == "regenerating",
            )
        )
    ).all()
    for s in placeholders:
        s.state = "stale"
    if placeholders:
        await db.commit()


async def commit_node(state: DocsState) -> dict[str, Any]:
    snapshot_id = uuid.UUID(state["snapshot_id"])
    async with session_factory() as db:
        snapshot = await db.get(Snapshot, snapshot_id)
        if snapshot is not None:
            fresh_count = await db.scalar(
                select(func.count(DocSection.id)).where(
                    DocSection.repo_id == snapshot.repo_id,
                    DocSection.state == "fresh",
                )
            )
            snapshot.sections_regenerated = fresh_count or 0
        await db.commit()
    return {}


def build_docs_graph():
    graph = StateGraph(DocsState)
    graph.add_node("plan", plan_node)
    graph.add_node("generate", generate_node)
    graph.add_node("commit", commit_node)
    graph.add_edge(START, "plan")
    graph.add_edge("plan", "generate")
    graph.add_edge("generate", "commit")
    graph.add_edge("commit", END)
    return graph.compile()


docs_graph = build_docs_graph()


def _digest_of_pairs(pairs: list[tuple[str, str]]) -> str:
    joined = "\n".join(sorted(f"{key}:{content_hash}" for key, content_hash in pairs))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


async def mark_stale_sections(db, repo_id: uuid.UUID, new_commit_chunks: bool = True) -> int:
    """Recompute input_digest for every section against the current active
    chunk set; flag mismatches as stale (spec §7.4 stage 6, I-14)."""
    from app.models import Chunk

    sections = (await db.scalars(select(DocSection).where(DocSection.repo_id == repo_id))).all()
    if not sections:
        return 0

    provenance_rows = (
        await db.execute(
            select(SectionProvenance.section_id, SectionProvenance.chunk_key)
            .join(DocSection, SectionProvenance.section_id == DocSection.id)
            .where(DocSection.repo_id == repo_id)
        )
    ).all()

    by_section: dict[uuid.UUID, list[str]] = {}
    for section_id, chunk_key in provenance_rows:
        by_section.setdefault(section_id, []).append(chunk_key)

    all_keys = {key for keys in by_section.values() for key in keys}
    hash_map: dict[str, str] = {}
    if all_keys:
        rows = (
            await db.execute(
                select(Chunk.chunk_key, Chunk.content_hash).where(
                    Chunk.repo_id == repo_id,
                    Chunk.chunk_key.in_(all_keys),
                    Chunk.retired_at_snapshot.is_(None),
                )
            )
        ).all()
        hash_map = {key: content_hash for key, content_hash in rows}

    marked = 0
    for section in sections:
        keys = by_section.get(section.id, [])
        pairs = [(key, hash_map[key]) for key in keys if key in hash_map]
        lost_fraction = 1 - (len(pairs) / len(keys)) if keys else 0
        new_digest = _digest_of_pairs(pairs)

        if new_digest != section.input_digest or lost_fraction > 0.4:
            section.state = "stale"
            marked += 1

    if marked:
        await db.commit()
    return marked


async def run_docs_generation(repo_id: uuid.UUID, snapshot_id: uuid.UUID, trigger: str) -> None:
    async with session_factory() as db:
        repo = await db.get(Repository, repo_id)
        if repo is None:
            return
        full_name = repo.full_name
        commit_sha = repo.indexed_commit_sha or ""

        targets: list[str] | None = None
        if trigger != "initial":
            marked = await mark_stale_sections(db, repo_id)
            if marked == 0:
                return
            stale_rows = (
                await db.execute(
                    select(DocSection.slug, DocChapter.slug)
                    .join(DocChapter, DocSection.chapter_id == DocChapter.id)
                    .where(DocSection.repo_id == repo_id, DocSection.state == "stale")
                )
            ).all()
            targets = [f"{chapter}/{section}" for section, chapter in stale_rows]

    await docs_graph.ainvoke(
        {
            "repo_id": str(repo_id),
            "full_name": full_name,
            "snapshot_id": str(snapshot_id),
            "commit_sha": commit_sha,
            "targets": targets,
        }
    )
