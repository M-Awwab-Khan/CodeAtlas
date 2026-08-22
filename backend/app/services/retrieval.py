"""Hybrid retrieval per spec section 10: one round trip, RRF fusion."""

import uuid
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

HYBRID_SQL = text(
    """
    with dense as (
        select id, chunk_key, file_path, symbol_path, start_line, end_line,
               content,
               1 - (embedding <=> cast(:query_vector as vector)) as similarity,
               row_number() over (
                   order by embedding <=> cast(:query_vector as vector)
               ) as rank
        from chunks
        where repo_id = :repo_id and retired_at_snapshot is null and embedding is not null
        limit 40
    ),
    lexical as (
        select id, chunk_key, file_path, symbol_path, start_line, end_line,
               content, null::float as similarity,
               row_number() over (order by ts_rank_cd(fts, query) desc) as rank
        from chunks, websearch_to_tsquery('english', :query) query
        where repo_id = :repo_id and retired_at_snapshot is null and fts @@ query
        limit 40
    )
    select chunk_key, file_path, symbol_path, start_line, end_line, content,
           'dense' as source, rank from dense
    union all
    select chunk_key, file_path, symbol_path, start_line, end_line, content,
           'lexical' as source, rank from lexical
    """
)

RRF_K = 60


@dataclass(slots=True)
class RetrievalHit:
    chunk_key: str
    file_path: str
    symbol_path: str | None
    start_line: int
    end_line: int
    content: str
    score: float
    retrieval_source: str
    similarity: float | None = None


def rrf_fuse(rows: list[dict]) -> list[RetrievalHit]:
    scores: dict[str, float] = {}
    hits: dict[str, dict] = {}
    sources: dict[str, set[str]] = {}
    similarities: dict[str, float] = {}
    for row in rows:
        key = row["chunk_key"]
        scores[key] = scores.get(key, 0.0) + 1.0 / (RRF_K + row["rank"])
        hits.setdefault(
            key,
            {
                "file_path": row["file_path"],
                "symbol_path": row["symbol_path"],
                "start_line": row["start_line"],
                "end_line": row["end_line"],
                "content": row["content"],
            },
        )
        sources.setdefault(key, set()).add(row["source"])
        if row.get("similarity") is not None:
            similarities[key] = max(similarities.get(key, 0.0), row["similarity"])

    fused: list[RetrievalHit] = []
    for key, score in scores.items():
        entry = hits[key]
        found_in = sources[key]
        source_label = "both" if len(found_in) == 2 else next(iter(found_in))
        fused.append(
            RetrievalHit(
                chunk_key=key,
                file_path=entry["file_path"],
                symbol_path=entry["symbol_path"],
                start_line=entry["start_line"],
                end_line=entry["end_line"],
                content=entry["content"],
                score=score,
                retrieval_source=source_label,
                similarity=similarities.get(key),
            )
        )
    fused.sort(key=lambda h: h.score, reverse=True)
    return fused


async def hybrid_search(
    db: AsyncSession,
    repo_id: uuid.UUID,
    query: str,
    query_vector: list[float],
    limit: int = 10,
) -> list[RetrievalHit]:
    result = await db.execute(
        HYBRID_SQL,
        {
            "repo_id": repo_id,
            "query": query,
            "query_vector": "[" + ",".join(f"{v:g}" for v in query_vector) + "]",
        },
    )
    rows = [dict(row._mapping) for row in result]
    return rrf_fuse(rows)[:limit]
