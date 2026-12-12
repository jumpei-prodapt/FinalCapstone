"""The AI quality gate must fail closed, and its thresholds must not drop below the PDF."""

from typing import Any

from harness.eval_gate import evaluate, load_thresholds

THRESHOLDS = load_thresholds()


def _cases(task: str, n: int) -> list[dict[str, Any]]:
    return [{"task": task, "id": f"{task}-{i}"} for i in range(n)]


def test_empty_case_set_fails() -> None:
    result = evaluate([], THRESHOLDS)
    assert not result.passed


def test_too_few_cases_for_one_task_fails() -> None:
    minimum = THRESHOLDS["min_cases"]
    cases = (
        _cases("extraction", minimum["extraction"])
        + _cases("coverage", minimum["coverage"] - 1)
        + _cases("citation", minimum["citation"])
    )
    result = evaluate(cases, THRESHOLDS)
    assert not result.passed
    assert any(line.startswith("coverage:") for line in result.messages)


def test_enough_cases_without_computed_metrics_does_not_pass() -> None:
    minimum = THRESHOLDS["min_cases"]
    cases = [c for task, n in minimum.items() for c in _cases(task, n)]
    assert not evaluate(cases, THRESHOLDS).passed


def test_thresholds_are_at_least_the_pdf_targets() -> None:
    metrics = THRESHOLDS["metrics"]
    assert metrics["extraction_key_field_accuracy"] >= 0.90
    assert metrics["coverage_agreement"] >= 0.80
    assert THRESHOLDS["max_counts"] == {"automated_rejections": 0, "leaks": 0}
    assert all(int(n) > 0 for n in THRESHOLDS["min_cases"].values())
