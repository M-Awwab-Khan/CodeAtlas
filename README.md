# CodeAtlas

CodeAtlas ingests a source repository and maintains two derived artifacts that stay continuously consistent with the repository's default branch:

1. **A documentation corpus** — human-readable, chapter-organised markdown with verified citations into real source locations.
2. **A retrieval index** — semantically and lexically searchable chunks of source code, addressable by symbol and file.

Both artifacts are **derived state**: the repository is the single source of truth, and updates are diff-driven rather than full re-analyses. Embedding cost is a function of changed content hashes, not commit frequency — a whitespace-only reformat across 400 files triggers zero embedding calls.

The full product contract lives in [`docs/CodeAtlas_Spec_v2.md`](docs/CodeAtlas_Spec_v2.md).

## Architecture

```
┌──────────────┐        ┌───────────────────┐       ┌─────────────────┐
│   Frontend   │  HTTP  │      Backend      │       │    Neon DB      │
│ Vite + React │ ─────► │  FastAPI (async)  │ ────► │ Postgres +      │
│ TanStack     │   WS   │  uv-managed       │       │ pgvector        │
│ Router/Query │ ◄───── │                   │       └─────────────────┘
└──────────────┘        │  ┌─────────────┐  │       ┌─────────────────┐
                        │  │ sync worker │  │ ────► │ GitHub API      │
┌──────────────┐        │  └─────────────┘  │       └─────────────────┘
│ GH webhooks  │ ─────► │                   │       ┌─────────────────┐
└──────────────┘        └───────────────────┘ ────► │ Gemini (embed + │
                                                     │ chat)           │
                                                     └─────────────────┘
```

| Layer | Stack |
|---|---|
| Frontend | Vite, React 19, TypeScript, TanStack Router (file-based), TanStack Query, Tailwind CSS v4 |
| Backend | FastAPI, SQLAlchemy 2 (async), Alembic, Pydantic v2 |
| Database | Neon Postgres with `pgvector` (HNSW) and `tsvector` FTS |
| Auth | Custom JWT auth (PyJWT + argon2 via pwdlib) |
| Tooling | uv (Python), pnpm (Node), ruff, oxlint, pytest |

## Repository layout

```
CodeAtlas/
├── docs/
│   └── CodeAtlas_Spec_v2.md     # Normative specification
├── frontend/
│   ├── src/
│   │   ├── routes/              # File-based routes (__root.tsx, index.tsx, ...)
│   │   ├── features/            # Feature modules: repositories, docs, chat, search
│   │   ├── components/          # Shared UI components
│   │   ├── hooks/               # Shared React hooks
│   │   ├── lib/                 # api-client.ts, query-client.ts, ws helpers
│   │   ├── types/               # Shared TypeScript types
│   │   ├── router.tsx           # Router instance + context typing
│   │   └── main.tsx             # Entry: QueryClientProvider + RouterProvider
│   └── vite.config.ts           # tanstackRouter + react + tailwindcss plugins
└── backend/
    ├── app/
    │   ├── core/                # config.py, db.py, security.py
    │   ├── models/              # SQLAlchemy models (Base, User; spec §4 tables next)
    │   ├── schemas/             # Pydantic request/response models
    │   ├── api/
    │   │   ├── deps.py          # DB session + current-user dependencies
    │   │   └── routes/          # health.py, auth.py (+ repositories, sections,
    │   │                        #   search, sessions, webhooks per spec §12)
    │   ├── services/            # Domain logic: ingestion, chunking, sync cascade,
    │   │                        #   generation, retrieval, chat (spec §5–§11)
    │   ├── workers/             # Sync scheduler + sync worker (spec §7.3–§7.4)
    │   └── main.py              # App factory, CORS, lifespan
    ├── alembic/                 # Async migrations (0001: users)
    ├── tests/
    └── pyproject.toml
```

## Prerequisites

- [Node.js](https://nodejs.org) ≥ 20.19 (22 recommended) and [pnpm](https://pnpm.io) ≥ 10
- [uv](https://docs.astral.sh/uv/) — Python package/project manager
- A [Neon](https://neon.tech) project (Postgres with the `pgvector` extension enabled)

## Getting started

### 1. Backend

```bash
cd backend

# Configure environment
cp .env.example .env
# Edit .env: set DATABASE_URL to your Neon connection string and SECRET_KEY

uv sync                          # create venv + install locked deps
uv run alembic upgrade head      # apply migrations to Neon
uv run fastapi dev               # http://localhost:8000 (docs at /docs)
```

> **Neon tip:** use the `-pooler` endpoint in `DATABASE_URL` for serverless-friendly pooling, and keep `?ssl=require`.

### 2. Frontend

```bash
cd frontend

pnpm install
cp .env.example .env.local       # point VITE_API_BASE_URL at the backend if needed
pnpm dev                         # http://localhost:5173
```

## Scripts

| Where | Command | Purpose |
|---|---|---|
| backend | `uv run fastapi dev` | Dev server with auto-reload |
| backend | `uv run alembic upgrade head` | Apply migrations |
| backend | `uv run alembic revision --autogenerate -m "..."` | Generate a migration from models |
| backend | `uv run pytest` | Run tests |
| backend | `uv run ruff check --fix . && uv run ruff format .` | Lint + format |
| frontend | `pnpm dev` | Vite dev server |
| frontend | `pnpm build` | Generate route tree, typecheck, production build |
| frontend | `pnpm lint` | oxlint |

## Environment variables

Backend (`backend/.env`, see `.env.example`):

| Variable | Description |
|---|---|
| `DATABASE_URL` | Neon Postgres URL (`postgresql+asyncpg://...?ssl=require`) |
| `DB_ECHO` | Log SQL statements (dev only) |
| `SECRET_KEY` | JWT signing secret — `openssl rand -hex 32` |
| `JWT_ALGORITHM` | Default `HS256` |
| `ACCESS_TOKEN_EXPIRE_MINUTES` | Access token lifetime (default 7 days) |
| `CORS_ORIGINS` | JSON list of allowed origins |

Frontend (`frontend/.env.local`, see `.env.example`):

| Variable | Description |
|---|---|
| `VITE_API_BASE_URL` | Backend base URL (default `http://localhost:8000`) |

## Implementation roadmap

Phases follow the spec ([§15](docs/CodeAtlas_Spec_v2.md)):

1. **Static core** — ingestion, tree-sitter chunking with stable chunk identity (§3.2), embeddings, hybrid retrieval (pgvector HNSW + tsvector RRF), grounded chat.
2. **Documentation** — LangGraph generation, chapter planning, provenance, citation verification gate.
3. **Incremental sync** — webhook receiver, diff resolution, hash reconciliation, staleness resolution, selective regeneration, snapshot transactions.
4. **Quality** — symbol graph expansion, query rewriting, importance ranking, confidence labelling.
5. **Scale** — cost tiering, queue fairness, retrieval benchmarks as CI gates.

Guiding principle throughout: *degrade to stale-but-correct, never to fresh-but-wrong.*
