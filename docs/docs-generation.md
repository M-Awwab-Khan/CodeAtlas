# Documentation generation

Implemented as a LangGraph state machine in
`backend/app/services/docs/graph.py` with three nodes:

```
START -> plan -> generate -> commit -> END
```

Entry: `run_docs_generation(repo_id, snapshot_id, trigger)`, called by the
indexer right after snapshot activation.

## Plan node (`docs/planner.py`)

The planner receives the **repository shape**, not raw code:

- top-level directory histogram, file count, languages by chunk volume,
- frameworks detected from manifests (package.json, pyproject.toml, ...),
- entry-point candidates,
- **important files** ranked by the section 8.3 score,
- **top symbols by reference count** from the symbol graph.

An LLM proposes chapters from that shape under hard constraints enforced by
`_validate_plan`: overview and structure chapters are mandatory, feature
chapters are capped at 10 and require concrete evidence in the shape, every
section carries a retrieval query plus anchor file paths. If the LLM output is
unusable, a deterministic default plan takes over — planning never blocks
documentation entirely.

Chapters persist once; subsequent syncs reuse the plan and only recompute
section staleness. A `repair` rebuild is what triggers replanning.

### File importance (section 8.3)

```
importance = 0.45 * normalized_inbound_reference_count   # symbol graph edges
           + 0.25 * normalized_exported_symbol_count     # tree-sitter exports
           + 0.20 * entry_point_bonus                    # main/app/index/...
           + 0.10 * churn / 100                          # GitHub commits API
```

Churn comes from `docs/churn.py`, which asks the GitHub commits endpoint per
candidate file (capped at 40 files, run concurrently) and caches results in
`repo_files.churn_count`. Any failure just drops the churn term. The scoring
math itself is pure (`importance.compute_scores`) and unit-tested.

## Staleness resolution (`mark_stale_sections`)

This is where incremental sync pays off. Each section stores
`input_digest = sha256(sorted provenance pairs)` where a pair is
`(chunk file_path, chunk content_hash)`. After every sync the digest is
recomputed against the new snapshot:

- digest unchanged -> section stays `fresh`, **not regenerated** (I-14). This
  is the cost saving: a typical single-feature commit marks two to five of
  ~eighty sections stale.
- digest changed -> section becomes `stale` and enters regeneration.
- provenance lost >40% of its chunks -> stale regardless.
- embedding quota exhaustion -> remaining sections are deferred as stale
  (`_defer_remaining`) for a later trigger to recover.

## Generate node

Stale sections regenerate in dependency order — **overview last**, since it
summarizes other sections. Each section generation:

1. retrieves context through the same hybrid retrieval chat uses
   (`generator.py` calls `hybrid_search`) — docs and chat cannot disagree,
2. prompts the model with chunks carrying explicit path + line ranges,
3. requires citations in `[[path:start-end]]` form and permits explicit
   abstention when context is insufficient,
4. enforces readability: 1-2 sentence summary first, paragraphs <= 5 sentences,
   sections <= `docs_section_word_limit` (900).

## Citation verification gate

Before anything persists, every citation is checked against reality:

- the path must exist in `repo_files` at the active snapshot,
- `start <= end` within real line counts,
- the range must overlap a retrieved chunk.

Invalid citations are stripped; the section retries once with the invalid
references named as errors. If verification still fails, the section stores
with citations stripped and is flagged low-confidence. Invariant I-16: no
citation with `verified=false` is ever persisted.

## Commit node

Sections and their provenance rows persist inside the graph's final node.
Failures leave the previous content serving, marked stale — degradation is to
*stale-but-correct*, never fresh-but-wrong.

When the last target commits, `_finish_sync()` flips
`repositories.sync_state` back to `idle`. The repository is now consistent:
index, symbols, and documentation all describe the same commit.
