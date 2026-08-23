"""Unit tests for Phase 4 quality features (spec sections 8.3, 10.1)."""

from app.services.docs.importance import (
    CHURN_WINDOW,
    WEIGHT_CHURN,
    WEIGHT_ENTRY,
    WEIGHT_EXPORTED,
    WEIGHT_INBOUND,
    FileScore,
    compute_scores,
)
from app.services.retrieval import (
    GRAPH_CAP,
    GRAPH_MULTIPLIER,
    RetrievalHit,
    merge_graph_hits,
    select_final,
)


def _hit(key: str, score: float, source: str = "dense") -> RetrievalHit:
    return RetrievalHit(
        chunk_key=key,
        file_path=f"{key}.py",
        symbol_path=None,
        start_line=1,
        end_line=10,
        content=f"content {key}",
        score=score,
        retrieval_source=source,
    )


def _graph_row(key: str) -> dict:
    return {
        "chunk_key": key,
        "file_path": f"{key}.py",
        "symbol_path": None,
        "start_line": 1,
        "end_line": 10,
        "content": f"content {key}",
    }


class TestMergeGraphHits:
    def test_expansion_appended_with_multiplier(self):
        fused = [_hit("a", 0.05), _hit("b", 0.03)]
        merged = merge_graph_hits(fused, [_graph_row("g1"), _graph_row("g2")])

        assert len(merged) == 4
        assert all(h.retrieval_source == "graph" for h in merged[2:])
        direct = [h.score for h in merged[:2]]
        expanded = [h.score for h in merged[2:]]
        assert max(expanded) < min(direct)

    def test_multiplier_is_point_seven_of_floor(self):
        fused = [_hit("a", 0.04), _hit("b", 0.02)]
        merged = merge_graph_hits(fused, [_graph_row("g1")])
        assert merged[2].score == abs(0.02 * GRAPH_MULTIPLIER * (1.0 - 0.01 * 0))

    def test_deduplicates_within_expansions(self):
        fused = [_hit("a", 0.05)]
        rows = [_graph_row("g1"), _graph_row("g1")]
        merged = merge_graph_hits(fused, rows)
        assert [h.chunk_key for h in merged] == ["a", "g1"]

    def test_cap_ten(self):
        fused = [_hit("a", 0.05)]
        rows = [_graph_row(f"g{i}") for i in range(15)]
        merged = merge_graph_hits(fused, rows)
        assert len(merged) == 1 + GRAPH_CAP

    def test_no_graph_rows_returns_fused_unchanged(self):
        fused = [_hit("a", 0.05)]
        assert merge_graph_hits(fused, []) == fused

    def test_empty_fused_returns_additions_only(self):
        merged = merge_graph_hits([], [_graph_row("g1")])
        assert len(merged) == 1
        assert merged[0].retrieval_source == "graph"


class TestSelectFinal:
    def test_expansions_surfaced_when_directs_fill_limit(self):
        directs = [_hit(f"d{i}", 0.02 - i * 0.001) for i in range(10)]
        expansions = [_hit("g1", 0.0, source="graph"), _hit("g2", 0.0, source="graph")]
        final = select_final(directs + expansions, limit=12)
        assert any(h.retrieval_source == "graph" for h in final), (
            "plain truncation would drop every expansion"
        )

    def test_no_expansions_behaves_like_plain_slice(self):
        directs = [_hit(f"d{i}", 0.02 - i * 0.001) for i in range(10)]
        assert select_final(list(directs), limit=5) == directs[:5]

    def test_expansion_share_is_one_third(self):
        directs = [_hit(f"d{i}", 0.05 - i * 0.001) for i in range(10)]
        expansions = [_hit(f"g{i}", 0.0, source="graph") for i in range(GRAPH_CAP)]
        final = select_final(directs + expansions, limit=12)
        graph = [h for h in final if h.retrieval_source == "graph"]
        direct = [h for h in final if h.retrieval_source != "graph"]
        assert len(graph) == 4
        assert len(direct) == 8

    def test_directs_always_retained(self):
        directs = [_hit("d0", 0.05), _hit("d1", 0.04)]
        expansions = [_hit(f"g{i}", 0.0, source="graph") for i in range(3)]
        final = select_final(directs + expansions, limit=4)
        keys = [h.chunk_key for h in final]
        assert "d0" in keys and "d1" in keys
        assert len(final) == 4

    def test_expansion_duplicating_direct_is_skipped(self):
        directs = [_hit("d0", 0.05), _hit("d1", 0.04), _hit("d2", 0.03)]
        dup = _hit("d1", 0.0, source="graph")
        fresh = _hit("g0", 0.0, source="graph")
        final = select_final(directs + [dup, fresh], limit=3)
        sources = [h.retrieval_source for h in final]
        assert "graph" in sources
        assert [h.chunk_key for h in final if h.retrieval_source == "graph"] == ["g0"]


class TestImportanceScores:
    def test_full_formula_weights_sum_to_one(self):
        entries = [
            FileScore(
                path="src/main.py",
                score=0.0,
                exported_symbols=10,
                is_entry_point=True,
                inbound_references=20,
            )
        ]
        compute_scores(entries, {"src/main.py": CHURN_WINDOW})
        e = entries[0]
        expected = WEIGHT_INBOUND + WEIGHT_EXPORTED + WEIGHT_ENTRY + WEIGHT_CHURN
        assert abs(e.score - expected) < 1e-9

    def test_normalisation_by_max(self):
        entries = [
            FileScore(path="a.py", score=0.0, exported_symbols=10, is_entry_point=False,
                      inbound_references=10),
            FileScore(path="b.py", score=0.0, exported_symbols=5, is_entry_point=False,
                      inbound_references=5),
        ]
        compute_scores(entries)
        a, b = entries
        ratio = b.score / a.score
        assert abs(ratio - 0.5) < 1e-9

    def test_missing_churn_drops_term_not_crashes(self):
        entries = [
            FileScore(path="a.py", score=0.0, exported_symbols=4, is_entry_point=False,
                      inbound_references=4)
        ]
        compute_scores(entries, {})
        expected = WEIGHT_INBOUND + WEIGHT_EXPORTED
        assert abs(entries[0].score - expected) < 1e-9

    def test_churn_capped_at_window(self):
        entries = [
            FileScore(path="a.py", score=0.0, exported_symbols=0, is_entry_point=False,
                      inbound_references=0)
        ]
        compute_scores(entries, {"a.py": 500})
        assert abs(entries[0].score - WEIGHT_CHURN) < 1e-9

    def test_entry_point_bonus_applied(self):
        plain = FileScore(path="lib.py", score=0.0, exported_symbols=3, is_entry_point=False,
                          inbound_references=3)
        entry = FileScore(path="main.py", score=0.0, exported_symbols=3, is_entry_point=True,
                          inbound_references=3)
        compute_scores([plain, entry])
        assert entry.score > plain.score

    def test_ties_sort_stable_by_path(self):
        x = FileScore(path="x.py", score=0.0, exported_symbols=1, is_entry_point=False,
                      inbound_references=1)
        y = FileScore(path="y.py", score=0.0, exported_symbols=1, is_entry_point=False,
                      inbound_references=1)
        ranked = [y, x]
        compute_scores(ranked)
        assert [e.path for e in ranked] == ["x.py", "y.py"]


class TestQueryRewriteGate:
    def test_first_turn_skips_rewrite(self):
        from app.services.chat import needs_rewrite
        assert needs_rewrite(0) is False
        assert needs_rewrite(2) is True


class TestConfidenceLabelling:
    def _hit(self, score, similarity=None):
        return RetrievalHit(
            chunk_key="k", file_path="f.py", symbol_path=None,
            start_line=1, end_line=9, content="c",
            score=score, retrieval_source="dense", similarity=similarity,
        )

    def test_no_hits_is_ungrounded(self):
        from app.services.chat import label_confidence
        assert label_confidence([], False) == "ungrounded"

    def test_below_similarity_floor_is_ungrounded(self):
        from app.services.chat import SIMILARITY_FLOOR, label_confidence
        hits = [self._hit(0.5, similarity=SIMILARITY_FLOOR - 0.01)]
        assert label_confidence(hits, False) == "ungrounded"

    def test_low_score_is_partial(self):
        from app.services.chat import GROUNDED_MIN, label_confidence
        hits = [self._hit(GROUNDED_MIN - 0.001, similarity=0.3)]
        assert label_confidence(hits, False) == "partial"

    def test_invalid_citations_downgrade_to_partial(self):
        from app.services.chat import label_confidence
        hits = [self._hit(0.9, similarity=0.3)]
        assert label_confidence(hits, True) == "partial"

    def test_strong_scores_and_valid_citations_grounded(self):
        from app.services.chat import label_confidence
        hits = [self._hit(0.05, similarity=0.3)]
        assert label_confidence(hits, False) == "grounded"
