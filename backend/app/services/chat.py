"""Grounded chat: retrieval, streaming, citation verification, mechanical
confidence labelling (spec sections 9.1-9.2, 10.1 stage A skipped in phase 1,
11.1-11.5)."""

import re
import time
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import ChatMessage, ChatSession
from app.services.embeddings import EmbeddingClient
from app.services.retrieval import RetrievalHit, hybrid_search

CITATION_RE = re.compile(r"\[\[([^\]\[:]+):(\d+)-(\d+)\]\]")

SCORE_FLOOR = 0.008
GROUNDED_MIN = 0.02
SIMILARITY_FLOOR = 0.19
MAX_HISTORY_TURNS = 8

SYSTEM_PROMPT = """You answer questions about a code repository.
Rules:
- Ground every claim solely in the retrieved context below.
- Cite the exact location for each claim using [[file/path:start-end]].
- If the context is insufficient, say so plainly and name the closest file. Never speculate.
- Keep answers short: a one-sentence summary first, then detail."""


def context_block(hits: list[RetrievalHit]) -> str:
    parts = [
        f"[{i}] {h.file_path}:{h.start_line}-{h.end_line}"
        + (f" ({h.symbol_path})" if h.symbol_path else "")
        + f"\n{h.content}"
        for i, h in enumerate(hits)
    ]
    return "\n\n".join(parts)


def verify_citations(
    text: str,
    hits: list[RetrievalHit],
    line_counts: dict[str, int],
) -> tuple[str, list[dict], bool]:
    verified: list[dict] = []
    invalid_found = False

    def replace(match: re.Match) -> str:
        nonlocal invalid_found
        path, start_s, end_s = match.group(1), match.group(2), match.group(3)
        start, end = int(start_s), int(end_s)
        valid = (
            path in line_counts
            and 1 <= start <= end <= line_counts[path]
            and any(
                h.file_path == path and h.start_line <= end and start <= h.end_line for h in hits
            )
        )
        if not valid:
            invalid_found = True
            return ""
        citation = {"path": path, "start": start, "end": end}
        if citation not in verified:
            verified.append(citation)
        return match.group(0)

    cleaned = CITATION_RE.sub(replace, text)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()
    return cleaned, verified, invalid_found


def label_confidence(hits: list[RetrievalHit], had_invalid_citations: bool) -> str:
    top_score = max((h.score for h in hits), default=0.0)
    if not hits:
        return "ungrounded"
    similarities = [h.similarity for h in hits if h.similarity is not None]
    if similarities:
        if max(similarities) < SIMILARITY_FLOOR:
            return "ungrounded"
    elif top_score < SCORE_FLOOR:
        return "ungrounded"
    if had_invalid_citations or top_score < GROUNDED_MIN:
        return "partial"
    return "grounded"


def line_count_map(file_lines: dict[str, int]) -> dict[str, int]:
    return file_lines


async def stream_answer(
    db: AsyncSession,
    session: ChatSession,
    question: str,
    send,
):
    from google import genai
    from google.genai import types as genai_types

    from app.models import RepoFile, Repository

    started = time.monotonic()
    repo = await db.get(Repository, session.repo_id)

    await send({"type": "status", "stage": "retrieving"})
    client = EmbeddingClient()
    try:
        query_vector = await client.embed_query(question)
    except Exception:
        query_vector = [0.0] * settings.embedding_dimensions
    hits = await hybrid_search(db, session.repo_id, question, query_vector, limit=12)

    file_rows = (
        await db.execute(
            select(RepoFile.path, RepoFile.line_count).where(RepoFile.repo_id == session.repo_id)
        )
    ).all()
    line_counts = {path: count for path, count in file_rows}

    await send({"type": "status", "stage": "generating"})

    history_rows = (
        await db.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == session.id)
            .order_by(ChatMessage.created_at.desc())
            .limit(MAX_HISTORY_TURNS * 2)
        )
    ).all()
    history = [
        {"role": "user" if m.role == "user" else "model", "parts": [{"text": m.content}]}
        for m in reversed(history_rows)
    ]

    contents = [*history, {"role": "user", "parts": [{"text": _user_prompt(question, hits)}]}]

    gemini = genai.Client(api_key=settings.gemini_api_key)
    collected: list[str] = []
    try:
        stream = await gemini.aio.models.generate_content_stream(
            model=settings.gemini_chat_model,
            contents=contents,
            config=genai_types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                temperature=0.1,
            ),
        )
        async for chunk in stream:
            if chunk.text:
                collected.append(chunk.text)
                await send({"type": "token", "text": chunk.text})
    except Exception as error:
        await send({"type": "error", "code": "generation_failed", "message": str(error)[:200]})
        return

    raw_text = "".join(collected)
    cleaned, verified_citations, had_invalid = verify_citations(raw_text, hits, line_counts)
    confidence = label_confidence(hits, had_invalid)

    latency_ms = int((time.monotonic() - started) * 1000)

    user_message = ChatMessage(session_id=session.id, role="user", content=question)
    assistant_message = ChatMessage(
        session_id=session.id,
        role="assistant",
        content=cleaned,
        retrieved_chunks=[],
        answered_at_commit=repo.indexed_commit_sha if repo else None,
        confidence=confidence,
        latency_ms=latency_ms,
    )
    db.add_all([user_message, assistant_message])
    await db.commit()
    await db.refresh(assistant_message)

    for citation in verified_citations:
        await send({"type": "citation", **citation})
    await send(
        {
            "type": "done",
            "confidence": confidence,
            "message_id": str(assistant_message.id),
            "commit": repo.indexed_commit_sha if repo else None,
        }
    )


def _user_prompt(question: str, hits: list[RetrievalHit]) -> str:
    if not hits:
        return f"{question}\n\n(no code was retrieved for this repository)"
    return f"{question}\n\nRetrieved context:\n{context_block(hits)}"


async def create_session(db: AsyncSession, repo_id: uuid.UUID, user_id: uuid.UUID, title=None):
    chat_session = ChatSession(repo_id=repo_id, user_id=user_id, title=title)
    db.add(chat_session)
    await db.commit()
    await db.refresh(chat_session)
    return chat_session


async def get_owned_session(db: AsyncSession, session_id: uuid.UUID, user_id: uuid.UUID):
    return await db.scalar(
        select(ChatSession).where(ChatSession.id == session_id, ChatSession.user_id == user_id)
    )
