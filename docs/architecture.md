# Architecture

## Components

```
+---------------------+         +------------------------------------+
| Frontend (Vite/React)|  HTTP   | Backend (FastAPI, single process)  |
| TanStack Router      +-------->+  app/api/routes/*                  |
| TanStack Query       |   WS    |    |                               |
+---------------------+         |    v                               |
                                 |  Services                          |
        GitHub REST API <--------+   retrieval.py    chat.py          |
        (tarball, compare,        |  embeddings.py    llm.py           |
         commits, diff)           |  indexer.py       docs/graph.py    |
                                 |  sync/{diff,reconcile,scheduler}   |
                                 |    |                               |
                                 |    v                               |
                                 |  Postgres (Neon) + pgvector        |
                                 +------------------------------------+
```

One FastAPI process handles everything: REST routes, the chat WebSocket,
webhook intake, and background indexing/generation tasks. Background work is
`asyncio.create_task` with a per-repository `asyncio.Lock`
(`indexer._lock_for`) so two syncs of the same repo can never interleave.
There is no separate worker deployment yet; the startup reaper
(`indexer.reap_interrupted_syncs`) cleans up snapshots stranded by a restart.

## Process model

| Work | Where it runs |
|---|---|
| Auth, repo CRUD, search, docs reads | Request handlers |
| Chat streaming | WebSocket handler (`app/api/routes/chat.py`) |
| Initial index / re-sync / webhook-triggered sync | Fire-and-forget task via `index_repository()` |
| Documentation generation | Same task, after `_activate()`, via `run_docs_generation()` |
| Push bursts | Debounced by `sync/scheduler.py` (one timer per repo) |

## Data flows

### First connect

1. `POST /repositories` validates the repo exists on GitHub, creates the row
   (`sync_state=queued`) plus a per-repo webhook secret, and starts indexing.
2. Indexing downloads a tarball, chunks and embeds it, writes a snapshot, and
   activates it atomically (see [Indexing pipeline](./indexing-pipeline.md)).
3. Documentation generation runs next: plan -> generate -> commit
   (see [Documentation generation](./docs-generation.md)).
4. When generation finishes, `sync_state` returns to `idle`.

### Follow-up question (chat)

1. Browser opens `WS /repositories/{id}/sessions/{sid}/stream`.
2. If prior turns exist, an LLM rewrites the question into a standalone query.
3. Hybrid retrieval runs (dense + lexical in one SQL round trip, RRF fusion,
   then symbol-graph expansion).
4. The answer streams token by token; citations are verified against real file
   line counts before the final message is persisted; a mechanical confidence
   label is attached (see [Retrieval and chat](./retrieval-and-chat.md)).

### A push arrives

1. GitHub POSTs to `/webhooks/github`.
2. The receiver verifies the HMAC signature against every connection holding
   that repo's secret, skips same-head pushes, coalesces rapid bursts, and
   schedules a debounced sync (see [Sync and webhooks](./sync-webhooks.md)).
3. The sync cascade diffs base..head, re-parses only changed files, reuses
   vectors for unchanged content hashes, refreshes symbols for changed scope,
   marks stale doc sections, regenerates them, and activates the new snapshot.

## Backend layout

```
backend/app/
  api/routes/     auth, repositories, docs, search, chat (WS), webhooks, health
  core/           config.py (pydantic settings), db.py (engine/session), security.py (JWT)
  models/         SQLAlchemy models, one file per aggregate
  schemas/        pydantic request/response models
  services/
    ingestion/walker.py    tarball extraction + deterministic file selection
    chunking/              tree-sitter grammars, region extraction, chunk engine
    embeddings.py          Gemini embedding client, batching, quota fast-fail
    retrieval.py           hybrid SQL, RRF fusion, graph expansion, slot selection
    chat.py                rewriting, streaming, citation verification, confidence
    indexer.py             full/incremental cascade, symbols, snapshot lifecycle
    sync/
      diff.py              GitHub compare API -> ChangeSet
      reconcile.py         pure hash-reconciliation planner (unit-tested)
      scheduler.py         debounce/coalesce timers
    docs/
      graph.py             LangGraph plan->generate->commit pipeline
      planner.py           chapter planning from repository shape
      generator.py         section generation through shared retrieval
      importance.py        section 8.3 file ranking
      churn.py             GitHub commit-count fetcher
    llm.py                 LangChain model factory (gemini | nvidia)
```

## Frontend layout

```
frontend/src/
  routes/            file-based routes: landing, /login, guarded /app/*
  features/
    auth/            session context, login page
    repositories/    dashboard, repo detail shell, history tab
    docs/            docs reader, footnote-style citation renderer
    chat/            streaming chat UI over WebSocket frames
    search/          hybrid search results with source badges
  lib/api-client.ts  typed fetch wrapper (auth header, error envelope)
  types/api.ts       mirror of backend pydantic schemas
```

The frontend is a pure client-side SPA. It holds a JWT in memory, talks to the
backend at `VITE_API_URL`, and renders streamed WS frames as they arrive.
Citations inside markdown render as clickable footnotes backed by a references
panel; every rendered citation was server-verified before persistence.

## Cross-cutting rules

- **Readers never see partial state.** Snapshot activation swaps `active` ->
  `superseded` in one transaction; retrieval filters on active rows only.
- **Retirement is logical.** Chunks get `retired_at_snapshot`; historical
  citations stay resolvable.
- **Degradation is stale-but-correct**, never fresh-but-wrong. Embedding or
  model failures leave lexical-only chunks and stale-but-served sections.
