# Data model

Thirteen tables, defined in `backend/app/models/`, migrated by
`backend/alembic/versions/` (0001 users, 0002 core domain, 0003 partial unique
chunk index, 0004 churn column).

## Identity and tenancy

- `users` — email + bcrypt password hash. Everything else hangs off a user.
- `repositories` — one row per (user, GitHub repo). Holds `full_name`,
  `default_branch`, `indexed_commit_sha` (the commit readers are currently
  seeing), `sync_state`, and `webhook_secret` (random 32-byte hex, generated
  at connect time, used to verify webhook signatures).
- The same public repo can be connected by multiple users; the webhook
  receiver fans out to every connection holding a valid secret.

## The indexing core

### `snapshots`

One row per completed-or-in-progress index of the repo.

```
status: building -> active | failed
                 active -> superseded (when a newer snapshot activates)
```

Exactly one `active` snapshot per repository. Activation (`indexer._activate`)
marks the old snapshot superseded and sets `repositories.indexed_commit_sha`
in a single transaction, so readers never observe a mix. Snapshot rows also
carry sync statistics (files added/modified/deleted, chunks reused/embedded).

### `repo_files`

One row per selected file at the current head: content, byte size, line count,
and `churn_count` (commits touching the file, used by importance ranking).
Refreshed wholesale on rebuilds; diffed incrementally during syncs.

### `chunks`

The unit of retrieval. Identity is stable across commits:

- **`chunk_key`** = hash of `(repo, file_path, symbol_path, chunk_type)` —
  "the function `login` in `src/auth.ts`" keeps its key across edits.
- **`content_hash`** = sha256 of normalized content — equal hashes mean the
  code did not change semantically, so embeddings can be copied instead of
  re-computed.

Other columns: `file_path`, `symbol_path`, `start_line`/`end_line`,
`language`, `chunk_type` (function/class/method/module/text), `embedding`
(vector(768), nullable), `fts` (generated tsvector),
`first_seen_snapshot`, `last_seen_snapshot`, `retired_at_snapshot`.

Retirement is logical: retired rows persist so historical citations resolve.
Two partial rules matter:

- `uq_chunks_active_key (repo_id, chunk_key) where retired_at_snapshot is null`
  — one live row per key.
- Retrieval filters on `retired_at_snapshot is null`; I-18 forbids serving
  retired code as current.

### `symbols` / `symbol_references`

Best-effort symbol graph (spec section 4.3 calls it explicitly approximate).

- `symbols`: one row per definition found by tree-sitter in changed files,
  with `defining_chunk_id` linking to the chunk that contains it.
- `symbol_references`: naive name-match references, each carrying
  `referencing_file`, `referencing_chunk_id` (the chunk containing the line),
  and `line`.

Both tables hold the *current* view only — changed files have their rows
deleted and re-inserted each sync. Edges feed retrieval stage D and file
importance ranking; they are never presented as an authoritative call graph.

## Documentation

### `doc_chapters` / `doc_sections` / `section_provenance` / `citations`

- `doc_chapters`: planned chapters (overview, structure, feature,
  file_reference, onboarding) with ordering.
- `doc_sections`: the readable units. Status machine:

```
pending -> generating -> fresh | stale | failed
```

  Sections carry `input_digest` — a sha256 over their sorted provenance pairs
  `(path, content_hash)`. If the digest recomputed after a sync is unchanged,
  the section stays `fresh` and is *not* regenerated (invariant I-14). Failed
  sections keep serving previous content, flagged stale.

- `section_provenance`: which chunk keys produced a section. This is both the
  staleness input and how chat cross-links answers to doc sections.
- `citations`: verified locations `[[path:start-end]]` extracted from section
  markdown. A citation is persisted only if the path exists in `repo_files`
  and the range is within real line counts (I-16: no unverified citation).

## Chat

- `chat_sessions` — per user + repo conversation container.
- `chat_messages` — user/assistant turns; assistant rows carry
  `answered_at_commit`, mechanical `confidence` (grounded|partial|ungrounded),
  `retrieved_chunks`, and `latency_ms`. Old answers are marked by commit, never
  rewritten (spec section 11.4).

## State machines summary

| Field | Values | Owner of transitions |
|---|---|---|
| `repositories.sync_state` | queued -> syncing -> idle \| failed | indexer + docs graph |
| `snapshots.status` | building -> active \| failed -> superseded | `_activate()` |
| `doc_sections.status` | pending -> generating -> fresh/stale/failed | docs graph nodes |

Note the deliberate split: `_activate()` leaves `sync_state='syncing'`;
documentation generation owns the final transition to `idle` because a
repository is not "done" until its docs caught up (spec section 12.2).

## Indexes that carry weight

- `chunks_hnsw` — HNSW cosine index for dense retrieval.
- `chunks_fts` — GIN index for lexical retrieval.
- `chunks_content_hash (repo_id, content_hash)` — the reuse-by-hash lookup
  that bounds embedding cost per sync to actual changes (I-13).
- `chunks_file ... where retired_at_snapshot is null` — scoped reads.
