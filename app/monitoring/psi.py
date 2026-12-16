"""Population Stability Index (ADR-127).

PSI = sum over bins of (a - e) * ln(a / e), where e is the reference share of a bin and a
the share in the window being watched. A bin that is empty on either side is floored at
EPSILON before the logarithm (the usual fix; without it one empty bin makes PSI infinite).

Bands, the industry rule of thumb (Yurdakul and Naranjo 2020, Journal of Risk Model
Validation 14(4), https://www.risk.net/journal-of-risk-model-validation/7725371/statistical-properties-of-the-population-stability-index,
checked 2026-12-16): below 0.10 little change, 0.10 to 0.25 moderate, 0.25 and above
significant, action required. The same paper notes the bands carry no stated error rates
and that PSI grows with fewer observations, hence MIN_WINDOW_COUNT.
"""

from __future__ import annotations

import math
from bisect import bisect_left
from collections.abc import Iterable, Sequence

EPSILON = 1e-4
PSI_AMBER = 0.10
PSI_RED = 0.25
# Below this many claims in the window, PSI is reported but given no status: with a few
# dozen claims sampling noise alone crosses 0.10 (ADR-127).
MIN_WINDOW_COUNT = 100
OTHER = "other"


def psi(expected: Sequence[float], actual: Sequence[float], epsilon: float = EPSILON) -> float:
    """PSI of two distributions over the same bins (shares or counts; each is normalised)."""
    if len(expected) != len(actual) or not expected:
        raise ValueError("the two distributions need the same, non-zero number of bins")
    e_total, a_total = sum(expected), sum(actual)
    if e_total <= 0 or a_total <= 0:
        raise ValueError("a distribution with no mass")
    total = 0.0
    for e_raw, a_raw in zip(expected, actual, strict=True):
        e = max(e_raw / e_total, epsilon)
        a = max(a_raw / a_total, epsilon)
        total += (a - e) * math.log(a / e)
    return total


def band(value: float | None) -> str:
    if value is None:
        return "no_data"
    if value >= PSI_RED:
        return "red"
    if value >= PSI_AMBER:
        return "amber"
    return "green"


def numeric_counts(values: Iterable[float], edges: Sequence[float]) -> list[int]:
    """Counts in len(edges) + 1 bins: (-inf, e0], (e0, e1], ..., (e_last, inf)."""
    counts = [0] * (len(edges) + 1)
    for value in values:
        counts[bisect_left(edges, value)] += 1
    return counts


def categorical_counts(values: Iterable[str], categories: Sequence[str]) -> list[int]:
    """Counts per category; anything not listed falls in the last category, OTHER."""
    if not categories or categories[-1] != OTHER:
        raise ValueError(f"the last category is {OTHER!r}")
    index = {c: i for i, c in enumerate(categories)}
    counts = [0] * len(categories)
    for value in values:
        counts[index.get(value, len(categories) - 1)] += 1
    return counts


def quantile_edges(values: Sequence[float], bins: int = 10) -> list[float]:
    """Inner cut points at the reference's quantiles (deciles by default), duplicates
    dropped, so that each reference bin holds about 1/bins of the claims."""
    ordered = sorted(values)
    if not ordered:
        raise ValueError("no values")
    edges: list[float] = []
    for k in range(1, bins):
        cut = ordered[min(len(ordered) - 1, (k * len(ordered)) // bins)]
        if not edges or cut > edges[-1]:
            edges.append(cut)
    return edges
