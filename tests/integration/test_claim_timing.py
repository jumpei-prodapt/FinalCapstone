"""ADR-123 option 4: the claim view shows the days from the incident to the report and the
age of the policy at the incident, for the adjuster's context only. Neither is a fraud
signal and neither changes the recommendation beyond the late notice of CN-1 that was
already there (ADR-060)."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI

from app.db import Database
from tests.support.api import Api
from tests.support.copilot import link_party, sign_in_others
from tests.support.forms import cl_30418_form
from tests.support.llm import FakeLLM
from tests.support.recommendation import (
    CONTRACT,
    codes,
    loaded_schedule,
    prepared_claim,
    recommended,
)


def _claim(api: Api, claim_id: str, user: str = "adj_a") -> dict[str, Any]:
    response = api.call(user, "GET", f"/claims/{claim_id}")
    assert response.status_code == 200, f"GET /claims/{{id}} -> {response.status_code}"
    body: dict[str, Any] = response.json()
    return body


def test_the_claim_shows_the_days_to_report_without_a_schedule(api: Api) -> None:
    claim_id = api.submitted_claim_id(cl_30418_form(reported_date="2026-12-09"))

    body = _claim(api, claim_id)

    assert body["days_to_report"] == 8
    assert body["policy_age_days"] is None, "no schedule of the policy is loaded"


def test_the_policy_age_counts_from_the_period_that_holds_the_incident(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    loaded_schedule(api)

    body = _claim(api, claim_id)

    assert CONTRACT["period_from"] == "2026-04-01", "the fixture contract this test counts from"
    assert body["days_to_report"] == 1
    assert body["policy_age_days"] == 244  # 1 April to 1 December 2026


def test_a_schedule_that_does_not_hold_the_incident_gives_no_age(api: Api) -> None:
    claim_id = api.submitted_claim_id()
    loaded_schedule(api, period_from="2026-12-05", period_to="2027-12-04")

    assert _claim(api, claim_id)["policy_age_days"] is None


def test_a_late_report_on_a_young_policy_is_no_fraud_signal(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """The ADR-123 candidate (reported more than 14 days late on a policy under 31 days
    old) is shown, not acted on: the claim goes to a person for the late notice alone."""
    prepared = prepared_claim(
        api,
        app,
        fake_llm,
        form=cl_30418_form(reported_date="2026-12-20"),
        schedule={"period_from": "2026-11-25", "period_to": "2027-11-24"},
    )

    shown = _claim(api, prepared.claim_id)
    assert (shown["days_to_report"], shown["policy_age_days"]) == (19, 6)
    assert prepared.signals == [], "no fraud signal for timing"

    body = recommended(api, prepared.claim_id)
    assert body["recommendation"] == "standard_review"
    assert codes(body) == {"late_notice"}, body["reasons"]


@pytest.mark.parametrize("party", ["garage", "claimant"])
def test_the_party_view_carries_no_timing_fields(api: Api, db: Database, party: str) -> None:
    claim_id = api.submitted_claim_id()
    loaded_schedule(api)
    sign_in_others(api, db)
    link_party(api, claim_id, party)

    body = _claim(api, claim_id, party)

    assert "status" in body and "estimate_amount" not in body, "the party view"
    assert "days_to_report" not in body and "policy_age_days" not in body
