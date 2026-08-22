from app.services.sync.diff import ChangeSet
from app.services.sync.reconcile import (
    ActiveChunkInfo,
    DraftInfo,
    plan_reconciliation,
)


def active(path: str, key: str, h: str) -> ActiveChunkInfo:
    return ActiveChunkInfo(chunk_key=key, file_path=path, content_hash=h)


def draft(path: str, key: str, h: str) -> DraftInfo:
    return DraftInfo(chunk_key=key, file_path=path, content_hash=h)


def test_added_file_inserts_all_drafts():
    changes = ChangeSet(added={"src/new.py"})
    plan = plan_reconciliation(
        changes,
        active_chunks=[],
        drafts=[draft("src/new.py", "k-new", "h1")],
    )
    assert [d.chunk_key for d in plan.insert_drafts] == ["k-new"]
    assert not plan.retire_keys and not plan.touch_keys


def test_unchanged_content_touches_without_insert_or_retire():
    changes = ChangeSet(modified={"src/a.py"})
    plan = plan_reconciliation(
        changes,
        active_chunks=[active("src/a.py", "k-a", "h-a")],
        drafts=[draft("src/a.py", "k-a", "h-a")],
    )
    assert plan.touch_keys == {"k-a"}
    assert not plan.insert_drafts
    assert not plan.retire_keys


def test_changed_content_retires_prior_and_inserts_new():
    changes = ChangeSet(modified={"src/a.py"})
    plan = plan_reconciliation(
        changes,
        active_chunks=[active("src/a.py", "k-a-old", "old-hash")],
        drafts=[draft("src/a.py", "k-a-new", "new-hash")],
    )
    assert plan.retire_keys == {"k-a-old"}
    assert [d.chunk_key for d in plan.insert_drafts] == ["k-a-new"]


def test_removed_definition_retires_key_absent_from_candidates():
    changes = ChangeSet(modified={"src/a.py"})
    plan = plan_reconciliation(
        changes,
        active_chunks=[
            active("src/a.py", "k-kept", "same"),
            active("src/a.py", "k-removed-fn", "gone"),
        ],
        drafts=[draft("src/a.py", "k-kept", "same")],
    )
    assert plan.retire_keys == {"k-removed-fn"}
    assert plan.touch_keys == {"k-kept"}


def test_deleted_file_retires_every_active_chunk_of_path():
    changes = ChangeSet(deleted={"src/old.py"})
    plan = plan_reconciliation(
        changes,
        active_chunks=[active("src/old.py", "k1", "h"), active("src/old.py", "k2", "h2")],
        drafts=[],
    )
    assert plan.retire_keys == {"k1", "k2"}


def test_rename_treated_as_delete_old_plus_add_new():
    changes = ChangeSet(renamed={"src/old.py": "src/new.py"})
    plan = plan_reconciliation(
        changes,
        active_chunks=[active("src/old.py", "k-old", "h")],
        drafts=[draft("src/new.py", "k-new", "h")],
    )
    assert plan.retire_keys == {"k-old"}
    assert [d.chunk_key for d in plan.insert_drafts] == ["k-new"]


def test_untouched_files_are_never_counted_as_work():
    changes = ChangeSet(modified={"src/touched.py"})
    plan = plan_reconciliation(
        changes,
        active_chunks=[
            active("src/touched.py", "kt", "h1"),
            active("src/calm.py", "kc", "h2"),
        ],
        drafts=[draft("src/touched.py", "kt", "h1")],
    )
    assert plan.untouched_active_count == 1
    assert "kc" not in plan.retire_keys | plan.touch_keys


def test_pending_embed_hashes_cover_only_inserts():
    changes = ChangeSet(added={"n.py"}, modified={"m.py"})
    plan = plan_reconciliation(
        changes,
        active_chunks=[active("m.py", "km", "hm")],
        drafts=[draft("n.py", "kn", "hn"), draft("m.py", "km", "hm")],
    )
    assert plan.pending_embed_hashes == {"hn"}


def test_empty_diff_yields_noop():
    plan = plan_reconciliation(ChangeSet(), active_chunks=[active("a", "k", "h")], drafts=[])
    assert not (plan.retire_keys or plan.touch_keys or plan.insert_drafts)
