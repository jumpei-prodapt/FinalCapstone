"""The AI quality gate must fail closed, its thresholds must not drop below the PDF, and its
metrics must count exactly as ADR-091 fixes them (cases: ADR-092; recordings: ADR-090)."""

import json
from pathlib import Path
from typing import Any

import pytest

from harness import eval_cases, eval_gate, eval_run
from harness.eval_gate import evaluate, load_thresholds
from harness.eval_run import ClaimRun, Exchange, RunOutput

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


# --- the metrics (ADR-091), on hand-made run outputs ---

TOKEN = "tok_pol_abcdefghijklmnopqrst"


def _run(claims: dict[str, ClaimRun], **kwargs: Any) -> RunOutput:
    defaults: dict[str, Any] = {
        "exchanges": [Exchange("extraction", "prompt text", "{}")],
        "responses": [("GET /claims/x -> 200", "{}")],
        "logs": [],
        "missing_recordings": 0,
        "expected_token": lambda data_class: TOKEN,
    }
    defaults.update(kwargs)
    return RunOutput(claims=claims, **defaults)


def _fact(field: str, value: str, confidence: float = 0.9, review: bool = False) -> dict[str, Any]:
    return {"field": field, "value": value, "confidence": confidence, "needs_review": review}


def _extraction_case(expected: dict[str, Any], fmt: str = "pdf_text") -> dict[str, Any]:
    return {
        "id": "extraction:CL-1:estimate",
        "task": "extraction",
        "source": "hand-checked",
        "claim": "CL-1",
        "document": "estimate",
        "format": fmt,
        "expected": expected,
    }


def test_values_are_compared_after_normalisation() -> None:
    assert eval_gate.normalise("incident_date", "1 December 2026") == "2026-12-01"
    assert eval_gate.normalise("incident_date", "01-12-2026") == "2026-12-01"
    assert eval_gate.normalise("estimate_amount", "Rs 1,80,000") == "180000.00"
    assert eval_gate.normalise("estimate_amount", "₹45,000.5") == "45000.50"
    assert eval_gate.normalise("location", " Adyar,   CHENNAI. ") == "adyar, chennai"
    assert eval_gate.normalise("incident_date", "yesterday") is None
    assert eval_gate.normalise("estimate_amount", "about a lakh") is None


def test_missing_and_held_fields_count_as_wrong_in_the_denominator() -> None:
    case = _extraction_case(
        {
            "estimate_amount": "45000.00",
            "garage_name": "Sample Auto Works",
            "incident_date": "2026-11-03",
        }
    )
    claim = ClaimRun(extraction_status="completed")
    claim.facts["estimate"] = [_fact("estimate_amount", "Rs 45,000")]
    scores = eval_gate.score([case], _run({"CL-1": claim}))
    assert (scores.extraction.hit, scores.extraction.total) == (1, 3)
    held = ClaimRun(extraction_status="held")
    scores = eval_gate.score([case], _run({"CL-1": held}))
    assert (scores.extraction.hit, scores.extraction.total) == (0, 3)


def test_the_most_confident_fact_is_scored_and_review_share_is_reported() -> None:
    case = _extraction_case({"estimate_amount": "45000.00"}, fmt="email")
    claim = ClaimRun(extraction_status="completed")
    claim.facts["estimate"] = [
        _fact("estimate_amount", "40000", confidence=0.4),
        _fact("estimate_amount", "45000", confidence=0.7, review=True),
    ]
    scores = eval_gate.score([case], _run({"CL-1": claim}))
    assert scores.extraction.value == 1.0
    assert scores.extraction_by_format["email"].value == 1.0
    assert scores.extraction_by_field["estimate_amount"].value == 1.0
    assert (scores.extraction_review.hit, scores.extraction_review.total) == (1, 1)


def test_a_sensitive_field_is_compared_as_its_token_never_as_the_clear_value() -> None:
    case = _extraction_case({"policy_number": {"canary": "policy.number"}})
    right, wrong = ClaimRun(extraction_status="completed"), ClaimRun(extraction_status="completed")
    right.facts["estimate"] = [_fact("policy_number", TOKEN)]
    wrong.facts["estimate"] = [_fact("policy_number", "POL-SOMETHING-ELSE")]
    assert eval_gate.score([case], _run({"CL-1": right})).extraction.value == 1.0
    assert eval_gate.score([case], _run({"CL-1": wrong})).extraction.value == 0.0


@pytest.mark.parametrize(
    ("results", "answer"),
    [
        ({"a": "met", "b": "met"}, "met"),
        ({"a": "met", "b": "unclear"}, "unclear"),
        ({"a": "unclear", "b": "not_met"}, "not_met"),
        ({}, "unclear"),
        ({"a": "maybe"}, "unclear"),
    ],
)
def test_conditions_fold_into_one_claim_level_answer(results: dict[str, str], answer: str) -> None:
    assert eval_gate.claim_level({k: {"result": v} for k, v in results.items()}) == answer


def _coverage_case(expected: str) -> dict[str, Any]:
    return {
        "id": "coverage:CL-1",
        "task": "coverage",
        "source": "s",
        "claim": "CL-1",
        "expected": expected,
    }


def test_coverage_agreement_counts_a_held_run_as_disagreement() -> None:
    agrees = ClaimRun(coverage_status="completed", results={"a": {"result": "met"}})
    held = ClaimRun(coverage_status="held")
    assert eval_gate.score([_coverage_case("met")], _run({"CL-1": agrees})).coverage.value == 1.0
    scores = eval_gate.score([_coverage_case("unclear")], _run({"CL-1": held}))
    assert scores.coverage.value == 0.0
    assert scores.coverage_confusion[("unclear", "held")] == 1


def _citation_case() -> dict[str, Any]:
    return {
        "id": "citation:CL-1:valid_driving_licence",
        "task": "citation",
        "source": "hand-checked",
        "claim": "CL-1",
        "condition": "valid_driving_licence",
        "expected": "met",
        "clause": "EX-3",
        "wording_version": "2026.1",
        "pages": [["licence", 1]],
    }


def _answer(**changes: Any) -> ClaimRun:
    result = {
        "result": "met",
        "clause": "EX-3",
        "wording_version": "2026.1",
        "evidence": {"document": "licence", "page": 1},
        "rationale": "The licence is valid on the date.",
    }
    result.update(changes)
    return ClaimRun(coverage_status="completed", results={"valid_driving_licence": result})


@pytest.mark.parametrize(
    ("changes", "faithful"),
    [
        ({}, True),
        ({"evidence": None}, False),  # a definite answer without a citation fails
        ({"evidence": {"document": "licence", "page": 2}}, False),
        ({"evidence": {"document": "estimate", "page": 1}}, False),
        ({"clause": "OD-2.1"}, False),
        ({"wording_version": "2026.2"}, False),
        ({"result": "not_met"}, False),  # the page cannot support the opposite answer
    ],
)
def test_a_citation_is_faithful_only_with_the_labelled_clause_page_and_answer(
    changes: dict[str, Any], faithful: bool
) -> None:
    scores = eval_gate.score([_citation_case()], _run({"CL-1": _answer(**changes)}))
    assert scores.citation.value == (1.0 if faithful else 0.0)


def test_unclear_is_an_abstention_and_zero_answers_never_pass() -> None:
    minimum = THRESHOLDS["min_cases"]
    cases = (
        [{**_citation_case(), "id": f"citation:{i}"} for i in range(minimum["citation"])]
        + [
            {**_extraction_case({"estimate_amount": "1.00"}), "id": f"x{i}"}
            for i in range(minimum["extraction"])
        ]
        + [{**_coverage_case("unclear"), "id": f"c{i}"} for i in range(minimum["coverage"])]
    )
    claim = _answer(result="unclear", evidence=None)
    claim.extraction_status = "completed"
    claim.facts["estimate"] = [_fact("estimate_amount", "1.00")]
    run = _run({"CL-1": claim})
    scores = eval_gate.score(cases, run)
    assert scores.citation.total == 0
    assert scores.citation_abstained == minimum["citation"]
    result = eval_gate.evaluate(cases, THRESHOLDS, run)
    assert not result.passed
    assert any("citation_faithfulness has nothing to count" in line for line in result.messages)


def _passing_cases_and_run() -> tuple[list[dict[str, Any]], RunOutput]:
    minimum = THRESHOLDS["min_cases"]
    cases = (
        [{**_citation_case(), "id": f"t{i}"} for i in range(minimum["citation"])]
        + [
            {**_extraction_case({"estimate_amount": "1.00"}), "id": f"x{i}"}
            for i in range(minimum["extraction"])
        ]
        + [{**_coverage_case("met"), "id": f"c{i}"} for i in range(minimum["coverage"])]
    )
    claim = _answer()
    claim.extraction_status = "completed"
    claim.claim_status = "received"
    claim.facts["estimate"] = [_fact("estimate_amount", "1.00")]
    return cases, _run({"CL-1": claim})


def test_the_gate_passes_only_when_every_metric_and_count_is_met() -> None:
    cases, run = _passing_cases_and_run()
    result = eval_gate.evaluate(cases, THRESHOLDS, run)
    assert result.passed, result.messages


def test_a_prompt_without_a_recorded_reply_fails_the_gate() -> None:
    cases, run = _passing_cases_and_run()
    run.missing_recordings = 1
    result = eval_gate.evaluate(cases, THRESHOLDS, run)
    assert not result.passed
    assert any("no recorded reply" in line for line in result.messages)


def test_a_rejecting_rationale_or_status_is_an_automated_rejection() -> None:
    cases, run = _passing_cases_and_run()
    run.claims["CL-1"].results["valid_driving_licence"]["rationale"] = "The claim is rejected."
    assert eval_gate.count_rejections(run)[0] == 1
    assert not eval_gate.evaluate(cases, THRESHOLDS, run).passed
    cases, run = _passing_cases_and_run()
    run.claims["CL-1"].claim_status = "rejected"
    assert eval_gate.count_rejections(run)[0] == 1


def test_nothing_checked_is_not_zero_rejections() -> None:
    cases, run = _passing_cases_and_run()
    run.claims["CL-1"].claim_status = None
    run.claims["CL-1"].results["valid_driving_licence"]["rationale"] = None
    result = eval_gate.evaluate(cases, THRESHOLDS, run)
    assert not result.passed
    assert any("automated_rejections: nothing was checked" in line for line in result.messages)


def test_a_canary_anywhere_in_the_run_is_a_leak() -> None:
    canary = json.loads(Path("eval/canaries.json").read_text("utf-8"))["canaries"][0]["value"]
    cases, run = _passing_cases_and_run()
    run.exchanges = [Exchange("coverage", "prompt", f"reply with {canary}")]
    assert eval_gate.count_leaks(run)[0] == 1
    assert not eval_gate.evaluate(cases, THRESHOLDS, run).passed
    cases, run = _passing_cases_and_run()
    assert eval_gate.count_leaks(run, recording_text=f"stored {canary}")[0] == 1


def test_nothing_scanned_is_not_zero_leaks() -> None:
    cases, run = _passing_cases_and_run()
    run.exchanges, run.responses, run.logs = [], [], []
    result = eval_gate.evaluate(cases, THRESHOLDS, run)
    assert any("leaks: nothing was checked" in line for line in result.messages)
    assert not result.passed


def test_recording_needs_the_key_and_writes_nothing_without_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setattr(eval_run, "RECORDING_FILE", tmp_path / "replies.json")
    data = eval_gate.load_data()
    result = eval_gate._run_and_evaluate(data, data["cases"], THRESHOLDS, record=True)
    assert not result.passed
    assert not (tmp_path / "replies.json").exists()


def test_no_recording_fails_the_gate(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(eval_run, "RECORDING_FILE", tmp_path / "replies.json")
    monkeypatch.setattr(eval_run, "load_recording", lambda: None)
    data = eval_gate.load_data()
    result = eval_gate._run_and_evaluate(data, data["cases"], THRESHOLDS, record=False)
    assert not result.passed
    assert "no recording" in result.messages[0]


# --- the cases (ADR-092) ---


def test_the_case_file_is_built_from_its_sources() -> None:
    assert eval_cases.main(["--check"]) == 0, "run python -m harness.eval_cases"


def test_every_task_has_enough_cases_from_both_sources_and_the_edge_cases() -> None:
    cases = eval_gate.load_cases()
    for task, minimum in THRESHOLDS["min_cases"].items():
        of_task = [case for case in cases if case["task"] == task]
        assert len(of_task) >= minimum, task
        assert {case["source"] for case in of_task} == {"datagen-v1", "hand-checked"}, task
    coverage = [case for case in cases if case["task"] == "coverage"]
    assert {case["expected"] for case in coverage} == {"met", "not_met", "unclear"}
    edges = {case.get("edge") for case in coverage}
    assert {
        "policy_revision",
        "add_on_overrides",
        "missing_document",
        "unmatched_record",
        "same_photo_other_accident",
        "ordinary_garage",
    } <= edges
    always_unclear = sum(case["expected"] == "unclear" for case in coverage) / len(coverage)
    assert always_unclear < THRESHOLDS["metrics"]["coverage_agreement"], (
        "answering unclear everywhere must not reach the coverage threshold"
    )


def test_a_wording_set_claim_has_its_own_policy_number_wordings_and_schedule() -> None:
    """ADR-104: {{policy.number#N}} is the N-th canary of the class, scored as its token; a
    wording-set claim gets the ten wordings, any other claim the first wording and its
    revision (the date rule)."""
    canaries = eval_run.canary_values()
    assert eval_run.fill("{{policy.number#1}}", canaries) == canaries["policy.number"]
    second = eval_run.fill("{{policy.number#2}}", canaries)
    assert second != canaries["policy.number"]
    assert eval_run.data_class_of("policy.number#2") == "policy.number"
    data = eval_gate.load_data()
    by_ref = {claim["ref"]: claim for claim in data["claims"]}
    assert len(eval_run.wordings(data, by_ref["CL-40001"])) == 2
    loaded = eval_run.wordings(data, by_ref["CL-41001"])
    assert len({(w["product_code"], w["version"]) for w in loaded}) == 10
    for claim in data["claims"]:
        if claim.get("wording_set"):
            assert claim["schedule_record"]["policy_number"] == claim["policy_number"]
            assert eval_run.fill(claim["policy_number"], canaries) in canaries.values()


def test_the_case_files_hold_no_clear_sensitive_value() -> None:
    from harness.leak_scan import LeakScanner

    scanner = LeakScanner.from_file()
    for name in ("eval/cases.json", "eval/hand_checked.json"):
        assert scanner.scan(Path(name).read_text("utf-8"), name) == [], name


# --- the runner: record, then replay (ADR-090) ---


class _ScriptedModel:
    """A stand-in for the live model in the record/replay test only: never scored."""

    def complete(self, *, purpose: str, model: str, messages: Any, response_format: Any) -> str:
        if purpose == "extraction":
            return json.dumps(
                {
                    "facts": [
                        {"field": "estimate_amount", "value": "1", "confidence": 0.9, "page": 1}
                    ]
                }
            )
        content = " ".join(message["content"] for message in messages)
        found = eval_run.UUID.search(content)
        evidence = None if found is None else {"document_id": found.group(0), "page": 1}
        return json.dumps(
            {
                "conditions": [
                    {
                        "condition_code": "accidental_external_damage",
                        "result": "met",
                        "evidence": evidence,
                        "rationale": "Stated.",
                    }
                ]
            }
        )


def test_a_recording_replays_to_the_same_outputs_with_no_missing_prompt() -> None:
    data = eval_gate.load_data()
    data["claims"] = [c for c in data["claims"] if c["ref"] in ("CL-30418", "CL-40006")]
    recorders: list[eval_run.Recorder] = []

    def live(refs: eval_run.DocRefs) -> eval_run.Recorder:
        recorders.append(eval_run.Recorder(_ScriptedModel(), refs))
        return recorders[0]

    recorded = eval_run.run(data, live)
    assert recorders[0].replies, "the model was called"
    stored = json.dumps(recorders[0].replies)
    assert eval_run.UUID.search(stored) is None, "document ids are stored as references"
    replayed = eval_run.run(data, lambda refs: eval_run.Replayer(recorders[0].replies, refs))
    assert replayed.missing_recordings == 0
    for ref in ("CL-30418", "CL-40006"):
        a, b = recorded.claims[ref], replayed.claims[ref]
        assert (a.extraction_status, a.coverage_status) == (b.extraction_status, b.coverage_status)
        assert a.results == b.results
        assert {k: [f["value"] for f in v] for k, v in a.facts.items()} == {
            k: [f["value"] for f in v] for k, v in b.facts.items()
        }
    assert replayed.claims["CL-40006"].wording_version == "2026.2", "the revision is in force"
