"""Stage 3 — hash reconciliation planner (spec section 7.4).

Pure decision logic: given the diff and the currently-active chunk rows,
produce the exact retirement/touch/insert operations. No database access,
so the table in section 7.4 stage 3 is unit-testable directly.
"""

from dataclasses import dataclass, field

from app.services.sync.diff import ChangeSet


@dataclass(slots=True)
class ActiveChunkInfo:
    chunk_key: str
    file_path: str
    content_hash: str


@dataclass(slots=True)
class DraftInfo:
    chunk_key: str
    file_path: str
    content_hash: str


@dataclass(slots=True)
class ReconcilePlan:
    retire_keys: set[str] = field(default_factory=set)
    touch_keys: set[str] = field(default_factory=set)
    insert_drafts: list[DraftInfo] = field(default_factory=list)
    untouched_active_count: int = 0

    @property
    def pending_embed_hashes(self) -> set[str]:
        return {d.content_hash for d in self.insert_drafts}


def plan_reconciliation(
    changes: ChangeSet,
    active_chunks: list[ActiveChunkInfo],
    drafts: list[DraftInfo],
) -> ReconcilePlan:
    plan = ReconcilePlan()
    changed_paths = changes.changed_paths
    retired_paths = changes.retired_paths

    active_by_path: dict[str, list[ActiveChunkInfo]] = {}
    for chunk in active_chunks:
        active_by_path.setdefault(chunk.file_path, []).append(chunk)

    for path in retired_paths:
        for chunk in active_by_path.get(path, []):
            plan.retire_keys.add(chunk.chunk_key)

    drafts_by_path: dict[str, list[DraftInfo]] = {}
    for draft in drafts:
        drafts_by_path.setdefault(draft.file_path, []).append(draft)

    for path in sorted(changed_paths):
        existing = active_by_path.get(path, [])
        candidates = drafts_by_path.get(path, [])
        candidate_by_key = {d.chunk_key: d for d in candidates}

        matched_keys: set[str] = set()
        for chunk in existing:
            candidate = candidate_by_key.get(chunk.chunk_key)
            if candidate is None or candidate.content_hash != chunk.content_hash:
                plan.retire_keys.add(chunk.chunk_key)
            else:
                matched_keys.add(chunk.chunk_key)
                plan.touch_keys.add(chunk.chunk_key)

        for candidate in candidates:
            if candidate.chunk_key not in matched_keys:
                plan.insert_drafts.append(candidate)

    untouched = 0
    seen_retired_or_changed = retired_paths | changed_paths
    for chunk in active_chunks:
        if chunk.file_path not in seen_retired_or_changed:
            untouched += 1
    plan.untouched_active_count = untouched
    return plan
