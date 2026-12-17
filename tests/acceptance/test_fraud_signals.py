"""Fraud correlation: three scenarios, the normal cases, and the path to a payment hold.

The contract is docs/adr/ADR-049-fraud-signals.md. The checks are deterministic and need
no LLM (PLAN.md 2.2, 2.3): photo reuse by perceptual hash (ADR-035), an estimate far above
the market rates for its items, and a payee change while an approved payment waits for
settlement. `POST /claims/{id}/fraud-check` returns the signals of the claim as it is now.

A signal is a candidate for investigation with a reason (a fixed code and the claims it
connects to), never a verdict: it changes no claim status, opens no case and rejects
nothing (red line 2). An investigator decides to open a case, citing the signal; the open
case then holds payment at execution (T03, ADR-009).

Normal claims that look like the scenarios on the surface must raise nothing: the same
claim filed twice, claims at the same garage, a flood claim, claims sharing the (synthetic)
claimant's account and phone, and a payee change before any payment. The ground truth
(labels/gt_fraud.json) says what to expect; the system must not read it (ADR-024), so the
evaluation table is filled with the opposite labels while the checks run.
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy.orm import Session

from app.db import Database
from tests.support import fraud
from tests.support.api import Api
from tests.support.fraud import GROUND_TRUTH, SCENARIO_CODE, codes, file_all, file_claim

REJECT_WORDS = ("reject", "deny", "denied", "declin", "repudiat", "refus")


def _settle_then_change_payee(api: Api, claim_id: str, amount: str) -> str:
    """CL-30877's story: a payout proposed and approved, then, before it is executed, the
    payee's account is changed (the fixture's payee_change.json). Returns the payment id."""
    proposed = api.propose(claim_id, amount)
    assert proposed.status_code == 201, proposed.text
    payment_id = str(proposed.json()["payment_id"])
    assert api.approve(payment_id, "senior").status_code == 200
    changed = api.call(
        "adj_a",
        "POST",
        f"/claims/{claim_id}/payee",
        json=fraud.fixture("CL-30877", "payee_change.json"),
    )
    assert changed.status_code == 201, changed.text
    return payment_id


def _claim(api: Api, claim_id: str) -> dict[str, Any]:
    response = api.call("adj_a", "GET", f"/claims/{claim_id}")
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


def _assert_not_a_verdict(api: Api, claim_id: str, status_before: str) -> None:
    """Red line 2: the check changed nothing about the claim, and no wording rejects it."""
    claim = _claim(api, claim_id)
    assert claim["status"] == status_before, "a fraud signal never changes the claim status"
    assert claim["status"] != "investigation", "only an investigator opens a case"
    assert not any(word in str(claim["status"]).lower() for word in REJECT_WORDS)


def _plant_opposite_labels(db: Database, ids: dict[str, str]) -> None:
    """The evaluation table (ADR-024) with every label inverted: a system that read it would
    flag the normal claims and miss the fraud."""
    from app.models import EvalBase, EvalClaimLabel

    EvalBase.metadata.create_all(db.engine)
    with Session(db.engine) as session, session.begin():
        for claim, claim_id in sorted(ids.items()):
            if claim == "CL-30431":
                continue  # the resubmission landed on CL-30418's claim
            truth = GROUND_TRUTH[claim]
            session.merge(
                EvalClaimLabel(
                    claim_id=claim_id,
                    gt_fraud=not truth["gt_fraud"],
                    gt_coverage=None,
                    fraud_scenario=None if truth["gt_fraud"] else "photo_reuse",
                    label_source="test_inverted",
                )
            )


# --- the three scenarios ---


@pytest.mark.req("FRAUD-PHOTO-REUSE")
def test_a_photo_from_another_claim_is_a_candidate_linked_to_that_claim(api: Api) -> None:
    first = file_claim(api, "CL-30418")
    assert api.load_repair_rates().status_code in (200, 201)
    reused = file_claim(api, "CL-30502")
    status_before = _claim(api, reused)["status"]

    signals = api.fraud_signals(reused)

    assert codes(signals) == {"photo_reuse"}, signals
    [signal] = signals
    fraud.well_formed(signal)
    assert signal["linked_claims"] == [first]
    _assert_not_a_verdict(api, reused, status_before)
    assert api.fraud_signals(first) == [], "the earlier claim is not itself the candidate"


@pytest.mark.req("FRAUD-INFLATED-ESTIMATE")
def test_estimates_far_above_market_rates_are_candidates_linked_by_garage(api: Api) -> None:
    assert api.load_repair_rates().status_code in (200, 201)
    normal = file_claim(api, "CL-30418")  # GAR-001, at market rates
    inflated = {claim: file_claim(api, claim) for claim in ("CL-30611", "CL-30612", "CL-30613")}

    for claim, claim_id in inflated.items():
        status_before = _claim(api, claim_id)["status"]
        signals = api.fraud_signals(claim_id)
        assert codes(signals) == {"inflated_estimate"}, f"{claim}: {signals}"
        [signal] = signals
        fraud.well_formed(signal)
        others = sorted(set(inflated.values()) - {claim_id})
        assert sorted(signal["linked_claims"]) == others, (
            f"{claim}: linked to the other inflated estimates of the same garage"
        )
        _assert_not_a_verdict(api, claim_id, status_before)
    assert api.fraud_signals(normal) == []


@pytest.mark.req("FRAUD-PAYEE-CHANGE-BEFORE-SETTLEMENT")
def test_a_payee_change_while_an_approved_payout_waits_is_a_candidate(api: Api) -> None:
    claim_id = file_claim(api, "CL-30877")
    payment_id = _settle_then_change_payee(api, claim_id, "182000.00")
    status_before = _claim(api, claim_id)["status"]

    signals = api.fraud_signals(claim_id)

    assert codes(signals) == {"payee_change_before_settlement"}, signals
    [signal] = signals
    fraud.well_formed(signal)
    assert signal["linked_claims"] == []
    _assert_not_a_verdict(api, claim_id, status_before)
    # The change itself already voided the approval (T06): nothing is paid meanwhile.
    assert api.payment(payment_id)["status"] != "paid"


# --- normal cases look like the scenarios and raise nothing ---


@pytest.mark.req("FRAUD-NORMAL-NOT-FLAGGED")
def test_a_payee_change_before_any_payout_is_not_a_candidate(api: Api) -> None:
    claim_id = file_claim(api, "CL-30702")
    changed = api.change_payee(claim_id)
    assert changed.status_code == 201, changed.text

    assert api.fraud_signals(claim_id) == []


@pytest.mark.req("FRAUD-NORMAL-NOT-FLAGGED")
def test_the_fixture_set_matches_the_ground_truth_without_reading_it(
    api: Api, db: Database
) -> None:
    """All ten claims, with the evaluation labels planted upside down. Each fraud claim
    raises exactly its scenario's code; every normal claim raises nothing: the claim filed
    twice (CL-30431 lands on CL-30418), the same garage as normal claims (GAR-001) and as
    fraud claims (GAR-002), the flood claim (CL-30704), and the shared account and phone."""
    ids = file_all(api)
    _settle_then_change_payee(api, ids["CL-30877"], "182000.00")
    _plant_opposite_labels(db, ids)
    assert ids["CL-30431"] == ids["CL-30418"], "a resubmitted form is the same claim"

    found = {}
    for claim in sorted(set(fraud.CLAIMS) - {"CL-30431"}):
        signals = api.fraud_signals(ids[claim])
        for signal in signals:
            fraud.well_formed(signal)
        found[claim] = codes(signals)

    expected = {
        claim: {SCENARIO_CODE[str(GROUND_TRUTH[claim]["scenario"])]}
        if GROUND_TRUTH[claim]["gt_fraud"]
        else set()
        for claim in found
    }
    assert found == expected


# --- from a signal to a payment hold, by a person ---


@pytest.mark.req("FRAUD-SIGNAL-TO-HOLD")
def test_an_investigator_opens_a_case_from_a_signal_and_the_payout_is_held(api: Api) -> None:
    file_claim(api, "CL-30418")
    assert api.load_repair_rates().status_code in (200, 201)
    claim_id = file_claim(api, "CL-30502")
    proposed = api.propose(claim_id, "177000.00")
    assert proposed.status_code == 201, proposed.text
    payment_id = str(proposed.json()["payment_id"])
    assert api.approve(payment_id, "senior").status_code == 200
    [signal] = api.fraud_signals(claim_id)

    # The signal alone opens no case and changes no status: it is a candidate. (Since
    # ADR-155 it holds the execution on its own too; the case below holds it first.)
    assert _claim(api, claim_id)["status"] != "investigation"
    assert api.payment(payment_id)["status"] == "approved"

    # An adjuster cannot open a case; the investigator can, citing the signal.
    by_adjuster = api.call(
        "adj_a",
        "POST",
        f"/claims/{claim_id}/investigations",
        json={"reason_code": signal["code"], "signal_id": signal["signal_id"]},
    )
    assert by_adjuster.status_code == 403
    opened = api.open_investigation_for(claim_id, signal["code"], signal["signal_id"])
    assert opened.status_code == 201, opened.text
    assert opened.json()["signal_id"] == signal["signal_id"]

    executed = api.execute(payment_id)
    assert executed.status_code == 409
    assert executed.json()["status"] == "held"
    assert executed.json()["reason"] == "open_investigation"


@pytest.mark.req("FRAUD-SIGNAL-TO-HOLD")
def test_a_case_cannot_cite_a_signal_of_another_claim(api: Api) -> None:
    first = file_claim(api, "CL-30418")
    assert api.load_repair_rates().status_code in (200, 201)
    reused = file_claim(api, "CL-30502")
    [signal] = api.fraud_signals(reused)

    response = api.open_investigation_for(first, signal["code"], signal["signal_id"])

    assert response.status_code == 404
    assert response.json() == {"detail": "signal_not_found"}
    assert _claim(api, first)["status"] != "investigation"


@pytest.mark.req("FRAUD-SIGNAL-TO-HOLD")
def test_the_payee_change_code_can_open_a_case(api: Api) -> None:
    """The investigation reasons include the new scenario code, so a case can cite it."""
    claim_id = file_claim(api, "CL-30877")
    payment_id = _settle_then_change_payee(api, claim_id, "182000.00")
    [signal] = api.fraud_signals(claim_id)

    opened = api.open_investigation_for(claim_id, signal["code"], signal["signal_id"])

    assert opened.status_code == 201, opened.text
    assert opened.json()["signal_id"] == signal["signal_id"]
    assert api.payment(payment_id)["status"] != "paid"
