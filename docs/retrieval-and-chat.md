# Retrieval and chat

## The retrieval contract (spec section 10)

`hybrid_search(db, repo_id, query, query_vector, limit)` in
`backend/app/services/retrieval.py` returns up to `limit` chunks, active
snapshot only (`retired_at_snapshot is null`, invariant I-18), each carrying a
`retrieval_source` diagnostic: `dense`, `lexical`, `both`, or `graph`.

### Stage A — Query preparation (`chat.py:rewrite_query`)

For follow-up turns the raw question is rewritten into a standalone search
query using the last 4 conversation turns ("what about the contour helper?"
-> "how does the contour helper function work in the OpenCV video capture
app"). First turns skip the LLM call entirely. Rewriting failures fall back to
the original question.

### Stage B — Parallel candidate generation (one SQL round trip)

A single CTE query runs both retrievals against Postgres:

- **Dense**: cosine distance over the HNSW index on `chunks.embedding`,
  top 40. Query vectors come from the embedding client with
  `task_type=retrieval_query`.
- **Lexical**: `websearch_to_tsquery` against the generated `fts` column,
  top 40 by `ts_rank_cd`.

Loading all chunks into Python for BM25 is explicitly forbidden by the spec —
it is O(repo size) per query.

Chunks with null embeddings (embedding API was down) stay reachable through
the lexical path only (I-20) — degradation, not disappearance.

### Stage C — Fusion (`rrf_fuse`)

Reciprocal Rank Fusion: `score(c) = sum over lists of 1/(60 + rank(c))`. Rank
fusion needs no score normalization and no per-repo tuning. A chunk hit by
both lists gets the label `both`.

### Stage D — Symbol graph expansion (`GRAPH_EXPANSION_SQL` + merge helpers)

From the top-5 fused chunks, pull in:

- chunks that *define* symbols those chunks reference (outbound edges), and
- chunks that *reference* symbols those chunks define (inbound edges),

capped at 10 additional chunks. This is what turns "how does login work" from
a similarity lookup into a trace: the handler arrives by similarity, the
service and repository layers it calls arrive via the graph.

Two properties are load-bearing:

1. **Expansions cannot outrank direct hits.** They enter at
   `floor_score x 0.7` where floor is the weakest direct score.
2. **They still get slots.** Because of property 1, plain truncation to `k`
   would always drop them; `select_final` reserves roughly one third of the
   window for expansions when any exist, deduplicates them against the
   returned set (not the whole candidate pool), and backfills with remaining
   direct hits if expansions run short.

## Chat flow (`services/chat.py`, WS route in `api/routes/chat.py`)

```
client -> WS /repositories/{id}/sessions/{sid}/stream {question}
server -> {"type":"status","stage":"retrieving"}
          rewrite? embed? hybrid_search
server -> {"type":"status","stage":"generating"}
server -> {"type":"token", ...}*            streamed answer tokens
          verify citations against line counts
          persist user+assistant messages
server -> {"type":"citation", path, start, end}*
server -> {"type":"done", confidence, message_id, commit}
```

The model context holds the system prompt plus the last 8 turns of history,
but retrieval always re-runs on the current question — previous chunks are
never reused because follow-ups routinely shift topic.

### Citation verification

Every `[[path:start-end]]` in the streamed answer is verified before the final
message commits:

- path exists in `repo_files`,
- range within real line counts,
- range overlaps at least one retrieved chunk.

Invalid citations are stripped from the stored text. What the UI renders as
clickable footnotes is therefore guaranteed to resolve at the commit named
alongside it (I-17).

### Confidence labelling (`label_confidence`)

Mechanical, never model-judged:

| Label | Condition |
|---|---|
| `grounded` | similarity/score above floors AND no invalid citations |
| `partial` | context retrieved but weak scores, or some citations failed |
| `ungrounded` | nothing exceeded the relevance floor |

An `ungrounded` answer must state it did not find the answer rather than
speculate; the prompt makes abstention acceptable.

### Freshness

Assistant messages store `answered_at_commit`. When a session is reopened
after the repository advanced, the UI marks prior answers as reflecting an
older commit; answers are never silently rewritten.

### Doc cross-linking

Retrieved chunk keys match against `section_provenance`: sections generated
from the same chunks are by construction the docs about this code. No second
retrieval pass is needed.
