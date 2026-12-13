"""The claim recommendation: a fixed rule over the stage outcomes, never a rejection.

The contract is docs/adr/ADR-060-recommendation-rules.md (owner, 2026-12-13). Once the
stages have run, `POST /claims/{id}/recommendation` answers with exactly one of
fast_track | standard_review | refer_to_investigation (red line 2), the reasons, each
citing the evidence it rests on, the state of each stage and the reserve (ADR-061).

- An open investigation, or a fraud signal no case cites, refers the claim.
- A stage (coverage, extraction, damage, fraud check) that did not run, was held or is
  out of date never counts as "no problem" (PLAN.md 2.3): the claim gets standard_review
  with a reason naming the stage, never fast_track, and never waits in a fourth value.
- So do an unclear or unmet condition, a fact waiting for a person, a late notice (CN-1),
  a reserve that is missing, provisional (ADR-062) or above an adjuster's Rs 2 lakh.
- fast_track only when all of that is clear.

The rule is deterministic: no model call, the same answer twice, and it runs while the
model is down. The claim's status never moves here.

The damage stage is I5's (`POST /claims/{id}/damage`, ADR-047); these tests read only its
outcome. Tests that need it completed are red until I5 and I7 are both merged.
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi import FastAPI

from app.db import Database
from tests.support import documents, free_text
from tests.support.api import Api
from tests.support.forms import cl_30418_form
from tests.support.fraud import fixture
from tests.support.images import photo
from tests.support.llm import FakeEmbedder, FakeLLM, LLMCall
from tests.support.recommendation import (
    CLAIM,
    codes,
    coverage_reply,
    evidence,
    prepared_claim,
    reasons,
    recommend,
    recommended,
    rerun_held,
    stage_audit_ids,
    submitted_estimate,
)


def _status(api: Api, claim_id: str) -> str:
    response = api.call("adj_a", "GET", f"/claims/{claim_id}")
    assert response.status_code == 200, response.text
    return str(response.json()["status"])


def _stage_reason(body: dict[str, Any], stage: str) -> dict[str, Any]:
    found = [r for r in reasons(body, "stage_not_checked") if r["stage"] == stage]
    assert len(found) == 1, f"one stage_not_checked reason for {stage}: {body['reasons']}"
    return found[0]


# --- fast_track only when everything is clear ---


@pytest.mark.req("RECOMMEND-FAST-TRACK-ONLY-ALL-CLEAR")
def test_fast_track_only_when_every_stage_is_clear(
    api: Api, app: FastAPI, db: Database, fake_llm: FakeLLM
) -> None:
    """Every stage completed and fresh, every condition met, no fact pending, no signal,
    a final reserve within an adjuster's authority, notice in time: fast_track, with one
    reason that cites each stage's result (the assessment, and the audit row of each other
    stage's latest completion) and the reserve. Nothing about the claim moves."""
    prepared = prepared_claim(api, app, fake_llm)
    status_before = _status(api, prepared.claim_id)

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "fast_track", body["reasons"]
    assert body["stages"] == {
        "coverage": "completed",
        "extraction": "completed",
        "damage": "completed",
        "fraud": "completed",
    }
    (reason,) = body["reasons"]
    assert (reason["code"], reason["stage"]) == ("all_checks_clear", "all")
    cited = {item["type"]: item["id"] for item in reason["evidence"]}
    assert len(cited) == len(reason["evidence"]), "each result is cited once"
    assert cited == {
        "coverage_assessment": prepared.assessment_id,
        **stage_audit_ids(db, prepared.claim_id),
        "reserve": body["recommendation_id"],
    }
    assert body["reserve"]["status"] == "final"
    assert body["reserve"]["amount"] == "179000.00"

    stored = api.call("senior", "GET", f"/claims/{prepared.claim_id}/recommendation")
    assert stored.status_code == 200 and stored.json() == body
    assert _status(api, prepared.claim_id) == status_before, "the recommendation moves nothing"
    assert api.payments_of(prepared.claim_id) == [], "nor does it propose a payment"


@pytest.mark.req("RECOMMEND-FAST-TRACK-ONLY-ALL-CLEAR")
def test_a_stage_held_and_then_completed_again_counts_again(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    prepared = prepared_claim(api, app, fake_llm)
    rerun_held(api, app, fake_llm, "coverage")
    assert recommended(api, prepared.claim_id)["recommendation"] == "standard_review"

    fake_llm.respond("coverage", coverage_reply(prepared.email_id, "met"))
    api.assessed(prepared.claim_id)

    assert recommended(api, prepared.claim_id)["recommendation"] == "fast_track"


# --- a stage that is not checked never fast-tracks ---


@pytest.mark.req("RECOMMEND-UNCHECKED-NOT-FAST-TRACK")
@pytest.mark.parametrize(
    ("stage", "omit"),
    [
        ("coverage", {"coverage": None}),
        ("extraction", {"extraction": None}),
        ("damage", {"damage": None}),
        ("fraud", {"fraud_check": False}),
    ],
)
def test_a_stage_that_did_not_run_keeps_the_claim_off_fast_track(
    api: Api, app: FastAPI, fake_llm: FakeLLM, stage: str, omit: dict[str, Any]
) -> None:
    prepared = prepared_claim(api, app, fake_llm, **omit)

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "standard_review", body["reasons"]
    assert codes(body) == {"stage_not_checked"}, body["reasons"]
    assert body["stages"][stage] == "not_run"
    assert _stage_reason(body, stage)["evidence"] == [
        {"type": "stage_state", "id": stage, "state": "not_run"}
    ]


@pytest.mark.req("RECOMMEND-UNCHECKED-NOT-FAST-TRACK")
@pytest.mark.parametrize(
    ("stage", "held"),
    [("coverage", {"coverage": "held"}), ("damage", {"damage": "held"})],
)
def test_a_held_stage_keeps_the_claim_off_fast_track(
    api: Api, app: FastAPI, fake_llm: FakeLLM, stage: str, held: dict[str, Any]
) -> None:
    """A held run (ADR-003, ADR-047) stores no result: it is never "no problem". The
    state comes from the stage's latest completed or held audit row (ADR-060)."""
    prepared = prepared_claim(api, app, fake_llm, **held)

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "standard_review", body["reasons"]
    assert codes(body) == {"stage_not_checked"}, body["reasons"]
    assert body["stages"][stage] == "held"
    assert _stage_reason(body, stage)["evidence"] == [
        {"type": "stage_state", "id": stage, "state": "held"}
    ]


@pytest.mark.req("RECOMMEND-UNCHECKED-NOT-FAST-TRACK")
@pytest.mark.parametrize("stage", ["extraction", "coverage", "damage"])
def test_a_rerun_that_is_held_outweighs_the_earlier_completed_result(
    api: Api, app: FastAPI, fake_llm: FakeLLM, stage: str
) -> None:
    """The earlier result is still stored and readable, but the latest run did not check
    the claim as it is now: held, not completed."""
    prepared = prepared_claim(api, app, fake_llm)
    rerun_held(api, app, fake_llm, stage)

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "standard_review", body["reasons"]
    assert body["stages"][stage] == "held"
    assert _stage_reason(body, stage)["evidence"] == [
        {"type": "stage_state", "id": stage, "state": "held"}
    ]


@pytest.mark.req("RECOMMEND-UNCHECKED-NOT-FAST-TRACK")
def test_a_fraud_check_older_than_the_estimate_is_stale(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """The garage sends its estimate again after the check: the check did not see it."""
    prepared = prepared_claim(api, app, fake_llm)
    submitted_estimate(api, prepared.claim_id, fixture(CLAIM, "estimate.json"))

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "standard_review", body["reasons"]
    assert codes(body) == {"stage_not_checked"}, body["reasons"]
    assert body["stages"]["fraud"] == "stale"
    assert _stage_reason(body, "fraud")["evidence"] == [
        {"type": "stage_state", "id": "fraud", "state": "stale"}
    ]


@pytest.mark.req("RECOMMEND-UNCHECKED-NOT-FAST-TRACK")
def test_a_payee_change_after_the_fraud_check_makes_it_stale(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """The fraud check judges payee changes (ADR-049): a change after it is unchecked."""
    prepared = prepared_claim(api, app, fake_llm)
    assert api.change_payee(prepared.claim_id).status_code == 201

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "standard_review", body["reasons"]
    assert body["stages"]["fraud"] == "stale"


@pytest.mark.req("RECOMMEND-UNCHECKED-NOT-FAST-TRACK")
def test_a_document_after_the_text_stages_makes_them_stale(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """A call transcript arrives after extraction, coverage and the fraud check: all three
    are stale. The damage run looks at photos only, so it stays completed."""
    prepared = prepared_claim(api, app, fake_llm)
    api.uploaded("transcript", "call-0412.txt", free_text.cl_30418_transcript(), documents.TEXT)

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "standard_review", body["reasons"]
    assert codes(body) == {"stage_not_checked"}, body["reasons"]
    assert body["stages"] == {
        "extraction": "stale",
        "coverage": "stale",
        "damage": "completed",
        "fraud": "stale",
    }
    assert _stage_reason(body, "coverage")["evidence"][0]["state"] == "stale"


@pytest.mark.req("RECOMMEND-UNCHECKED-NOT-FAST-TRACK")
def test_a_document_that_arrives_while_a_check_runs_makes_it_stale(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """The transcript lands while the coverage check waits for the model: the check read
    the claim before it arrived, so its result does not cover it."""
    prepared = prepared_claim(api, app, fake_llm, fraud_check=False)

    def transcript_arrives(_call: LLMCall) -> dict[str, Any]:
        api.uploaded("transcript", "call-0412.txt", free_text.cl_30418_transcript(), documents.TEXT)
        return coverage_reply(prepared.email_id, "met")

    fake_llm.respond("coverage", transcript_arrives)
    api.assessed(prepared.claim_id)
    api.fraud_signals(prepared.claim_id)

    body = recommended(api, prepared.claim_id)

    assert body["stages"]["coverage"] == "stale"
    assert body["recommendation"] == "standard_review"


@pytest.mark.req("RECOMMEND-UNCHECKED-NOT-FAST-TRACK")
def test_a_photo_after_the_damage_run_makes_it_stale(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """A photo is a document too: damage, coverage (photos are its evidence) and the fraud
    check (photo reuse) are stale; extraction reads text only and stays completed."""
    prepared = prepared_claim(api, app, fake_llm)
    api.uploaded(
        "photo", "photo_2.jpg", photo(CLAIM, "photo_2.jpg"), documents.JPEG, prepared.claim_id
    )

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "standard_review", body["reasons"]
    assert body["stages"] == {
        "extraction": "completed",
        "coverage": "stale",
        "damage": "stale",
        "fraud": "stale",
    }
    assert _stage_reason(body, "damage")["evidence"][0]["state"] == "stale"


# --- findings that need a person ---


@pytest.mark.req("RECOMMEND-UNCHECKED-NOT-FAST-TRACK")
def test_an_unclear_condition_cites_the_assessment_clause_and_missing_document(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    prepared = prepared_claim(api, app, fake_llm, coverage="unclear")

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "standard_review"
    assert codes(body) == {"coverage_unclear"}, body["reasons"]
    assert evidence(body, "coverage_unclear", "coverage_result") == [
        {
            "type": "coverage_result",
            "id": prepared.assessment_id,
            "condition_code": "valid_driving_licence",
            "clause_code": "EX-3",
        }
    ]
    missing = evidence(body, "coverage_unclear", "missing_document")
    assert {"type": "missing_document", "id": "driving_licence"} in missing


@pytest.mark.req("RECOMMEND-UNCHECKED-NOT-FAST-TRACK")
def test_an_unmet_condition_is_a_finding_for_review_never_a_rejection(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """Every condition not met: still standard_review (red line 2), and the claim's status
    does not move."""
    prepared = prepared_claim(api, app, fake_llm, coverage="not_met")
    status_before = _status(api, prepared.claim_id)

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "standard_review"
    assert codes(body) == {"coverage_not_met"}, body["reasons"]
    cited = evidence(body, "coverage_not_met", "coverage_result")
    assert {(item["condition_code"], item["clause_code"]) for item in cited} == {
        ("accidental_external_damage", "OD-2.1"),
        ("within_policy_period", "DF-2"),
        ("valid_driving_licence", "EX-3"),
    }
    assert all(item["id"] == prepared.assessment_id for item in cited)
    assert _status(api, prepared.claim_id) == status_before


@pytest.mark.req("RECOMMEND-UNCHECKED-NOT-FAST-TRACK")
def test_a_fact_waiting_for_a_person_cites_the_fact(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """Q1's case: the estimate amount read at 0.55 waits for a person (ADR-041)."""
    prepared = prepared_claim(api, app, fake_llm, extraction="unsure")
    pending = {str(f["fact_id"]) for f in prepared.facts if f["review_status"] == "pending"}
    assert [f["field"] for f in prepared.facts if f["review_status"] == "pending"] == [
        "estimate_amount"
    ]

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "standard_review"
    assert codes(body) == {"facts_pending_review"}, body["reasons"]
    assert {item["id"] for item in evidence(body, "facts_pending_review", "fact")} == pending


@pytest.mark.req("RECOMMEND-UNCHECKED-NOT-FAST-TRACK")
def test_a_late_notice_goes_to_a_person_citing_cn_1(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """CN-1: notice more than 7 days after the loss is reviewed by a person. Loss on
    1 December, reported on the 9th: 8 days."""
    prepared = prepared_claim(api, app, fake_llm, form=cl_30418_form(reported_date="2026-12-09"))

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "standard_review"
    assert codes(body) == {"late_notice"}, body["reasons"]
    assert evidence(body, "late_notice", "policy_clause") == [
        {"type": "policy_clause", "id": "CN-1"}
    ]


@pytest.mark.req("RECOMMEND-FAST-TRACK-ONLY-ALL-CLEAR")
def test_notice_on_the_seventh_day_is_in_time(api: Api, app: FastAPI, fake_llm: FakeLLM) -> None:
    prepared = prepared_claim(api, app, fake_llm, form=cl_30418_form(reported_date="2026-12-08"))

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "fast_track", body["reasons"]


# --- the reserve's inputs and limit ---


@pytest.mark.req("RECOMMEND-UNCHECKED-NOT-FAST-TRACK")
@pytest.mark.parametrize(
    ("missing", "setup"),
    [
        ("policy_schedule", {"with_schedule": False}),
        ("estimate", {"with_estimate": False}),
        ("policy_wording", {"wording": False, "coverage": None}),
    ],
)
def test_a_reserve_that_cannot_be_computed_is_a_reason_not_an_error(
    api: Api, app: FastAPI, fake_llm: FakeLLM, missing: str, setup: dict[str, Any]
) -> None:
    prepared = prepared_claim(api, app, fake_llm, **setup)

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "standard_review"
    assert body["reserve"] is None
    assert {"type": "missing_input", "id": missing} in evidence(
        body, "reserve_not_computed", "missing_input"
    )
    claim = api.call("adj_a", "GET", f"/claims/{prepared.claim_id}").json()
    assert claim["reserve"] is None


@pytest.mark.req("RECOMMEND-UNCHECKED-NOT-FAST-TRACK")
def test_a_provisional_reserve_keeps_the_claim_off_fast_track(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """No zero depreciation and no parts catalogue: no line's depreciation is known."""
    prepared = prepared_claim(api, app, fake_llm, schedule={"add_ons": []})

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "standard_review"
    assert codes(body) == {"reserve_provisional"}, body["reasons"]
    assert body["reserve"]["status"] == "provisional"
    assert {item["id"] for item in evidence(body, "reserve_provisional", "estimate_line")} == {
        f"{prepared.estimate_id}:{n}" for n in (1, 2, 3, 4)
    }


@pytest.mark.req("RECOMMEND-FAST-TRACK-ONLY-ALL-CLEAR")
def test_a_reserve_above_an_adjusters_authority_is_not_fast_tracked(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """Rs 2,50,000 of items without a market rate (no inflation judgement): the reserve,
    Rs 2,49,000, is above the adjuster's Rs 2 lakh, so the claim is not fast-tracked."""
    lines = [("front bumper assembly", 150000), ("bonnet repair and paint", 100000)]
    prepared = prepared_claim(api, app, fake_llm, lines=lines)

    body = recommended(api, prepared.claim_id)

    assert body["reserve"]["amount"] == "249000.00"
    assert body["recommendation"] == "standard_review"
    assert codes(body) == {"reserve_above_fast_track_limit"}, body["reasons"]
    cited = evidence(body, "reserve_above_fast_track_limit", "reserve")
    assert cited and cited[0]["id"] == body["recommendation_id"]


# --- fraud refers the claim ---


@pytest.mark.req("RECOMMEND-FRAUD-REFERS")
def test_a_signal_no_case_cites_refers_and_a_case_citing_it_keeps_referring(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """Twice the market rates: an inflated_estimate signal (ADR-049). Uncited, it refers
    the claim; every other reason that applies is listed too (the reserve, Rs 3,59,000, is
    above Rs 2 lakh). Once an investigator opens a case citing it, the case refers the
    claim and the signal counts as dealt with. The recommendation itself moves nothing."""
    doubled = [
        (line["item"], 2 * line["amount"]) for line in fixture(CLAIM, "estimate.json")["items"]
    ]
    prepared = prepared_claim(api, app, fake_llm, lines=doubled)
    signal = next(s for s in prepared.signals if s["code"] == "inflated_estimate")

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "refer_to_investigation", body["reasons"]
    assert codes(body) == {"fraud_signal_open", "reserve_above_fast_track_limit"}
    assert evidence(body, "fraud_signal_open", "fraud_signal") == [
        {"type": "fraud_signal", "id": signal["signal_id"]}
    ]
    assert _status(api, prepared.claim_id) != "investigation", "a signal is not a case"

    opened = api.open_investigation_for(prepared.claim_id, "inflated_estimate", signal["signal_id"])
    assert opened.status_code == 201, opened.text
    case_id = opened.json()["case_id"]

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "refer_to_investigation", body["reasons"]
    assert evidence(body, "investigation_open", "investigation_case") == [
        {"type": "investigation_case", "id": case_id}
    ]
    assert codes(body) == {"investigation_open", "reserve_above_fast_track_limit"}, (
        "a cited signal is dealt with by its case"
    )
    assert _status(api, prepared.claim_id) == "investigation", "set by the case, not here"


@pytest.mark.req("RECOMMEND-FRAUD-REFERS")
def test_a_signal_stays_open_until_a_case_cites_it(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """The garage replaces the inflated estimate with a normal one and the check runs again
    with no signal: the earlier signal still refers the claim until a case cites it
    (ADR-060, owner 2026-12-13). A new estimate cannot make a candidate disappear."""
    doubled = [
        (line["item"], 2 * line["amount"]) for line in fixture(CLAIM, "estimate.json")["items"]
    ]
    prepared = prepared_claim(api, app, fake_llm, lines=doubled)
    signal = next(s for s in prepared.signals if s["code"] == "inflated_estimate")
    submitted_estimate(api, prepared.claim_id, fixture(CLAIM, "estimate.json"))
    assert api.fraud_signals(prepared.claim_id) == []

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "refer_to_investigation", body["reasons"]
    assert codes(body) == {"fraud_signal_open"}, body["reasons"]
    assert evidence(body, "fraud_signal_open", "fraud_signal") == [
        {"type": "fraud_signal", "id": signal["signal_id"]}
    ]


@pytest.mark.req("RECOMMEND-FRAUD-REFERS")
def test_an_open_investigation_refers_even_when_all_else_is_clear(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    prepared = prepared_claim(api, app, fake_llm)
    opened = api.open_investigation(prepared.claim_id)
    assert opened.status_code == 201, opened.text

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "refer_to_investigation"
    assert _status(api, prepared.claim_id) == "investigation"
    assert codes(body) == {"investigation_open"}, body["reasons"]
    assert evidence(body, "investigation_open", "investigation_case") == [
        {"type": "investigation_case", "id": opened.json()["case_id"]}
    ]


# --- deterministic, no model ---


@pytest.mark.req("RECOMMEND-DETERMINISTIC-NO-LLM")
@pytest.mark.parametrize(
    "case",
    [
        {"coverage": "unclear", "extraction": "unsure", "damage": None},  # Q1, no photos run
        {"damage": None, "schedule": {"add_ons": []}},  # provisional reserve
        {"damage": None, "lines": [("rear bumper assembly", 96000), ("tail lamp unit", 48000)]},
        {"damage": None, "with_schedule": False},  # no reserve
    ],
    ids=["q1", "provisional", "fraud-signal", "no-reserve"],
)
def test_the_same_inputs_give_the_same_answer_with_no_model_call(
    api: Api,
    app: FastAPI,
    fake_llm: FakeLLM,
    fake_embedder: FakeEmbedder,
    case: dict[str, Any],
) -> None:
    """Two runs agree, neither reaches the model or the embedder, and the rule still
    answers the same when the model is down. (These cases need no damage stage; the
    fast-track path is held to the same rule by the architecture test.)"""
    prepared = prepared_claim(api, app, fake_llm, **case)
    calls, embedded = len(fake_llm.calls), len(fake_embedder.inputs())

    first = recommended(api, prepared.claim_id)
    second = recommended(api, prepared.claim_id)
    fake_llm.fail_with(RuntimeError("provider unreachable"))
    third = recommended(api, prepared.claim_id)

    assert len(fake_llm.calls) == calls, "the recommendation never calls the model"
    assert len(fake_embedder.inputs()) == embedded

    def same(body: dict[str, Any]) -> dict[str, Any]:
        """The reserve's evidence cites its own run, so that id is left out too."""
        text = json.dumps(body).replace(body["recommendation_id"], "<run>")
        result: dict[str, Any] = json.loads(text)
        return result

    assert same(first) == same(second) == same(third)
    assert first["recommendation_id"] != second["recommendation_id"], "each run is stored"
    latest = api.call("adj_a", "GET", f"/claims/{prepared.claim_id}/recommendation")
    assert latest.status_code == 200 and latest.json() == third


def test_no_recommendation_before_the_first_run(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    response = api.call("adj_a", "GET", f"/claims/{claim_id}/recommendation")
    assert response.status_code == 404
    assert response.json() == {"detail": "recommendation_not_found"}
    unknown = recommend(api, "CL-99999")
    assert unknown.status_code == 404 and unknown.json() == {"detail": "claim_not_found"}
