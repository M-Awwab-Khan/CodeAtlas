# Configuration and operations

## Settings (`backend/app/core/config.py`)

All values read from environment or `backend/.env` (gitignored).

### Database

| Setting | Default | Notes |
|---|---|---|
| `DATABASE_URL` | local postgres | Neon console URLs are normalized automatically: `postgresql://` -> `postgresql+asyncpg://`, `sslmode=` -> `ssl=`, `channel_binding=` stripped |
| `DB_ECHO` | false | SQL logging |

### Auth

| Setting | Default |
|---|---|
| `SECRET_KEY` | dev placeholder — set a real random value in production |
| `JWT_ALGORITHM` | HS256 |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | 10080 (7 days) |

CORS allows `http://localhost:5173` by default (`CORS_ORIGINS`).

### LLM providers

Two interchangeable providers behind one LangChain factory
(`services/llm.py:get_chat_model()`):

| Setting | Values / default |
|---|---|
| `LLM_PROVIDER` | `gemini` or `nvidia` (default `gemini`) |
| `GEMINI_API_KEY`, `GEMINI_CHAT_MODEL` | `gemini-embedding-001` for embeddings; chat default `gemini-3.6-flash` |
| `NVIDIA_API_KEY`, `NVIDIA_BASE_URL`, `NVIDIA_MODEL` | NVIDIA integrate API (OpenAI-compatible), default model `moonshotai/kimi-k3` |

Embeddings are always Gemini (`EMBEDDING_DIMENSIONS=768`). Switching chat
providers is a one-line env change; the docs pipeline labels generated content
with the provider used.

### Embedding providers

Embeddings are provider-pluggable behind `services/embeddings.py` via
`EMBEDDING_PROVIDER`:

| Setting | Values |
|---|---|
| `EMBEDDING_PROVIDER` | `gemini` (default) or `azure` |
| `GEMINI_API_KEY`, `GEMINI_EMBEDDING_MODEL` | google-genai direct; retrieval task types used |
| `AZURE_OPENAI_ENDPOINT`, `AZURE_OPENAI_API_KEY`, `AZURE_OPENAI_API_VERSION` | Azure AI Foundry / OpenAI resource |
| `AZURE_EMBEDDING_DEPLOYMENT` | the deployment **name** in AI Foundry |
| `EMBEDDING_DIMENSIONS` | vector width; default 1536 — migration 0006 widened the pgvector column destructively, so changing it requires a force rebuild per repository |

The azure backend is LangChain's `AzureOpenAIEmbeddings`; `dimensions`
truncates text-embedding-3-small (native 1536) to whatever
`EMBEDDING_DIMENSIONS` is, keeping the pgvector column width stable.
Both backends share batching, retry with backoff, and quota fast-fail.

**Switching providers invalidates existing dense vectors.** Gemini and OpenAI
embedding spaces are incompatible even at equal width — after flipping
`EMBEDDING_PROVIDER`, force a rebuild per repository so every vector comes
from one model:

```
POST /repositories/{id}/sync?force=true
```

Until then dense retrieval degrades quietly while lexical search stays exact.

Quota behaviour: when the active provider returns 429, `embeddings.py` raises
fast and the pipeline degrades (null vectors stay lexical-only; doc sections
defer as stale instead of hanging) — identical for both providers.

### Sync knobs

| Setting | Default | Effect |
|---|---|---|
| `SYNC_DEBOUNCE_SECONDS` | 90 | push-burst coalescing window |
| `SYNC_MIN_INTERVAL_SECONDS` | 0 (off) | global override; when 0, free-tier repos use the per-tier value below |
| `COMPARE_API_FILE_CAP` | 300 | beyond this, diffs escalate to full rebuild |
| `SYNC_WORKER_COUNT` | 2 | global fair-queue concurrency across repositories |

### Cost tiers (`services/usage.py`, migration 0005)

Repositories carry a `tier` (`free` default, `pro`) with monthly ceilings
over usage counted in `repo_usage`:

| Setting | Free | Pro |
|---|---|---|
| `*_MONTHLY_EMBED_BATCH_CEILING` | 400 batches (~40k texts) | 5000 |
| `*_DOC_SECTION_CEILING` | 150 regenerated sections | 3000 |
| `*_DOCS_FILE_CAP` (§8.3 file_reference budget) | 10 files | 30 |
| min interval between syncs (§7.3) | 300 s | none |

When a ceiling is breached, the repository transitions to **paused** with a
user-visible reason — never silently. The next billing period clears it
automatically; `?force=true` repair bypasses it once.

### Benchmark harness (CI gate)

```
CODEATLAS_BENCHMARK=1 uv run pytest tests/test_benchmark_recall.py -q
```

Runs the real ingestion cascade against `benchmarks/fixture/` with
deterministic hash-based fake embeddings and a local fake GitHub transport
(no network), then asserts: recall@10 >= 0.85 over the labelled question set,
recall preserved through simulated commits (edit/add/rename/add), incremental
index parity with a fresh rebuild, tier pause/unpause flow, and same-head
skip. GitHub Actions runs it on main when `BENCHMARK_DATABASE_URL` is set
(`.github/workflows/ci.yml`); without that secret the step is skipped.
Doc generation is disabled during benchmarks via the `docs_enabled` setting.

### Ingestion

| Setting | Default |
|---|---|
| `WORKSPACE_DIR` | `.codeatlas-work` (tarballs + temp extraction; gitignored) |
| `MAX_FILE_BYTES` | 409600 |
| `EMBED_BATCH_SIZE` | 100 |
| `DOCS_RETRIEVAL_LIMIT` | 12 |
| `DOCS_SECTION_WORD_LIMIT` | 900 |

`GITHUB_TOKEN` is optional but raises API rate limits if you have private
repos or heavy testing in mind.

## Migrations

```
cd backend
uv run alembic upgrade head
```

- `0001` users
- `0002` core domain schema (repositories, snapshots, repo_files, chunks,
  symbols, doc tables, chat tables)
- `0003` partial unique index replacing global chunk-key uniqueness
- `0004` `repo_files.churn_count`

## Running locally

Backend:

```
cd backend
uv sync
uv run alembic upgrade head
uv run fastapi dev          # http://localhost:8000, auto-reload
```

Frontend:

```
cd frontend
pnpm install
pnpm dev                    # http://localhost:5173
```

Quality gates:

```
cd backend && uv run ruff check app tests && uv run pytest tests -q
cd frontend && pnpm build && pnpm lint
```

## API surface

| Method + path | Purpose |
|---|---|
| `POST /auth/register`, `POST /auth/login`, `GET /auth/me` | JWT auth |
| `POST /repositories` | connect repo, start initial index (202) |
| `GET /repositories`, `GET /repositories/{id}` | list/detail incl. `webhook_secret` |
| `DELETE /repositories/{id}` | disconnect, cascades all data |
| `POST /repositories/{id}/sync?force=` | manual re-sync |
| `GET /repositories/{id}/snapshots` | sync history with stats |
| `GET /repositories/{id}/chapters` | docs tree with section statuses |
| `GET /repositories/{id}/sections/{slug}` | section markdown + verified citations |
| `GET /repositories/{id}/search?q=&limit=` | hybrid search hits with sources |
| `GET /repositories/{id}/files/{path}` | file content for citation previews |
| `WS /repositories/{id}/sessions/{sid}/stream` | streaming grounded chat |
| `POST /webhooks/github` | signed push receiver |

## Testing notes

- `tests/test_reconcile.py` — stage-3 decision table, no DB required.
- `tests/test_phase4_quality.py` — graph-expansion merging/slot selection,
  importance scoring math, confidence labelling, rewrite gating.
- Integration checks against live services (Neon, GitHub, embedding API) are
  run as scripts during development rather than committed as flaky CI tests.

## Productionizing checklist (not yet done)

- Separate worker process/queue for indexing instead of in-process tasks.
- Persistent webhook delivery dedup.
- Row-level security for cross-user isolation at the database layer (I-19).
- Real secret management for `SECRET_KEY` and provider keys.
