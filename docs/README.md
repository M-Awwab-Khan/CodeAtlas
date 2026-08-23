# CodeAtlas Documentation

CodeAtlas ingests a GitHub repository and maintains two things that stay
attached to its default branch:

1. **A citation-verified documentation corpus** — chapters and sections whose
   every factual claim must cite a real file location that exists at a named
   commit.
2. **A hybrid retrieval index** — code chunks with embeddings, full-text
   search, and a symbol graph, used by both chat and doc generation so the two
   can never disagree about what the codebase contains.

When the repository moves (a push, or a manual re-sync), an incremental sync
cascade updates only what changed: chunks are reused by content hash,
sections are marked stale only when their inputs actually changed, and only
stale sections regenerate.

The normative specification is [`CodeAtlas_Spec_v2.md`](./CodeAtlas_Spec_v2.md).
These pages describe how the implemented system actually works.

## Reading order

| Document | What it covers |
|---|---|
| [Architecture](./architecture.md) | Components, process model, request flows, repository layout |
| [Data model](./data-model.md) | Tables, identity scheme, state machines, snapshot transactions |
| [Indexing pipeline](./indexing-pipeline.md) | File selection, chunking with stable identity, embeddings, full vs incremental sync stages |
| [Documentation generation](./docs-generation.md) | Chapter planner, generation agent, staleness resolution, citation verification |
| [Retrieval and chat](./retrieval-and-chat.md) | Query rewriting, hybrid search, RRF fusion, graph expansion, confidence labelling |
| [Sync and webhooks](./sync-webhooks.md) | Webhook receiver rules, debounce scheduler, failure modes and degradation |
| [Configuration and operations](./configuration.md) | Environment settings, LLM providers, migrations, running locally |

## The system in one paragraph

A user connects a GitHub repo. The backend downloads a tarball of the default
branch, selects text files, splits them into chunks keyed by
`(file path, symbol path)` and hashed by normalized content, embeds the chunks
into Postgres (`pgvector`), and builds a best-effort symbol/reference graph.
A LangGraph pipeline then plans documentation chapters from the repository's
shape, generates each section through the same retrieval path chat uses, and
persists sections together with provenance (which chunk inputs produced them)
and verified citations. On every subsequent push, a webhook triggers a diff
against the indexed commit; unchanged chunk content is never re-embedded,
sections whose provenance digests are unchanged are never regenerated, and a
new snapshot becomes visible to readers only after every stage succeeds.

## Where to look in the code

- Backend FastAPI app: `backend/app/`
  - HTTP + WebSocket routes: `app/api/routes/`
  - SQLAlchemy models: `app/models/`
  - Domain services: `app/services/` (chunking, retrieval, chat, docs, sync)
- Frontend Vite + React app: `frontend/src/`
  - Routes under `src/routes/`, feature modules under `src/features/`
- Database migrations: `backend/alembic/versions/`

## Known limitations

Honest deviations from the spec, all deliberate:

- Truncated GitHub compare results escalate to a full repair rebuild instead of
  falling back to a local shallow clone (no git binary dependency yet).
- Renames are treated as delete-plus-add; vector reuse by content hash makes
  this cheap for moved code (the benchmark's parity gate accounts for the
  resulting path-header difference in embeddings).
- Symbol reference resolution is naive name matching (spec section 4.3 calls
  it explicitly approximate); edges are retrieval hints, not call graphs.
- Webhook delivery idempotency is an in-memory set; it does not survive
  process restarts.
- Churn counts come from the per-file commits endpoint capped at 100, not a
  repo-wide commit window.
- The CI retrieval benchmark runs on deterministic hash-based embeddings so it
  is free and reproducible; it gates pipeline regressions, not absolute dense
  retrieval quality of a real embedding model.
