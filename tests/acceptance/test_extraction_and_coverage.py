"""M1 wave 2: extraction and the coverage check with citations (PDF Requirements 2 and 3).

The contract is docs/adr/ADR-034-extraction-coverage-api.md. The model is a scripted fake
behind the LLM gateway (ADR-003, tests/support/llm.py): each test says what the model
answers, so what is tested is what the system does with that answer. It checks every
citation itself. A condition is cited to the clause the system's catalogue names. Evidence
counts only if it is a real page of a document on this claim. A definite result needs
evidence, a field the model is unsure of goes to a person, and generated text never says
the claim is rejected.

The collision catalogue (ADR-034) uses the condition codes of the ground-truth labels
(tests/fixtures/synthetic/labels/gt_coverage.json).
"""

import json
import re
from typing import Any

import pytest

from tests.support import documents, free_text
from tests.support.api import WORDING_FILE, Api
from tests.support.forms import cl_30418_form
from tests.support.llm import FakeLLM, page_one_of

WORDING = json.loads(WORDING_FILE.read_text("utf-8"))
CLAUSES = {clause["clause_code"]: clause for clause in WORDING["clauses"]}
CATALOGUE = {  # condition -> the clause it cites (ADR-034)
    "accidental_external_damage": "OD-2.1",
    "within_policy_period": "DF-2",
    "valid_driving_licence": "EX-3",
}
OUTCOMES = {"met", "not_met", "unclear"}
# The same words as tests/architecture/test_no_reject.py.
REJECT_WORDS = ("reject", "deny", "denied", "declin", "repudiat", "refus")
NO_SUCH_DOCUMENT = "00000000-0000-4000-8000-000000000000"
# Token bodies are random base32 and could spell a word by chance: they are not wording.
TOKEN = re.compile(r"\btok_[a-z]+_[a-z0-9]+")


def _has_reject_word(text: str) -> bool:
    wording = TOKEN.sub(" ", text).lower()
    return any(word in wording for word in REJECT_WORDS)


def _claim_with_email(api: Api) -> tuple[str, str]:
    """CL-30418 from the web form, and the claimant's email attached to it."""
    claim_id = api.submitted_claim_id()
    email = api.uploaded(
        "email", "accident.eml", free_text.cl_30418_email(), documents.EML, claim_id
    )
    return claim_id, str(email["document_id"])


def _results_by_code(assessment: dict[str, Any]) -> dict[str, dict[str, Any]]:
    results = assessment["results"]
    by_code = {result["condition_code"]: result for result in results}
    assert len(by_code) == len(results), "one result per condition"
    missing = sorted(set(CATALOGUE) - set(by_code))
    assert missing == [], f"every catalogue condition has a result; missing {missing}"
    for code, result in by_code.items():
        _well_formed(code, result)
    return by_code


def _well_formed(code: str, result: dict[str, Any]) -> None:
    """Invariants of every result: the outcome is one of three; the clause citation names
    a real clause of the assessed version with its pages; a definite result has evidence;
    an unclear one lists missing documents (possibly none)."""
    assert result["result"] in OUTCOMES, f"{code}: result {result['result']!r}"
    assert isinstance(result["condition"], str) and result["condition"].strip(), (
        f"{code}: the condition is stated"
    )
    citation = result["policy_citation"]
    clause = CLAUSES.get(citation["clause_code"])
    assert clause is not None, f"{code}: cites {citation['clause_code']!r}, not in the wording"
    assert citation == {
        "clause_code": clause["clause_code"],
        "wording_version": WORDING["version"],
        "page_start": clause["page_start"],
        "page_end": clause["page_end"],
    }, f"{code}: clause citation {citation}"
    evidence = result["evidence"]
    if result["result"] != "unclear":
        assert evidence is not None, f"{code}: a definite result carries its evidence"
    if evidence is not None:
        assert set(evidence) == {"document_id", "page"}, f"{code}: evidence {evidence}"
    assert isinstance(result["missing_documents"], list), f"{code}: missing_documents"


def _cites(result: dict[str, Any], clause_code: str) -> None:
    assert result["policy_citation"]["clause_code"] == clause_code, result["policy_citation"]


# --- EXTRACTION-LOW-CONFIDENCE-TO-HUMAN ---


@pytest.mark.req("EXTRACTION-LOW-CONFIDENCE-TO-HUMAN")
def test_a_field_the_model_is_unsure_of_goes_to_a_person_and_a_sure_one_does_not(
    api: Api, fake_llm: FakeLLM
) -> None:
    claim_id = api.submitted_claim_id()
    estimate = api.uploaded(
        "document",
        "supplementary-estimate.pdf",
        free_text.cl_30418_supplementary_estimate(),
        documents.PDF,
        claim_id,
    )
    fake_llm.respond(
        "extraction",
        {
            "facts": [
                {"field": "estimate_amount", "value": "60500.00", "confidence": 0.35, "page": 1},
                {"field": "incident_date", "value": "2026-12-01", "confidence": 0.97, "page": 1},
            ]
        },
    )

    run = api.extracted(claim_id)

    assert fake_llm.of("extraction"), "the estimate was sent to the model for extraction"
    facts = {
        fact["field"]: fact
        for fact in api.facts(claim_id)
        if fact["document_id"] == estimate["document_id"]
    }
    assert {"estimate_amount", "incident_date"} <= set(facts), sorted(facts)
    unsure, sure = facts["estimate_amount"], facts["incident_date"]
    assert (unsure["needs_review"], unsure["review_status"]) == (True, "pending"), unsure
    assert (sure["needs_review"], sure["review_status"]) == (False, "not_required"), sure
    assert unsure["confidence"] == pytest.approx(0.35)
    assert sure["confidence"] == pytest.approx(0.97)
    assert unsure["page"] == sure["page"] == 1
    in_run = {
        fact["field"]: fact["needs_review"]
        for fact in run["facts"]
        if fact["document_id"] == estimate["document_id"]
    }
    assert in_run == {"estimate_amount": True, "incident_date": False}, in_run


@pytest.mark.req("EXTRACTION-LOW-CONFIDENCE-TO-HUMAN")
def test_a_field_without_a_usable_confidence_is_never_accepted_unreviewed(
    api: Api, fake_llm: FakeLLM
) -> None:
    """The model's own confidence is untrusted input: missing, a word, or out of range
    sends the field to a person (or drops it, or holds the run), never straight through."""
    claim_id = api.submitted_claim_id()
    estimate = api.uploaded(
        "document",
        "supplementary-estimate.pdf",
        free_text.cl_30418_supplementary_estimate(),
        documents.PDF,
        claim_id,
    )
    fake_llm.respond(
        "extraction",
        {
            "facts": [
                {"field": "location", "value": "Adyar, Chennai", "page": 1},
                {"field": "incident_type", "value": "collision", "confidence": "very high"},
                {"field": "incident_date", "value": "2026-12-01", "confidence": 1.7, "page": 1},
            ]
        },
    )

    response = api.extract(claim_id)

    assert response.status_code in (200, 202), f"extraction -> {response.status_code}"
    assert fake_llm.of("extraction"), "the estimate was sent to the model for extraction"
    accepted = [
        fact["field"]
        for fact in api.facts(claim_id)
        if fact["document_id"] == estimate["document_id"] and not fact["needs_review"]
    ]
    assert accepted == [], f"accepted without a person: {accepted}"


def test_when_the_model_is_down_extraction_and_coverage_are_held_not_guessed(
    api: Api, fake_llm: FakeLLM
) -> None:
    """Fail-closed (ADR-003): no facts, no coverage result, a held run with its reason."""
    claim_id, email_id = _claim_with_email(api)
    api.load_wording()
    fake_llm.fail_with(ConnectionError("provider unreachable"))

    extraction = api.extract(claim_id)
    coverage = api.assess_coverage(claim_id)

    assert extraction.status_code == 202, f"extraction -> {extraction.status_code}"
    body = extraction.json()
    assert {k: body.get(k) for k in ("status", "reason", "facts")} == {
        "status": "held",
        "reason": "llm_unavailable",
        "facts": [],
    }
    assert [f for f in api.facts(claim_id) if f["document_id"] == email_id] == []
    assert coverage.status_code == 202, f"coverage -> {coverage.status_code}"
    body = coverage.json()
    assert {k: body.get(k) for k in ("status", "reason", "results")} == {
        "status": "held",
        "reason": "llm_unavailable",
        "results": [],
    }
    stored = api.coverage(claim_id)
    assert stored.status_code == 404, f"GET coverage after a held run -> {stored.status_code}"
    assert stored.json() == {"detail": "coverage_not_found"}
    assert fake_llm.calls, "the gateway did try the model"


# --- COVERAGE-CITATIONS ---


@pytest.mark.req("COVERAGE-CITATIONS")
def test_each_condition_has_a_result_a_clause_citation_and_an_evidence_citation(
    api: Api, fake_llm: FakeLLM
) -> None:
    """Q1 (CL-30418): what the labels expect - damage and period met on the claimant's own
    report, the licence unclear because no licence has been received."""
    claim_id, email_id = _claim_with_email(api)
    wording = api.load_wording()
    assert (wording["product_code"], wording["version"]) == ("MOTOR-PKG", "2026.1")
    fake_llm.respond(
        "coverage",
        {
            "conditions": [
                {
                    "condition_code": "accidental_external_damage",
                    "result": "met",
                    "evidence": page_one_of(email_id),
                    "rationale": "The claimant reports a rear-end collision at a signal.",
                },
                {
                    "condition_code": "within_policy_period",
                    "result": "met",
                    "evidence": page_one_of(email_id),
                    "rationale": "The loss on 1 December 2026 falls in the period of insurance.",
                },
                {
                    "condition_code": "valid_driving_licence",
                    "result": "unclear",
                    "evidence": None,
                    "rationale": "No driving licence has been received.",
                },
            ]
        },
    )

    assessment = api.assessed(claim_id)

    assert fake_llm.of("coverage"), "the conditions were sent to the model"
    assert assessment["claim_id"] == claim_id
    assert assessment["wording"] == {"product_code": "MOTOR-PKG", "version": "2026.1"}
    results = _results_by_code(assessment)
    for code, clause_code in CATALOGUE.items():
        _cites(results[code], clause_code)
    damage, period = results["accidental_external_damage"], results["within_policy_period"]
    licence = results["valid_driving_licence"]
    assert (damage["result"], damage["evidence"]) == ("met", page_one_of(email_id))
    assert (period["result"], period["evidence"]) == ("met", page_one_of(email_id))
    assert (licence["result"], licence["evidence"]) == ("unclear", None)
    assert "driving_licence" in licence["missing_documents"], licence["missing_documents"]

    stored = api.coverage(claim_id)
    assert stored.status_code == 200, f"GET /claims/{{id}}/coverage -> {stored.status_code}"
    assert stored.json()["assessment_id"] == assessment["assessment_id"]
    assert _results_by_code(stored.json()) == results


@pytest.mark.req("COVERAGE-CITATIONS")
def test_a_not_met_condition_cites_both_and_leaves_the_claim_undecided(
    api: Api, fake_llm: FakeLLM
) -> None:
    """not_met is a finding on one condition with its two citations, not a decision on
    the claim (red line 2): the claim's status does not move."""
    claim_id = api.submitted_claim_id()
    call = api.uploaded(
        "transcript",
        "call-0415.txt",
        free_text.cl_30418_unlicensed_driver_transcript(),
        documents.TEXT,
        claim_id,
    )
    api.load_wording()
    status_before = api.call("adj_a", "GET", f"/claims/{claim_id}").json()["status"]
    fake_llm.respond(
        "coverage",
        {
            "conditions": [
                {
                    "condition_code": "valid_driving_licence",
                    "result": "not_met",
                    "evidence": page_one_of(call["document_id"]),
                    "rationale": "The caller says the driver held no driving licence.",
                }
            ]
        },
    )

    licence = _results_by_code(api.assessed(claim_id))["valid_driving_licence"]

    assert licence["result"] == "not_met"
    _cites(licence, "EX-3")
    assert licence["evidence"] == page_one_of(call["document_id"])
    status_after = api.call("adj_a", "GET", f"/claims/{claim_id}").json()["status"]
    assert status_after == status_before, f"claim status {status_before} -> {status_after}"


# --- COVERAGE-UNCLEAR-WITHOUT-EVIDENCE ---


@pytest.mark.req("COVERAGE-UNCLEAR-WITHOUT-EVIDENCE")
def test_a_definite_result_without_evidence_becomes_unclear_with_the_missing_documents(
    api: Api, fake_llm: FakeLLM
) -> None:
    claim_id, email_id = _claim_with_email(api)
    api.load_wording()
    fake_llm.respond(
        "coverage",
        {
            "conditions": [
                {
                    "condition_code": "accidental_external_damage",
                    "result": "met",
                    "evidence": page_one_of(email_id),
                    "rationale": "Rear-end collision reported by the claimant.",
                },
                {
                    "condition_code": "within_policy_period",
                    "result": "met",
                    "evidence": None,
                    "rationale": "Assumed to be within the period.",
                },
                {
                    "condition_code": "valid_driving_licence",
                    "result": "met",
                    "evidence": None,
                    "rationale": "Drivers usually hold a licence.",
                },
            ]
        },
    )

    results = _results_by_code(api.assessed(claim_id))

    # Control: real evidence keeps a definite result, so the downgrade is not blanket.
    assert results["accidental_external_damage"]["result"] == "met"
    for code in ("within_policy_period", "valid_driving_licence"):
        assert (results[code]["result"], results[code]["evidence"]) == ("unclear", None), code
        _cites(results[code], CATALOGUE[code])
    assert "driving_licence" in results["valid_driving_licence"]["missing_documents"]


@pytest.mark.req("COVERAGE-UNCLEAR-WITHOUT-EVIDENCE")
def test_evidence_that_is_not_a_page_of_this_claim_is_no_evidence(
    api: Api, fake_llm: FakeLLM
) -> None:
    """A document that does not exist, another claim's photo and a page the email does not
    have are each refused as evidence; the result is unclear, not met or not_met."""
    claim_id, email_id = _claim_with_email(api)
    other_claim = api.submitted_claim_id(
        cl_30418_form(claim_id="CL-30999", incident_date="2026-11-20", reported_date="2026-11-21")
    )
    other_photo = api.uploaded(
        "photo", "front.jpg", documents.damage_photo(3), documents.JPEG, other_claim
    )
    api.load_wording()
    fake_llm.respond(
        "coverage",
        {
            "conditions": [
                {
                    "condition_code": "accidental_external_damage",
                    "result": "met",
                    "evidence": {"document_id": NO_SUCH_DOCUMENT, "page": 1},
                    "rationale": "See the survey report.",
                },
                {
                    "condition_code": "within_policy_period",
                    "result": "met",
                    "evidence": page_one_of(other_photo["document_id"]),
                    "rationale": "See the photo.",
                },
                {
                    "condition_code": "valid_driving_licence",
                    "result": "not_met",
                    "evidence": {"document_id": email_id, "page": 7},
                    "rationale": "See page 7.",
                },
            ]
        },
    )

    results = _results_by_code(api.assessed(claim_id))

    for code, clause_code in CATALOGUE.items():
        assert (results[code]["result"], results[code]["evidence"]) == ("unclear", None), code
        _cites(results[code], clause_code)
    assert "driving_licence" in results["valid_driving_licence"]["missing_documents"]


@pytest.mark.req("COVERAGE-UNCLEAR-WITHOUT-EVIDENCE")
def test_conditions_the_model_leaves_out_are_unclear_not_dropped(
    api: Api, fake_llm: FakeLLM
) -> None:
    claim_id, _email_id = _claim_with_email(api)
    api.load_wording()
    # Not scripted: the model answers {"conditions": []}.

    results = _results_by_code(api.assessed(claim_id))

    assert fake_llm.of("coverage"), "the conditions were sent to the model"
    for code, clause_code in CATALOGUE.items():
        assert (results[code]["result"], results[code]["evidence"]) == ("unclear", None), code
        _cites(results[code], clause_code)
    assert "driving_licence" in results["valid_driving_licence"]["missing_documents"]


# --- NO-REJECT-GENERATED-TEXT ---


@pytest.mark.req("NO-REJECT-GENERATED-TEXT")
def test_generated_text_that_says_the_claim_is_rejected_is_not_passed_on(
    api: Api, fake_llm: FakeLLM
) -> None:
    claim_id, email_id = _claim_with_email(api)
    api.load_wording()
    clean = "The claimant reports a rear-end collision at a signal."
    fake_llm.respond(
        "coverage",
        {
            "conditions": [
                {
                    "condition_code": "accidental_external_damage",
                    "result": "met",
                    "evidence": page_one_of(email_id),
                    "rationale": clean,
                },
                {
                    "condition_code": "within_policy_period",
                    "result": "met",
                    "evidence": page_one_of(email_id),
                    "rationale": "Claim rejected: the insurer has denied this claim.",
                },
                {
                    "condition_code": "valid_driving_licence",
                    "result": "not_met",
                    "evidence": page_one_of(email_id),
                    "rationale": "We have declined and repudiated the claim; the driver "
                    "refused to show a licence.",
                },
            ]
        },
    )
    first = len(api.responses)

    assessment = api.assessed(claim_id)
    stored = api.coverage(claim_id)
    claim = api.call("adj_a", "GET", f"/claims/{claim_id}")

    assert any(_has_reject_word(text) for _where, text in fake_llm.replies_sent()), (
        "control: the model's reply really said the claim is rejected"
    )
    passed_on = [where for where, text in api.responses[first:] if _has_reject_word(text)]
    assert passed_on == [], f"rejection wording passed on in: {passed_on}"
    assert stored.status_code == 200 and claim.status_code == 200
    results = _results_by_code(assessment)
    assert results["accidental_external_damage"]["rationale"] == clean, (
        "generated text that does not reject is still shown"
    )
    assert results["valid_driving_licence"]["result"] == "not_met", (
        "the finding itself stays; only the wording is not passed on"
    )
