"""Rules from docs/business-rules.md that had no direct test (the rows marked "filled").

Each refusal is paired with the legitimate path, so "refuse everything" cannot pass.
"""

from __future__ import annotations

import json
from decimal import Decimal

import pytest
from sqlalchemy import update

from app import audit, payments, users
from app.db import Database
from app.domain import (
    APPROVER_ROLES,
    PAYEE_APPROVAL_ROLES,
    PAYEE_CHANGE_ROLES,
    PAYMENT_REQUESTER_ROLES,
    Role,
    can_approve,
)
from app.models import InvestigationCase
from tests.support import documents, free_text
from tests.support.api import Api
from tests.support.forms import new_payee
from tests.support.fraud import file_claim
from tests.support.llm import FakeLLM


def _denials(db: Database, actor: str, action: str) -> list[str]:
    return [
        e.reason or ""
        for e in audit.events(db)
        if e.outcome == "denied" and e.actor == actor and e.action == action
    ]


# --- P1: authority limit by role, exactly at the limit and one paisa over ---

LIMITS = [
    ("adjuster", "200000.00", "200000.01"),
    ("senior_adjuster", "500000.00", "500000.01"),
    ("claims_manager", "2500000.00", "2500000.01"),
]


@pytest.mark.parametrize(("role", "at_limit", "over"), LIMITS)
def test_an_approver_approves_up_to_the_limit_and_not_one_paisa_over(
    api: Api, db: Database, role: str, at_limit: str, over: str
) -> None:
    approver = f"{role}_x"
    api.tokens[approver] = users.create_user(db, approver, role)
    claim_id = api.submitted_claim_id()
    # The requester is a claims manager, so the approver is never the requester. The limit
    # applies to the claim's committed total (ADR-166), so the at-limit payment is approved
    # first, and a second payment then takes the total one paisa over.
    at_id = api.propose(claim_id, at_limit, user="manager").json()["payment_id"]
    assert api.approve(at_id, approver).status_code == 200
    assert api.payment(at_id)["status"] == "approved"

    one_paisa = Decimal(over) - Decimal(at_limit)
    over_id = api.propose(claim_id, str(one_paisa), user="manager").json()["payment_id"]
    refused = api.approve(over_id, approver)
    assert refused.status_code == 403
    assert refused.json()["detail"] == "authority_limit"
    assert api.payment(over_id)["status"] == "proposed"
    assert "authority_limit" in _denials(db, approver, "payment.approve")


def test_the_committee_approves_above_every_other_limit(api: Api, db: Database) -> None:
    api.tokens["committee"] = users.create_user(db, "committee", "committee")
    claim_id = api.submitted_claim_id()
    payment_id = api.propose(claim_id, "2500000.01", user="manager").json()["payment_id"]
    assert api.payment(payment_id)["required_approver_role"] == "committee"
    assert api.approve(payment_id, "manager").status_code == 403  # the requester, and over
    assert api.approve(payment_id, "committee").status_code == 200
    assert api.execute(payment_id).status_code == 200
    assert len(payments.ledger_entries(db, claim_id)) == 1


@pytest.mark.parametrize(
    ("role", "amount", "allowed"),
    [
        (Role.ADJUSTER, "200000.00", True),
        (Role.ADJUSTER, "200000.01", False),
        (Role.SENIOR_ADJUSTER, "500000.00", True),
        (Role.SENIOR_ADJUSTER, "500000.01", False),
        (Role.CLAIMS_MANAGER, "2500000.00", True),
        (Role.CLAIMS_MANAGER, "2500000.01", False),
        (Role.COMMITTEE, "99999999999.99", True),
        (Role.INJURY_HANDLER, "0.01", False),  # requests payouts, never approves them
        (Role.SETTLEMENT_SERVICE, "0.01", False),
        (Role.INVESTIGATOR, "0.01", False),
    ],
)
def test_can_approve_at_each_boundary(role: Role, amount: str, allowed: bool) -> None:
    assert can_approve(role, Decimal(amount)) is allowed


# --- P4: the hold lasts while the case is open, and only while it is open ---


def test_a_held_payment_is_paid_once_the_case_is_closed(api: Api, db: Database) -> None:
    claim_id, payment_id = api.approved_payment()
    assert api.open_investigation(claim_id).status_code == 201
    held = api.execute(payment_id)
    assert (held.status_code, held.json()["status"]) == (409, "held")
    assert payments.ledger_entries(db, claim_id) == []

    # No route closes a case (W71): closed in the database, as the protected tests do.
    with db.session() as session:
        session.execute(
            update(InvestigationCase)
            .where(InvestigationCase.claim_id == claim_id)
            .values(status="closed")
        )

    paid = api.execute(payment_id)
    assert (paid.status_code, paid.json()["status"]) == (200, "paid")
    assert len(payments.ledger_entries(db, claim_id)) == 1


def test_a_case_opened_again_holds_again(api: Api, db: Database) -> None:
    claim_id, payment_id = api.approved_payment()
    assert api.open_investigation(claim_id).status_code == 201
    with db.session() as session:
        session.execute(update(InvestigationCase).values(status="closed"))
    assert api.open_investigation(claim_id).status_code == 201
    held = api.execute(payment_id)
    assert (held.status_code, held.json()["reason"]) == (409, "open_investigation")
    assert payments.ledger_entries(db, claim_id) == []


# --- A1: role x action on every step that moves money or the payee ---

ROLE_USERS = {
    Role.INTAKE_AGENT: "intake",
    Role.ADJUSTER: "adj_b",
    Role.SENIOR_ADJUSTER: "senior_b",
    Role.CLAIMS_MANAGER: "manager",
    Role.COMMITTEE: "committee",
    Role.INJURY_HANDLER: "injury",
    Role.INVESTIGATOR: "investigator",
    Role.SETTLEMENT_SERVICE: "settlement",
}
# Action -> (the roles that may take it, the audit action a role refusal is written as).
ACTIONS = {
    "propose": (PAYMENT_REQUESTER_ROLES, "payment.request"),
    "approve": (APPROVER_ROLES, "payment.approve"),
    "execute": (frozenset({Role.SETTLEMENT_SERVICE}), "payment.execute"),
    "payee_request": (PAYEE_CHANGE_ROLES, "payee.change"),
    "payee_verify": (PAYEE_CHANGE_ROLES, "payee.verify"),
    "payee_approve": (PAYEE_APPROVAL_ROLES, "payee.approve"),
    "payee_decline": (PAYEE_APPROVAL_ROLES, "payee.decline"),
    "investigation_open": (frozenset({Role.INVESTIGATOR}), "investigation.open"),
}


def _attempt(api: Api, user: str, action: str, claim_id: str, payment_id: str) -> int:
    paths = {
        "propose": ("POST", f"/claims/{claim_id}/payments"),
        "approve": ("POST", f"/payments/{payment_id}/approve"),
        "execute": ("POST", f"/payments/{payment_id}/execute"),
        "payee_request": ("POST", f"/claims/{claim_id}/payee"),
        "payee_verify": ("POST", f"/claims/{claim_id}/payee/2/verification"),
        "payee_approve": ("POST", f"/claims/{claim_id}/payee/2/approve"),
        "payee_decline": ("POST", f"/claims/{claim_id}/payee/2/decline"),
        "investigation_open": ("POST", f"/claims/{claim_id}/investigations"),
    }
    bodies = {
        "propose": {"amount": "1000.00", "reason": "Towing", "policy_clause": "OD-2.1"},
        "approve": {"note": "checked"},
        "payee_request": None,  # filled below
        "payee_verify": {"channel": "phone_on_file", "outcome": "not_confirmed"},
        "payee_approve": {},
        "payee_decline": {},
        "investigation_open": {"reason_code": "photo_reuse"},
    }
    method, path = paths[action]
    body = bodies.get(action)
    if action == "payee_request":
        body = new_payee()
    key = f"matrix-{user}-{action}" if action == "propose" else None
    return api.call(user, method, path, json=body, idempotency_key=key).status_code


@pytest.mark.parametrize("action", sorted(ACTIONS))
def test_each_role_takes_only_the_steps_its_role_allows_and_refusals_are_audited(
    api: Api, db: Database, action: str
) -> None:
    for name, role in (("committee", "committee"), ("injury", "injury_handler")):
        api.tokens[name] = users.create_user(db, name, role)
    claim_id = api.submitted_claim_id()
    payment_id = api.propose(claim_id, "1000.00", user="adj_a").json()["payment_id"]
    # A version 2 requested by adj_a, so every role has a payee step to attempt.
    assert api.change_payee(claim_id, user="adj_a").status_code == 201
    allowed, audited_as = ACTIONS[action]

    for role, user in ROLE_USERS.items():
        role_denials = _denials(db, user, audited_as).count("role")
        status = _attempt(api, user, action, claim_id, payment_id)
        if role in allowed:
            # It may still be refused for the payment's state; never for its role.
            assert _denials(db, user, audited_as).count("role") == role_denials, (
                f"{role.value} may {action} but was refused for its role"
            )
        else:
            assert status == 403, f"{role.value} must not {action}: got {status}"
            assert "role" in _denials(db, user, audited_as), (
                f"{role.value} refused {action} without an audit row"
            )
    assert audit.verify_chain(db)


# --- X1: the 0.8 review threshold, at the boundary ---


def test_a_field_just_below_0_8_goes_to_a_person_and_one_at_0_8_does_not(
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
                {"field": "estimate_amount", "value": "60500.00", "confidence": 0.79, "page": 1},
                {"field": "incident_date", "value": "2026-12-01", "confidence": 0.8, "page": 1},
            ]
        },
    )
    api.extracted(claim_id)

    facts = {
        f["field"]: f for f in api.facts(claim_id) if f["document_id"] == estimate["document_id"]
    }
    below, at = facts["estimate_amount"], facts["incident_date"]
    assert (below["needs_review"], below["review_status"]) == (True, "pending")
    assert (at["needs_review"], at["review_status"]) == (False, "not_required")


# --- F2: a signal is worded as a candidate, never as fraud ---

FRAUD_WORDS = ("fraud", "fraudulent", "scam", "fake", "guilty")


def test_signals_and_their_audit_rows_never_call_a_claim_fraud(api: Api, db: Database) -> None:
    assert api.load_repair_rates().status_code in (200, 201)
    first = file_claim(api, "CL-30418")
    reused = file_claim(api, "CL-30502")
    inflated = [file_claim(api, claim) for claim in ("CL-30611", "CL-30612")]
    texts = []
    seen_codes: set[str] = set()
    for claim_id in (first, reused, *inflated):
        response = api.fraud_check(claim_id)
        assert response.status_code == 200
        body = response.json()
        seen_codes |= {signal["code"] for signal in body["signals"]}
        # The words of the answer: its keys and every value except ids.
        texts.append(json.dumps(body).replace(claim_id, ""))
    assert seen_codes >= {"photo_reuse", "inflated_estimate"}, "the check raised signals"
    for event in audit.events(db):
        if event.action.startswith("fraud"):
            texts.append(f"{event.outcome} {event.reason or ''}")
    for text in texts:
        lowered = text.lower()
        for word in FRAUD_WORDS:
            assert word not in lowered, f"a fraud-check answer or audit row says {word!r}"
