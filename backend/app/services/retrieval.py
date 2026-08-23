"""Hybrid retrieval per spec section 10: one round trip, RRF fusion."""

import uuid
from dataclasses import dataclass

from sqlalchemy import bindparam as sqlalchemy_bindparam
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

GRAPH_EXPANSION_SQL = text(
    """
    with top_chunks as (
        select id, chunk_key from chunks
        where repo_id = :repo_id and retired_at_snapshot is null
          and chunk_key in :top_keys
    ),
    defined_by_top as (
        select s.id, s.defining_chunk_id
        from symbols s join top_chunks t on s.defining_chunk_id = t.id
    ),
    inbound as (
        select r.referencing_chunk_id as chunk_id
        from symbol_references r join defined_by_top d on r.symbol_id = d.id
        where r.referencing_chunk_id is not null
    ),
    referenced_by_top as (
        select r.symbol_id
        from symbol_references r join top_chunks t on r.referencing_chunk_id = t.id
    ),
    outbound as (
        select s.defining_chunk_id as chunk_id
        from symbols s join referenced_by_top rb on s.id = rb.symbol_id
        where s.defining_chunk_id is not null
    )
    select distinct c.chunk_key, c.file_path, c.symbol_path, c.start_line, c.end_line,
           c.content
    from chunks c
    join (
        select chunk_id from inbound
        union
        select chunk_id from outbound
    ) edges on edges.chunk_id = c.id
    where c.repo_id = :repo_id and c.retired_at_snapshot is null
      and c.chunk_key not in :top_keys
    limit :cap
    """
)

RRF_K = 60

GRAPH_TOP_N = 5
GRAPH_CAP = 10
GRAPH_MULTIPLIER = 0.7

# Expanding IN() params need explicit declaration on text() clauses.
GRAPH_EXPANSION_SQL = GRAPH_EXPANSION_SQL.bindparams(
    sqlalchemy_bindparam("top_keys", expanding=True)
)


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


def merge_graph_hits(
    fused: list[RetrievalHit], graph_rows: list[dict]
) -> list[RetrievalHit]:
    """Stage D (spec 10.1): expanded chunks enter at GRAPH_MULTIPLIER so they
    cannot outrank direct hits. Deduplication against the final selection
    happens in select_final — filtering here against the whole candidate
    pool would erase neighbors that simply ranked below the cutoff."""
    additions: list[RetrievalHit] = []
    seen: set[str] = set()
    for row in graph_rows:
        key = row["chunk_key"]
        if key in seen:
            continue
        seen.add(key)
        additions.append(
            RetrievalHit(
                chunk_key=key,
                file_path=row["file_path"],
                symbol_path=row["symbol_path"],
                start_line=row["start_line"],
                end_line=row["end_line"],
                content=row["content"],
                score=0.0,
                retrieval_source="graph",
            )
        )
        if len(additions) >= GRAPH_CAP:
            break

    if not fused:
        return additions

    floor = min(h.score for h in fused)
    for index, hit in enumerate(additions):
        hit.score = floor * GRAPH_MULTIPLIER * (1.0 - 0.01 * index)

    return fused + additions


def select_final(hits: list[RetrievalHit], limit: int) -> list[RetrievalHit]:
    """Apply the result limit while guaranteeing stage-D expansions a share
    of the slots — they rank below every direct hit by design, so plain
    truncation would always cut them."""
    directs = [h for h in hits if h.retrieval_source != "graph"]
    expansions = [h for h in hits if h.retrieval_source == "graph"]
    if not expansions:
        return directs[:limit]

    exp_slots = min(len(expansions), max(1, limit // 3))
    direct_slots = max(limit - exp_slots, 0)
    chosen_directs = directs[:direct_slots]
    taken = {h.chunk_key for h in chosen_directs}

    chosen_expansions: list[RetrievalHit] = []
    for hit in expansions:
        if len(chosen_expansions) >= exp_slots:
            break
        if hit.chunk_key in taken:
            continue
        taken.add(hit.chunk_key)
        chosen_expansions.append(hit)

    result = chosen_directs + chosen_expansions
    if len(result) < limit:
        for pool in (directs[direct_slots:], expansions[exp_slots:]):
            for hit in pool:
                if len(result) >= limit:
                    break
                if hit.chunk_key in taken:
                    continue
                taken.add(hit.chunk_key)
                result.append(hit)
    return result


async def hybrid_search(
    db: AsyncSession,
    repo_id: uuid.UUID,
    query: str,
    query_vector: list[float],
    limit: int = 10,
    expand_graph: bool = True,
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
    fused = rrf_fuse(rows)

    if expand_graph and fused:
        top_keys = [h.chunk_key for h in fused[:GRAPH_TOP_N]]
        graph_result = await db.execute(
            GRAPH_EXPANSION_SQL,
            {"repo_id": repo_id, "top_keys": top_keys, "cap": GRAPH_CAP * 3},
        )
        graph_rows = [dict(row._mapping) for row in graph_result]
        merged = merge_graph_hits(fused, graph_rows)
        return select_final(merged, limit)

    return fused[:limit]
