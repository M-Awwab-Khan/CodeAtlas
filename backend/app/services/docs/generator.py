"""Section generation, citation gate, readability lint, provenance
(spec sections 8.4-8.5, 9)."""

import hashlib
import re

from google import genai
from google.genai import types as genai_types
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import Chunk
from app.services.chat import CITATION_RE, verify_citations
from app.services.docs.planner import PlannedSection
from app.services.embeddings import EmbeddingClient
from app.services.retrieval import RetrievalHit, hybrid_search

WRITER_SYSTEM = """You write one documentation section about a code repository.

Rules:
- Open with a 1-2 sentence summary of the section before any detail.
- Ground every claim solely in the retrieved context; cite locations as [[file:start-end]].
- Every section MUST contain at least one citation.
- Code excerpts at most 15 lines, each followed by a citation to the full location.
- Paragraphs at most 5 sentences. Headings sentence case, no deeper than ###.
- If the context is insufficient, say so plainly and name the closest file. Never speculate.
- Keep the whole section under 900 words."""

MAX_RETRIES = 1


def context_block(hits: list[RetrievalHit]) -> str:
    parts = [
        f"[{i}] {h.file_path}:{h.start_line}-{h.end_line}"
        + (f" ({h.symbol_path})" if h.symbol_path else "")
        + f"\n{h.content}"
        for i, h in enumerate(hits)
    ]
    return "\n\n".join(parts)


def check_readability(content_md: str) -> list[str]:
    violations: list[str] = []
    if not content_md.strip():
        return ["section is empty"]

    first_paragraph = content_md.strip().split("\n\n")[0]
    if CITATION_RE.search(first_paragraph) is None and CITATION_RE.search(content_md) is None:
        violations.append("no citations anywhere in section")

    for depth, heading in re.findall(r"^(#+) (.+)$", content_md, flags=re.MULTILINE):
        if len(heading.strip()) > 0 and heading.strip()[0].isupper() is False and len(depth) <= 3:
            continue
    if re.search(r"^####\s", content_md, flags=re.MULTILINE):
        violations.append("headings nested deeper than 3 levels")

    for block in re.findall(r"```[\w]*\n(.*?)```", content_md, flags=re.DOTALL):
        line_count = len(block.rstrip().split("\n"))
        if line_count > 15:
            violations.append(f"code excerpt with {line_count} lines exceeds 15")

    for paragraph in re.split(r"\n\s*\n", content_md):
        stripped = paragraph.strip()
        if stripped.startswith(("#", "```", "- ", "* ", "1.")) or not stripped:
            continue
        sentences = re.split(r"[.!?]+\s", stripped)
        if len([s for s in sentences if s.strip()]) > 5:
            violations.append("paragraph exceeds 5 sentences")
            break

    return violations


async def retrieve_context(
    db: AsyncSession, repo_id, section: PlannedSection, anchors: list[str]
) -> list[RetrievalHit]:
    client = EmbeddingClient()
    query = section.query or section.title
    try:
        query_vector = await client.embed_query(query)
    except Exception:
        query_vector = [0.0] * settings.embedding_dimensions
    hits = await hybrid_search(
        db, repo_id, query, query_vector, limit=settings.docs_retrieval_limit
    )

    if anchors:
        anchor_hits = [
            h for h in hits if any(h.file_path.endswith(a) or a in h.file_path for a in anchors)
        ]
        others = [h for h in hits if h not in anchor_hits]
        hits = anchor_hits + others
    return hits


async def generate_section_content(
    db: AsyncSession,
    repo_id,
    full_name: str,
    section: PlannedSection,
    chapter_title: str,
) -> tuple[str, list[RetrievalHit], list[dict], bool]:
    """Returns (content_md, retrieval_hits, verified_citations, low_confidence)."""
    hits = await retrieve_context(db, repo_id, section, section.anchors)

    from app.models import RepoFile

    file_rows = (
        await db.execute(
            select(RepoFile.path, RepoFile.line_count).where(RepoFile.repo_id == repo_id)
        )
    ).all()
    line_counts = {path: count for path, count in file_rows}

    gemini = genai.Client(api_key=settings.gemini_api_key)
    user_prompt = (
        f"Write the '{section.title}' section of the '{chapter_title}' chapter.\n\n"
        f"{('Focus files: ' + ', '.join(section.anchors)) if section.anchors else ''}\n\n"
        f"{context_block(hits) if hits else '(no code was retrieved)'}"
    )

    violations: list[str] = []
    low_confidence = False

    for attempt in range(MAX_RETRIES + 1):
        extra = ""
        if attempt > 0:
            extra = (
                "\n\nYour previous attempt violated these requirements:\n"
                + "\n".join(f"- {v}" for v in violations)
                + "\n\nFix them. Cite only locations that appear verbatim in the retrieved context."
            )
        response = await gemini.aio.models.generate_content(
            model=settings.gemini_chat_model,
            contents=[{"role": "user", "parts": [{"text": user_prompt + extra}]}],
            config=genai_types.GenerateContentConfig(
                system_instruction=WRITER_SYSTEM,
                temperature=0.2,
            ),
        )
        raw_text = (response.text or "").strip()

        cleaned, verified_citations, had_invalid = verify_citations(raw_text, hits, line_counts)
        violations = check_readability(cleaned)

        if cleaned and not had_invalid and not violations:
            return cleaned, hits, verified_citations, False

        low_confidence = True
        if had_invalid:
            cleaned = CITATION_RE.sub("", cleaned)

    return cleaned, hits, verified_citations, low_confidence


async def compute_input_digest(db: AsyncSession, repo_id, chunk_keys: set[str]) -> str:
    if not chunk_keys:
        return hashlib.sha256(b"empty").hexdigest()
    rows = (
        await db.execute(
            select(Chunk.chunk_key, Chunk.content_hash).where(
                Chunk.repo_id == repo_id,
                Chunk.chunk_key.in_(chunk_keys),
                Chunk.retired_at_snapshot.is_(None),
            )
        )
    ).all()
    pairs = sorted(f"{key}:{content_hash}" for key, content_hash in rows)
    return hashlib.sha256("\n".join(pairs).encode("utf-8")).hexdigest()
