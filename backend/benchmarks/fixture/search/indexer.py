"""Inverted-index search over documents."""

import math
import re
from collections import Counter, defaultdict


def tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


class SearchIndex:
    """Classic TF-IDF inverted index with cosine scoring."""

    def __init__(self) -> None:
        self.postings: dict[str, dict[str, int]] = defaultdict(dict)
        self.doc_lengths: dict[str, float] = {}
        self.total_docs = 0

    def add_document(self, doc_id: str, text: str) -> None:
        tokens = tokenize(text)
        counts = Counter(tokens)
        for token, count in counts.items():
            self.postings[token][doc_id] = count
        self.doc_lengths[doc_id] = math.sqrt(sum(c * c for c in counts.values()))
        self.total_docs += 1

    def query_index(self, query: str, limit: int = 10) -> list[tuple[str, float]]:
        """Rank documents by cosine similarity to the query string."""
        q_counts = Counter(tokenize(query))
        scores: dict[str, float] = defaultdict(float)
        for token, q_count in q_counts.items():
            docs = self.postings.get(token)
            if not docs:
                continue
            idf = math.log(1 + self.total_docs / len(docs))
            for doc_id, t_count in docs.items():
                scores[doc_id] += q_count * t_count * idf
        ranked = []
        for doc_id, score in scores.items():
            norm = self.doc_lengths.get(doc_id, 1.0)
            if norm > 0:
                ranked.append((doc_id, score / norm))
        ranked.sort(key=lambda pair: -pair[1])
        return ranked[:limit]


def build_index(documents: dict[str, str]) -> SearchIndex:
    index = SearchIndex()
    for doc_id, text in documents.items():
        index.add_document(doc_id, text)
    return index
