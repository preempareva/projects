"""Hybrid RAG scorer — BM25-style keyword scorer + vector results merger.

No external dependencies beyond stdlib. Implements a simplified BM25 (k1=1.5,
b=0.75) over pre-tokenised document chunks, then merges with vector search
scores using reciprocal-rank fusion (RRF).
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Sequence

# ── constants ─────────────────────────────────────────────────────────────────

_K1 = 1.5
_B = 0.75
_RRF_K = 60  # RRF constant


# ── tokenisation ──────────────────────────────────────────────────────────────

_STOPWORDS = frozenset(
    "a an the is was are be been being have has had do does did "
    "will would could should may might shall can of in on at to for "
    "with from by and or not but this that these those it its "
    "i we you he she they me us him her them my our your his her their "
    "what which who whom when where why how".split()
)


def _tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    return [t for t in tokens if t not in _STOPWORDS and len(t) > 1]


# ── BM25 index ────────────────────────────────────────────────────────────────

@dataclass
class BM25Index:
    docs: list[str] = field(default_factory=list)
    _tf: list[Counter] = field(default_factory=list, repr=False)
    _df: Counter = field(default_factory=Counter, repr=False)
    _avgdl: float = 0.0

    def add_document(self, text: str) -> int:
        """Add a document and return its index."""
        tokens = _tokenize(text)
        tf = Counter(tokens)
        self._tf.append(tf)
        for term in tf:
            self._df[term] += 1
        n = len(self.docs)
        self._avgdl = (self._avgdl * n + len(tokens)) / (n + 1)
        self.docs.append(text)
        return n

    def score(self, query: str, doc_idx: int) -> float:
        """BM25 score for one document."""
        tokens = _tokenize(query)
        if not tokens:
            return 0.0
        tf = self._tf[doc_idx]
        dl = sum(tf.values())
        n = len(self.docs)
        score = 0.0
        for term in tokens:
            df = self._df.get(term, 0)
            if df == 0:
                continue
            idf = math.log((n - df + 0.5) / (df + 0.5) + 1)
            freq = tf.get(term, 0)
            norm = freq * (_K1 + 1) / (freq + _K1 * (1 - _B + _B * dl / max(self._avgdl, 1)))
            score += idf * norm
        return score

    def search(self, query: str, top_k: int = 10) -> list[tuple[int, float]]:
        """Return (doc_idx, bm25_score) sorted descending."""
        scores = [(i, self.score(query, i)) for i in range(len(self.docs))]
        scores.sort(key=lambda x: x[1], reverse=True)
        return [(i, s) for i, s in scores[:top_k] if s > 0]


# ── RRF merger ────────────────────────────────────────────────────────────────

def reciprocal_rank_fusion(
    bm25_results: list[tuple[int, float]],
    vector_results: list[tuple[int, float]],
    bm25_weight: float = 0.4,
    vector_weight: float = 0.6,
) -> list[tuple[int, float]]:
    """Merge two ranked lists using weighted RRF scores."""
    rrf: dict[int, float] = {}

    for rank, (doc_idx, _) in enumerate(bm25_results):
        rrf[doc_idx] = rrf.get(doc_idx, 0.0) + bm25_weight / (_RRF_K + rank + 1)

    for rank, (doc_idx, _) in enumerate(vector_results):
        rrf[doc_idx] = rrf.get(doc_idx, 0.0) + vector_weight / (_RRF_K + rank + 1)

    merged = sorted(rrf.items(), key=lambda x: x[1], reverse=True)
    return merged


# ── high-level helper used by the RAG pipeline ────────────────────────────────

def hybrid_search(
    query: str,
    docs: Sequence[str],
    vector_scores: list[tuple[int, float]] | None = None,
    top_k: int = 5,
) -> list[dict]:
    """
    Run BM25 over docs, merge with optional pre-computed vector_scores, return
    top_k results as ``{"doc": str, "score": float, "idx": int}`` dicts.

    Args:
        query: User question.
        docs: List of document/chunk strings (same indices as vector_scores).
        vector_scores: Pre-ranked [(doc_idx, cosine_score), ...] from Redis
                       vector search. Pass None to use BM25 only.
        top_k: Number of results to return.
    """
    if not docs:
        return []

    index = BM25Index()
    for doc in docs:
        index.add_document(doc)

    bm25_results = index.search(query, top_k=top_k * 2)

    if vector_scores:
        merged = reciprocal_rank_fusion(bm25_results, vector_scores)
    else:
        merged = [(idx, score) for idx, score in bm25_results]

    results = []
    seen: set[int] = set()
    for doc_idx, score in merged[:top_k]:
        if doc_idx in seen or doc_idx >= len(docs):
            continue
        seen.add(doc_idx)
        results.append({"idx": doc_idx, "doc": docs[doc_idx], "score": round(score, 4)})

    return results
