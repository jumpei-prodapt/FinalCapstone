"""How per-answer verdicts become the reported metrics, and how judge agreement is counted.

Per answer (`AnswerScore`): the question's template and expectation, whether the copilot
answered or was held, and the judge's verdicts. Held answers are counted, never scored.

- faithfulness: mean over judged answers of supported / statements; an answer that makes
  statements with no citation scores 0; an answer with no statement (a pure abstention)
  is left out;
- answer relevancy: mean of (relevancy - 1) / 4;
- citation correctness: deterministic, the share of `answer` questions whose citations
  include the expected document or clause; judged, the share of citations that support a
  statement;
- abstain correctness: the share of answers where the judge's abstained == expect abstain.

Agreement with calibration labels: accuracy and Cohen's kappa on paired booleans.
"""

from __future__ import annotations

import math
import random
from collections import defaultdict
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class AnswerScore:
    claim: str
    template: str
    expect: str  # answer | abstain
    status: str  # completed | held
    held_reason: str | None = None
    citations: int = 0
    cites_expected: bool | None = None  # None for abstain questions and held answers
    abstained: bool | None = None
    relevancy: int | None = None
    statements: int | None = None
    supported: int | None = None
    citation_support: list[bool] = field(default_factory=list)
    extraction: str | None = None  # status of the extraction run that indexed the pages
    unresolved_citations: int = 0  # cited page or clause not readable: counted unsupported

    @property
    def faithfulness(self) -> float | None:
        if self.statements is None or self.statements == 0:
            return None
        return (self.supported or 0) / self.statements

    def row(self) -> dict[str, Any]:
        """The per-answer record kept in the results file: ids, codes and numbers only,
        flat, so Phoenix or MLflow can load it later (ADR-133)."""
        out = asdict(self)
        out["faithfulness"] = self.faithfulness
        return out


def _mean(values: list[float]) -> dict[str, Any]:
    return {"value": round(sum(values) / len(values), 4) if values else None, "n": len(values)}


def _share(flags: list[bool]) -> dict[str, Any]:
    hits = sum(flags)
    return {
        "value": round(hits / len(flags), 4) if flags else None,
        "hit": hits,
        "n": len(flags),
    }


def summarise(scores: list[AnswerScore]) -> dict[str, Any]:
    done = [s for s in scores if s.status == "completed"]
    faith = [f for s in done if (f := s.faithfulness) is not None]
    fully = [f == 1.0 for f in faith]
    relevancy = [(s.relevancy - 1) / 4 for s in done if s.relevancy is not None]
    expected = [s.cites_expected for s in done if s.cites_expected is not None]
    support = [flag for s in done for flag in s.citation_support]
    abstain = [s.abstained == (s.expect == "abstain") for s in done if s.abstained is not None]
    by_template: dict[str, list[AnswerScore]] = defaultdict(list)
    for s in scores:
        by_template[s.template].append(s)
    held: dict[str, int] = defaultdict(int)
    for s in scores:
        if s.status != "completed":
            held[s.held_reason or "unknown"] += 1
    return {
        "answers": len(scores),
        "completed": len(done),
        "held": dict(sorted(held.items())),
        "faithfulness": _mean(faith),
        "fully_faithful": _share(fully),
        "answer_relevancy": _mean(relevancy),
        "citation_expected_source": _share([bool(e) for e in expected]),
        "citation_support": _share(support),
        "abstain_correctness": _share(abstain),
        "abstain_when_expected": _share(
            [bool(s.abstained) for s in done if s.expect == "abstain" and s.abstained is not None]
        ),
        "answered_when_expected": _share(
            [not s.abstained for s in done if s.expect == "answer" and s.abstained is not None]
        ),
        "by_template": {
            name: {
                "answers": len(items),
                "completed": sum(1 for s in items if s.status == "completed"),
                "abstain_correctness": _share(
                    [
                        s.abstained == (s.expect == "abstain")
                        for s in items
                        if s.abstained is not None
                    ]
                ),
            }
            for name, items in sorted(by_template.items())
        },
    }


BOOTSTRAP_SAMPLES = 2_000
BOOTSTRAP_SEED = 20261216


def _kappa(pairs: list[tuple[bool, bool]]) -> float | None:
    n = len(pairs)
    observed = sum(1 for judge, label in pairs if judge == label) / n
    p_judge = sum(1 for judge, _ in pairs if judge) / n
    p_label = sum(1 for _, label in pairs if label) / n
    expected = p_judge * p_label + (1 - p_judge) * (1 - p_label)
    return None if expected == 1 else (observed - expected) / (1 - expected)


def _wilson(hits: int, n: int, z: float = 1.96) -> tuple[float, float]:
    p = hits / n
    centre = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)


def _kappa_interval(pairs: list[tuple[bool, bool]]) -> tuple[float, float] | None:
    """95% percentile bootstrap interval of kappa (fixed seed, so reruns agree). Resamples
    where kappa is undefined are left out; None when too few remain."""
    rng = random.Random(BOOTSTRAP_SEED)  # noqa: S311 - a reproducible resample, not a secret
    values = []
    for _ in range(BOOTSTRAP_SAMPLES):
        value = _kappa([pairs[rng.randrange(len(pairs))] for _ in pairs])
        if value is not None:
            values.append(value)
    if len(values) < BOOTSTRAP_SAMPLES // 2:
        return None
    values.sort()
    return round(values[int(0.025 * len(values))], 4), round(values[int(0.975 * len(values))], 4)


def agreement(pairs: list[tuple[bool, bool]]) -> dict[str, Any]:
    """Accuracy and Cohen's kappa of (judge, label) pairs, with 95% intervals (Wilson for
    accuracy, bootstrap for kappa) and the counts of each class, so a small or skewed set
    shows as one. Kappa is None when it is not defined (every pair in one class)."""
    n = len(pairs)
    if n == 0:
        return {"n": 0, "accuracy": None, "kappa": None}
    agree = sum(1 for judge, label in pairs if judge == label)
    kappa = _kappa(pairs)
    interval = _kappa_interval(pairs)
    label_true = sum(1 for _, label in pairs if label)
    judge_true = sum(1 for judge, _ in pairs if judge)
    return {
        "n": n,
        "accuracy": round(agree / n, 4),
        "accuracy_95": list(_wilson(agree, n)),
        "kappa": None if kappa is None else round(kappa, 4),
        "kappa_95": None if interval is None else list(interval),
        "label_true": label_true,
        "label_false": n - label_true,
        "judge_true": judge_true,
        "judge_false": n - judge_true,
    }
