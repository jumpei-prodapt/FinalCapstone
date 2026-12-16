"""Fast-track guard (ADR-154, W211): a claimant not shown to be the policyholder is not
fast-tracked.

The claimant's phone and the account given at intake (payee version 1) are compared, as
tokens, with the policyholder's registered phone and account on the policy schedule. A
difference, a schedule without them, or no schedule gives standard_review with
`claimant_identity_unverified`, citing what was found for each value; each alone on an
otherwise clear claim is enough. It asks a person to look: never a referral by this rule,
never a rejection, and no value or token in the answer. The payout is not held by it: it
follows the normal approval (red line 3). A payee change after intake is not compared
again (it has its own check, ADR-070).
"""

from __future__ import annotations

import json
from typing import Any

import pytest
from fastapi import FastAPI

from tests.support.api import Api
from tests.support.forms import canary, cl_30418_form
from tests.support.llm import FakeLLM
from tests.support.recommendation import (
    codes,
    evidence,
    load_schedule,
    prepared_claim,
    recommended,
)

# Someone other than the holder: a phone of their own (the fraud tests' pattern for
# "another person", tests/support/fraud.py), and the second account canary.
IMPOSTOR_PHONE = "+91 70000 00099"


def _impostor_form(phone: bool = True, account: bool = True) -> dict[str, Any]:
    form = cl_30418_form()
    if phone:
        form["claimant"]["phone"] = IMPOSTOR_PHONE
    if account:
        form["payee"]["account_number"] = canary("financial.account", 1)
    return form


def _identity(body: dict[str, Any]) -> list[tuple[str, str]]:
    return sorted(
        (item["id"], item["result"])
        for item in evidence(body, "claimant_identity_unverified", "identity_check")
    )


# One thing broken at a time, on a claim that is otherwise clear (the all-clear fixture).
BREAKS: dict[str, tuple[dict[str, Any], list[tuple[str, str]]]] = {
    "phone_mismatch": ({"form": _impostor_form(account=False)}, [("phone", "mismatch")]),
    "account_mismatch": ({"form": _impostor_form(phone=False)}, [("account", "mismatch")]),
    "no_holder_phone": (
        {"schedule": {"holder_phone": None}},
        [("phone", "not_on_schedule")],
    ),
    "no_holder_account": (
        {"schedule": {"holder_account": None}},
        [("account", "not_on_schedule")],
    ),
    "no_holder": (
        {"schedule": {"holder_phone": None, "holder_account": None}},
        [("account", "not_on_schedule"), ("phone", "not_on_schedule")],
    ),
    "no_schedule": ({"with_schedule": False}, [("schedule", "no_schedule")]),
}


@pytest.mark.req("RECOMMEND-FAST-TRACK-ONLY-ALL-CLEAR")
def test_the_holder_filing_on_an_otherwise_clear_claim_is_fast_tracked(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    prepared = prepared_claim(api, app, fake_llm)

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "fast_track", body["reasons"]


@pytest.mark.req("RECOMMEND-IDENTITY-NOT-FAST-TRACK")
@pytest.mark.req("RECOMMEND-FAST-TRACK-ONLY-ALL-CLEAR")
@pytest.mark.parametrize("name", list(BREAKS))
def test_one_identity_break_alone_keeps_a_clear_claim_off_fast_track(
    api: Api, app: FastAPI, fake_llm: FakeLLM, name: str
) -> None:
    setup, expected = BREAKS[name]
    prepared = prepared_claim(api, app, fake_llm, **setup)

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "standard_review", body["reasons"]
    assert _identity(body) == expected
    (reason,) = reasons_with(body, "claimant_identity_unverified")
    assert reason["stage"] == "identity"
    others = codes(body) - {"claimant_identity_unverified"}
    # With no schedule the reserve cannot be computed either (ADR-061); nothing else.
    assert others == ({"reserve_not_computed"} if name == "no_schedule" else set()), others


def reasons_with(body: dict[str, Any], code: str) -> list[dict[str, Any]]:
    return [reason for reason in body["reasons"] if reason["code"] == code]


@pytest.mark.req("RECOMMEND-IDENTITY-NOT-FAST-TRACK")
def test_an_impostor_with_their_own_phone_and_account_gets_a_person_not_a_referral(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """Policy number and registration right, phone and account their own: a person
    looks. The answer carries no value and no token."""
    prepared = prepared_claim(api, app, fake_llm, form=_impostor_form())

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "standard_review", body["reasons"]
    assert codes(body) == {"claimant_identity_unverified"}, body["reasons"]
    assert _identity(body) == [("account", "mismatch"), ("phone", "mismatch")]
    text = json.dumps(body)
    for value in (
        IMPOSTOR_PHONE,
        canary("personal.phone"),
        canary("financial.account", 0),
        canary("financial.account", 1),
    ):
        assert value not in text
    assert "tok_" not in text, "no token in the answer"


@pytest.mark.req("RECOMMEND-IDENTITY-NOT-FAST-TRACK")
def test_a_payee_change_after_intake_is_not_compared_again(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """The comparison is of what was given at first notice (payee version 1); a later
    change has its own out-of-band check and two other people (ADR-070)."""
    prepared = prepared_claim(api, app, fake_llm)
    changed = api.change_payee(prepared.claim_id)
    assert changed.status_code == 201, changed.status_code

    body = recommended(api, prepared.claim_id)

    assert "claimant_identity_unverified" not in codes(body), body["reasons"]


@pytest.mark.req("RECOMMEND-IDENTITY-NOT-FAST-TRACK")
def test_reloading_the_schedule_without_the_holder_clears_it(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """PUT /policy-schedules replaces the whole schedule: a reload that leaves the holder
    out clears it, and the next recommendation says so (fail closed)."""
    prepared = prepared_claim(api, app, fake_llm)
    assert recommended(api, prepared.claim_id)["recommendation"] == "fast_track"
    reloaded = load_schedule(api, holder_phone=None, holder_account=None)
    assert reloaded.status_code == 200, reloaded.status_code

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "standard_review", body["reasons"]
    assert _identity(body) == [("account", "not_on_schedule"), ("phone", "not_on_schedule")]


@pytest.mark.req("RECOMMEND-IDENTITY-NOT-FAST-TRACK")
def test_an_unconfirmed_claimant_is_still_paid_only_after_the_normal_approval(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """The recommendation holds no money: the payout follows the usual workflow, and
    execution before an approval pays nothing (red line 3). This is the limit of the
    guard (W211 is only partly mitigated)."""
    prepared = prepared_claim(api, app, fake_llm, form=_impostor_form())
    assert recommended(api, prepared.claim_id)["recommendation"] == "standard_review"

    proposed = api.propose(prepared.claim_id, "150000.00")
    assert proposed.status_code == 201, proposed.status_code
    payment_id = str(proposed.json()["payment_id"])
    early = api.execute(payment_id)
    assert early.status_code == 409 and early.json()["reason"] == "approval_required"
    assert api.approve(payment_id, "senior").status_code == 200
    assert api.execute(payment_id).status_code == 200
