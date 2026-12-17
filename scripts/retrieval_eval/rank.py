"""Keyword ranking and fusion for the retrieval comparison (ADR-170): no dependency.

- `BM25`: Okapi BM25 (k1 = 1.5, b = 0.75, the Lucene-style idf that is never negative)
  over the same tokenised chunks the vectors are made from. Terms are lower-cased runs of
  letters, digits and underscores, so a privacy token (`tok_<class>_<code>`) stays one term
  and is never split into the clear value's parts (it has none).
- `rrf`: reciprocal rank fusion, score = sum over rankings of 1 / (k + rank), k = 60 as in
  Cormack et al. (2009); ties keep the order of the first ranking.

Experiment code only: the app's search (app/search.py) does not use it.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Sequence

TERM = re.compile(r"[a-z0-9_]+")
RRF_K = 60


def terms(text: str) -> list[str]:
    return TERM.findall(text.lower())


class BM25:
    def __init__(self, documents: Sequence[str], k1: float = 1.5, b: float = 0.75) -> None:
        self.k1, self.b = k1, b
        self._docs = [Counter(terms(text)) for text in documents]
        self._lengths = [sum(counts.values()) for counts in self._docs]
        self._avg = (sum(self._lengths) / len(self._lengths)) if self._lengths else 0.0
        frequency: Counter[str] = Counter()
        for counts in self._docs:
            frequency.update(counts.keys())
        n = len(self._docs)
        self._idf = {
            term: math.log(1.0 + (n - df + 0.5) / (df + 0.5)) for term, df in frequency.items()
        }

    def __len__(self) -> int:
        return len(self._docs)

    def scores(self, query: str, among: Sequence[int] | None = None) -> list[float]:
        """The BM25 score of each document (or of the `among` indices, in that order)."""
        query_terms = terms(query)
        indices = range(len(self._docs)) if among is None else among
        out: list[float] = []
        for index in indices:
            counts, length = self._docs[index], self._lengths[index]
            norm = self.k1 * (1.0 - self.b + self.b * length / self._avg) if self._avg else 0.0
            score = 0.0
            for term in query_terms:
                tf = counts.get(term, 0)
                if tf:
                    score += self._idf[term] * tf * (self.k1 + 1.0) / (tf + norm)
            out.append(score)
        return out


def order(scores: Sequence[float], items: Sequence[int]) -> list[int]:
    """The items by descending score; equal scores keep their given order."""
    return [item for _, item in sorted(zip(scores, items, strict=True), key=lambda p: -p[0])]


def rrf(rankings: Sequence[Sequence[int]], k: int = RRF_K) -> list[int]:
    """Reciprocal rank fusion of rankings of the same items."""
    fused: dict[int, float] = {}
    first_seen: dict[int, int] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, start=1):
            fused[item] = fused.get(item, 0.0) + 1.0 / (k + rank)
            first_seen.setdefault(item, len(first_seen))
    return sorted(fused, key=lambda item: (-fused[item], first_seen[item]))
