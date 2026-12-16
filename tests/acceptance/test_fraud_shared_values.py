"""Fraud correlation: bank accounts and phones shared across claims (ADR-145).

Requirement 1 asks the system to detect shared bank accounts and phones across claims, and
Q2 asks which claims share bank accounts. Tokens are keyed and deterministic, so the same
account or phone gives the same token on every claim; the check compares tokens and never
sees a clear value.

Sharing with the same holder is no signal: a claim on the same policy, or by a claimant
with the same licence, is the same person (the ten fixture claims are one holder,
FRAUD-NORMAL-NOT-FLAGGED). The name is not used: anyone can type the same name. An account
shared with one other person's claim is a candidate (`shared_bank_account`); a phone is a
candidate only when two other people give it (`shared_phone`), counted in people
(licences), not claims, because households share phones. Like every signal, it is a candidate
with linked claims, never a verdict: no status change, no case, no hold, no rejection, and
no token or clear value in the reply, the audit or the logs (red lines 1 and 2).
"""

from __future__ import annotations

import re
from typing import Any

import pytest

from app import audit
from app.db import Database
from harness.leak_scan import LeakScanner
from tests.conftest import LogCapture
from tests.support import fraud
from tests.support.api import Api
from tests.support.forms import canary, cl_30418_form
from tests.support.fraud import another_persons_form

# Any token string of the classes the rule compares, or of the claimant's other values.
TOKEN = re.compile(r"tok_(acct|phone|lic|name|pol|ifsc)_[a-z2-7]+")
SHARED_ACCOUNT = "shared_bank_account"
SHARED_PHONE = "shared_phone"
SCANNER = LeakScanner.from_file()


def _filed(api: Api, form: dict[str, Any]) -> str:
    return api.submitted_claim_id(form)


def _by_code(signals: list[dict[str, Any]]) -> dict[str, list[str]]:
    for signal in signals:
        fraud.well_formed(signal)
    return {str(signal["code"]): list(signal["linked_claims"]) for signal in signals}


def _status(api: Api, claim_id: str) -> str:
    response = api.call("adj_a", "GET", f"/claims/{claim_id}")
    assert response.status_code == 200
    return str(response.json()["status"])


@pytest.mark.req("FRAUD-SHARED-ACCOUNT-OR-PHONE")
def test_an_account_on_another_persons_claim_links_both_claims(api: Api) -> None:
    first = _filed(api, cl_30418_form())
    second = _filed(api, another_persons_form(1, account=canary("financial.account", 0)))
    unrelated = _filed(api, another_persons_form(2))

    assert _by_code(api.fraud_signals(first)) == {SHARED_ACCOUNT: [second]}
    assert _by_code(api.fraud_signals(second)) == {SHARED_ACCOUNT: [first]}
    assert api.fraud_signals(unrelated) == []
    # A candidate, not a verdict: the claims' status is what intake left.
    assert _status(api, first) == _status(api, unrelated)


@pytest.mark.req("FRAUD-SHARED-ACCOUNT-OR-PHONE")
def test_a_phone_needs_two_other_people_before_it_is_a_candidate(api: Api) -> None:
    phone = canary("personal.phone")
    first = _filed(api, cl_30418_form())
    second = _filed(api, another_persons_form(1, phone=phone))

    # A household phone: two people are no signal.
    assert api.fraud_signals(first) == []
    assert api.fraud_signals(second) == []

    third = _filed(api, another_persons_form(2, phone=phone))
    assert _by_code(api.fraud_signals(first)) == {SHARED_PHONE: sorted([second, third])}
    assert _by_code(api.fraud_signals(third)) == {SHARED_PHONE: sorted([first, second])}


@pytest.mark.req("FRAUD-SHARED-ACCOUNT-OR-PHONE")
def test_one_other_person_filing_twice_is_one_person_for_the_phone(api: Api) -> None:
    """Two claims of one other person (two cars: two policies, one licence) sharing a
    phone with this claim: one other person, so no shared_phone."""
    phone = canary("personal.phone")
    first = _filed(api, cl_30418_form())
    _filed(api, another_persons_form(1, phone=phone))
    same_person = another_persons_form(2, phone=phone)
    same_person["claimant"] = {
        **same_person["claimant"],
        "licence_number": another_persons_form(1)["claimant"]["licence_number"],
    }
    _filed(api, same_person)

    assert api.fraud_signals(first) == []


@pytest.mark.req("FRAUD-SHARED-ACCOUNT-OR-PHONE")
@pytest.mark.parametrize("same", ["policy", "licence"])
def test_the_same_holder_on_another_claim_is_not_a_candidate(api: Api, same: str) -> None:
    """A claim that shares the account and phone with a claim of the same policy or the same
    licence: the same person (a second incident, two cars, a name spelled another way)."""
    first = _filed(api, cl_30418_form())
    other = another_persons_form(
        1, account=canary("financial.account", 0), phone=canary("personal.phone")
    )
    if same == "policy":
        other["policy_number"] = canary("policy.number")
        other["incident_date"] = "2026-11-20"
        other["reported_date"] = "2026-11-21"
    else:
        other["claimant"]["licence_number"] = canary("personal.licence")
    second = _filed(api, other)

    assert api.fraud_signals(first) == []
    assert api.fraud_signals(second) == []


@pytest.mark.req("FRAUD-SHARED-ACCOUNT-OR-PHONE")
def test_the_same_name_does_not_make_the_same_person(api: Api) -> None:
    """A ring that writes the claimant's name on its own policy and licence still shares
    the account: the name is declared, not checked (W211), so it does not hide the link."""
    first = _filed(api, cl_30418_form())
    other = another_persons_form(1, account=canary("financial.account", 0))
    other["claimant"]["name"] = canary("personal.name")
    second = _filed(api, other)

    assert _by_code(api.fraud_signals(first)) == {SHARED_ACCOUNT: [second]}


@pytest.mark.req("FRAUD-SHARED-ACCOUNT-OR-PHONE")
def test_the_signal_carries_no_token_or_clear_value(
    api: Api, db: Database, log_capture: LogCapture
) -> None:
    phone = canary("personal.phone")
    account = canary("financial.account", 0)
    first = _filed(api, cl_30418_form())
    _filed(api, another_persons_form(1, account=account, phone=phone))
    _filed(api, another_persons_form(2, phone=phone))
    since_response = len(api.responses)
    with db.session() as session:
        since_audit = audit.head_seq(session)
    log_capture.records.clear()

    signals = api.fraud_signals(first)

    assert {signal["code"] for signal in signals} == {SHARED_ACCOUNT, SHARED_PHONE}
    for signal in signals:
        assert set(signal) == {"signal_id", "code", "linked_claims"}
    texts = [
        *api.responses[since_response:],
        *log_capture.texts(),
        *[("audit", repr(vars(event))) for event in audit.events(db) if event.id > since_audit],
    ]
    assert {where for where, _text in texts} >= {"audit"}, "the check wrote audit rows"
    assert log_capture.records, "the check wrote log events"
    for where, text in texts:
        assert TOKEN.search(text) is None, f"a token string reached {where}"
    assert SCANNER.scan_many(texts) == [], "a clear value reached the reply, logs or audit"
