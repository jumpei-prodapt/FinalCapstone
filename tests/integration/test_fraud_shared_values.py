"""The shared-value rule of ADR-145 with the payee workflow, the recommendation and the
demo's claims. The contract is tests/acceptance/test_fraud_shared_values.py."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI

from tests.support import fraud, payee
from tests.support.api import Api
from tests.support.forms import canary, cl_30418_form, new_payee
from tests.support.fraud import another_persons_form
from tests.support.llm import FakeLLM
from tests.support.recommendation import prepared_claim, reasons, recommended


def _codes(api: Api, claim_id: str) -> dict[str, list[str]]:
    return {str(s["code"]): list(s["linked_claims"]) for s in api.fraud_signals(claim_id)}


def test_a_requested_change_to_another_persons_account_is_a_candidate(api: Api) -> None:
    """A change request that would redirect the payout to an account another person's claim
    names: the request alone (pending verification) links the claims."""
    victim = api.submitted_claim_id(cl_30418_form())
    other = api.submitted_claim_id(another_persons_form(1, account=canary("financial.account", 1)))
    payee.requested(api, victim, new_payee())

    assert _codes(api, victim) == {"shared_bank_account": [other]}
    assert _codes(api, other) == {"shared_bank_account": [victim]}


def test_a_refused_change_to_another_persons_account_is_not(api: Api) -> None:
    """The out-of-band check failed, so the change never took effect: no signal on the
    claim it tried to redirect (ADR-145, payee versions)."""
    victim = api.submitted_claim_id(cl_30418_form())
    api.submitted_claim_id(another_persons_form(1, account=canary("financial.account", 1)))
    version = int(payee.requested(api, victim, new_payee())["payee_version"])
    failed = payee.verify(api, victim, version, outcome="not_confirmed")
    assert failed.status_code == 200, failed.text
    assert payee.version_status(api, victim, version) == "verification_failed"

    assert api.fraud_signals(victim) == []


def test_a_shared_account_signal_refers_the_claim_to_investigation(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """It feeds the recommendation like any signal: refer_to_investigation, citing it."""
    claim_id = prepared_claim(api, app, fake_llm).claim_id
    api.submitted_claim_id(another_persons_form(1, account=canary("financial.account", 0)))
    [signal] = api.fraud_signals(claim_id)

    body = recommended(api, claim_id)

    assert body["recommendation"] == "refer_to_investigation"
    [reason] = reasons(body, "fraud_signal_open")
    assert {"type": "fraud_signal", "id": signal["signal_id"]} in reason["evidence"]


def test_the_demo_claims_raise_no_shared_value_signal(api: Api) -> None:
    """The ten fixture claims (the demo seed's) are one holder: the rule adds nothing."""
    ids = fraud.file_all(api)
    found: dict[str, Any] = {}
    for claim, claim_id in sorted(ids.items()):
        found[claim] = fraud.codes(api.fraud_signals(claim_id)) & fraud.SHARED_CODES
    assert found == {claim: set() for claim in ids}
