"""Ranking metrics for the retrieval evaluation (ADR-170).

A search returns chunks; a person (or the copilot) is helped by the document or page a chunk
comes from. So a chunk ranking is turned into a ranking of units (document ids, or
(document, page) pairs) in the order of their first chunk, and the metrics are taken on
that unit ranking:

- `units_in_top(chunk_units, k)`: the distinct units among the first k chunks, the way the
  copilot sees `TOP_K` chunks;
- `recall_at_k`: relevant units found / min(k, relevant units), "capped" recall, so a
  query with more relevant units than k can still reach 1.0;
- `reciprocal_rank`: 1 / position of the first relevant unit (0 when none is ranked);
- `ndcg_at_k`: binary-gain nDCG, ideal = min(k, relevant units) ones at the top.

Pure functions, no I/O: tests/unit/test_retrieval_eval_metrics.py checks them by hand.
"""

from __future__ import annotations

import math
import statistics
from collections.abc import Hashable, Sequence


def dedupe[U: Hashable](units: Sequence[U]) -> list[U]:
    """The units in order of first appearance."""
    seen: set[U] = set()
    out: list[U] = []
    for unit in units:
        if unit not in seen:
            seen.add(unit)
            out.append(unit)
    return out


def units_in_top[U: Hashable](chunk_units: Sequence[U], k: int) -> list[U]:
    """The distinct units among the first k chunks of a ranking, in order."""
    return dedupe(chunk_units[:k])


def recall_at_k[U: Hashable](ranked: Sequence[U], relevant: set[U], k: int) -> float:
    if not relevant:
        raise ValueError("a query with no relevant unit has no recall")
    found = len(set(ranked[:k]) & relevant)
    return found / min(k, len(relevant))


def reciprocal_rank[U: Hashable](ranked: Sequence[U], relevant: set[U]) -> float:
    for position, unit in enumerate(ranked, start=1):
        if unit in relevant:
            return 1.0 / position
    return 0.0


def ndcg_at_k[U: Hashable](ranked: Sequence[U], relevant: set[U], k: int) -> float:
    if not relevant:
        raise ValueError("a query with no relevant unit has no nDCG")
    dcg = sum(
        1.0 / math.log2(position + 1)
        for position, unit in enumerate(ranked[:k], start=1)
        if unit in relevant
    )
    ideal = sum(1.0 / math.log2(position + 1) for position in range(1, min(k, len(relevant)) + 1))
    return dcg / ideal


def percentile(values: Sequence[float], q: float) -> float:
    """The q-th percentile (0-100) by linear interpolation; 0.0 for no values."""
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    position = (len(ordered) - 1) * q / 100.0
    low = math.floor(position)
    high = math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def mean(values: Sequence[float]) -> float:
    return statistics.fmean(values) if values else 0.0


def evaluate[U: Hashable](
    chunk_units: Sequence[U], relevant: set[U], ks: Sequence[int], ndcg_k: int = 5
) -> dict[str, float]:
    """Recall@k for each k, MRR and nDCG@ndcg_k of one query, from its chunk ranking."""
    out: dict[str, float] = {}
    for k in ks:
        out[f"recall@{k}"] = recall_at_k(units_in_top(chunk_units, k), relevant, k)
    out["mrr"] = reciprocal_rank(dedupe(chunk_units), relevant)
    out[f"ndcg@{ndcg_k}"] = ndcg_at_k(units_in_top(chunk_units, ndcg_k), relevant, ndcg_k)
    return out
