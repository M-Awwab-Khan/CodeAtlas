# Indexing pipeline

Entry point: `index_repository(repo_id, trigger)` in
`backend/app/services/indexer.py`. Triggers: `initial`, `webhook`,
`manual`, `repair`, `pending-docs`.

## High-level flow

```
lock repo -> mark syncing -> fetch head sha --same-head--> pending docs only
                                   |
                                   v
                     diff base..head (unless initial/repair)
                        DiffUnavailable or truncated -> repair (full)
                                   |
                                   v
                    download tarball, extract, select files
                                   |
                 +-----------------+------------------+
                 v                                     v
          full rebuild                            incremental apply
     (_apply_full_rebuild)                   (_apply_incremental + plan_reconciliation)
                 +-----------------+------------------+
                                   v
                    embed missing (reuse-by-hash first)
                                   v
                    refresh symbols for changed scope
                                   v
                    activate snapshot (single transaction)
                                   v
                    documentation generation, then idle
```

## File selection (`services/ingestion/walker.py`)

The GitHub tarball is extracted to a temp dir under `settings.workspace_dir`
(gitignored). `FileSelector` then picks text files deterministically:

- skip binaries by null-byte sniffing and known binary extensions,
- skip lockfiles, minified bundles, vendored/hidden directories
  (node_modules, dist, target, ...) by rule,
- honour `.gitignore` patterns and an optional repo-owned `.codeatlasignore`,
- cap individual files at `max_file_bytes` (400 KB default).

Deterministic ordering matters: the same tree always produces the same chunk
sequence, which keeps keys and hashes stable.

## Chunking with stable identity (`services/chunking/`)

Tree-sitter grammars (`grammars.py`) drive region extraction
(`regions.py`): functions, classes, methods, constants — each becomes a draft
chunk carrying `(file_path, symbol_path, start_line, end_line, content)`.
Oversized regions split at AST boundaries down to a line budget; prose files
fall back to paragraph chunks.

Two derived values make sync cheap:

- **`chunk_key`** = hash of path + symbol path + type. "Function `login` in
  `src/auth.ts`" keeps its key when the body changes.
- **`content_hash`** = sha256 of whitespace-normalized content. Equal hash =
  semantically unchanged = no re-embedding.

## Full rebuild vs incremental

### Full rebuild (`_apply_full_rebuild`)

Used on `initial`, `repair`, or whenever no usable diff exists. All active
chunks retire, all selected files insert fresh. `repo_files` is replaced in
one pass (`_replace_repo_files`). Embedding cost is still mitigated by
reuse-by-hash across the whole repo.

### Incremental apply (`_apply_incremental`)

Only possible when a compare diff between `indexed_commit_sha` and head
exists and is not truncated (`sync/diff.py`, capped at
`compare_api_file_cap` = 300 files; truncation escalates to full rebuild).

Stage 3 reconciliation is a **pure function** (`sync/reconcile.plan_reconciliation`)
so the decision table is unit-tested without a database:

| Condition | Action |
|---|---|
| No prior chunk with this key | insert + embed |
| Prior exists, `content_hash` equal | touch only (update `last_seen_snapshot`) |
| Prior exists, hash differs | retire prior, insert new + embed |
| Key vanished from candidates | retire (definition removed) |
| File deleted | retire everything under that path |

Embedding (`_embed_missing`) first checks whether any chunk in the repo
already carries the same `content_hash` — moved code and duplicated helpers
copy vectors at zero API cost. Only genuinely new hashes go to the embedding
API, batched at 100 texts per request. This is invariant I-13: embedding calls
are bounded by change size, never repository size.

Note that even incremental syncs download a fresh tarball; the diff decides
what gets *parsed*, not what gets fetched. The tarball provides authoritative
content for changed files without trusting per-file raw URLs.

## Symbols (`_refresh_symbols`)

After chunks land, symbols are recomputed for exactly the changed scope:

1. Delete existing symbol/reference rows whose file is in scope.
2. Re-extract definitions via the same tree-sitter regions.
3. Naive name-match references across all file contents (capped at 500 rows).
4. Link edges to chunks: `defining_chunk_id` resolves by matching
   `symbol_path`; `referencing_chunk_id` resolves by line containment in the
   referencing file's active chunks.

These edges power retrieval stage D and inbound-reference importance.
They are hints, not call graphs (spec section 4.3).

Repos indexed before this stage existed can be backfilled by calling
`_refresh_symbols` with the full file set as scope.

## Snapshot activation (`_activate`)

One transaction:

1. previous `active` snapshot -> `superseded`,
2. building snapshot -> `active`,
3. `repositories.indexed_commit_sha = head_sha`.

`sync_state` stays `syncing` here on purpose — documentation generation runs
next and owns the transition to `idle` via `_finish_sync()`. If generation
throws, the rollback leaves the index live and sections merely stale; a later
trigger enters through `_run_pending_docs_if_any`.

## Crash recovery

A worker death mid-sync strands a `building` snapshot and a `syncing` repo.
`reap_interrupted_syncs()` runs at startup: stranded snapshots become
`failed`, repos return to `idle`, and the next trigger redoes the work.
Idempotency comes from key/hash identity — redoing a sync converges to the
same state (I-11).
