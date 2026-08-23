"""Grounded chat: query rewriting, retrieval with graph expansion, streaming,
citation verification, mechanical confidence labelling
(spec sections 9.1-9.2, 10.1, 11.1-11.5)."""

import re
import time
import uuid
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models import ChatMessage, ChatSession
from app.services.embeddings import EmbeddingClient
from app.services.llm import chunk_text, get_chat_model
from app.services.retrieval import RetrievalHit, hybrid_search

CITATION_RE = re.compile(r"\[\[(?:[a-z]+:)?([^\[\]:]+):(\d+)-(\d+)\]\]")

SCORE_FLOOR = 0.008
GROUNDED_MIN = 0.02
SIMILARITY_FLOOR = 0.19
MAX_HISTORY_TURNS = 8
REWRITE_HISTORY_TURNS = 4

REWRITE_PROMPT = """Rewrite the user's follow-up question as a standalone
search query against the codebase. Resolve pronouns and shorthand using the
conversation history. Reply with ONLY the rewritten query, no quotes or
explanation. If it is already standalone, repeat it unchanged.

Conversation:
{history}

Follow-up question: {question}"""

SYSTEM_PROMPT = """You answer questions about a code repository.
Rules:
- Ground every claim solely in the retrieved context below.
- Cite the exact location for each claim as [[path:start-end]] — never write
  prefixes like "file:" inside the brackets.
- If the context is insufficient, say so plainly and name the closest file. Do not speculate.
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


def _history_block(history: list[ChatMessage], turns: int) -> str:
    recent = list(reversed(history[: turns * 2]))
    return "\n".join(f"{m.role}: {m.content}" for m in recent)


def needs_rewrite(history_count: int) -> bool:
    """Stage A (spec 10.1): rewriting is skipped for the first turn."""
    return history_count > 0


async def rewrite_query(question: str, history: list[ChatMessage]) -> str:
    if not needs_rewrite(len(history)):
        return question
    try:
        llm = get_chat_model().bind(temperature=0.0)
        response = await llm.ainvoke(
            REWRITE_PROMPT.format(
                history=_history_block(history, REWRITE_HISTORY_TURNS),
                question=question,
            )
        )
        rewritten = (response.content or "").strip().strip('"').strip()
        return rewritten or question
    except Exception:
        return question


async def stream_answer(
    db: AsyncSession,
    session: ChatSession,
    question: str,
    send,
):

    from app.models import RepoFile, Repository

    started = time.monotonic()
    repo = await db.get(Repository, session.repo_id)

    await send({"type": "status", "stage": "retrieving"})

    history_rows = (
        await db.scalars(
            select(ChatMessage)
            .where(ChatMessage.session_id == session.id)
            .order_by(ChatMessage.created_at.desc())
            .limit(MAX_HISTORY_TURNS * 2)
        )
    ).all()

    search_query = await rewrite_query(question, history_rows)

    client = EmbeddingClient()
    try:
        query_vector = await client.embed_query(search_query)
    except Exception:
        query_vector = [0.0] * settings.embedding_dimensions
    hits = await hybrid_search(db, session.repo_id, search_query, query_vector, limit=12)

    file_rows = (
        await db.execute(
            select(RepoFile.path, RepoFile.line_count).where(RepoFile.repo_id == session.repo_id)
        )
    ).all()
    line_counts = {path: count for path, count in file_rows}

    await send({"type": "status", "stage": "generating"})

    messages: list[Any] = [SystemMessage(content=SYSTEM_PROMPT)]
    for m in reversed(history_rows):
        if m.role == "user":
            messages.append(HumanMessage(content=m.content))
        else:
            messages.append(AIMessage(content=m.content))
    messages.append(HumanMessage(content=_user_prompt(question, hits)))

    llm = get_chat_model().bind(temperature=0.1)
    collected: list[str] = []
    try:
        async for chunk in llm.astream(messages):
            text = chunk_text(chunk)
            if text:
                collected.append(text)
                await send({"type": "token", "text": text})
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
