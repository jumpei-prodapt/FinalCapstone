"""The read-only `ai_ops` role (ADR-152): it reads the AI monitoring report and the
security events, and is refused everywhere else.

The routes come from the app's own route table, so a route added later is refused for
`ai_ops` without editing this test, unless it is added to ALLOWED. Each request is built
to pass validation (real ids in the path, a valid body), so the answer comes from the
role check and not from a 404 or a 422. Each refusal must leave a denied audit row for
the caller, as other roles' refusals do, and no side effect on the claim's payment.
"""

from __future__ import annotations

import json
import re
import uuid
from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.routing import APIRoute
from pydantic import BaseModel

from app import audit, users
from app.db import Database
from tests.support.api import WORDING_FILE, Api
from tests.support.forms import cl_30418_form, new_payee
from tests.support.recommendation import schedule_body

USER = "ai_ops"
ALLOWED = frozenset({("GET", "/monitoring/ai"), ("GET", "/audit/security-events")})
# The reveal routes refuse a staff role that is never entitled with `entitlement`
# (app/reveals.py), every other route with `role`; both are audited.
REFUSALS = ({"detail": "role"}, {"detail": "entitlement"})
# Routes FastAPI adds for the schema and the docs: no data, no role check.
DOCS = frozenset({"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"})


def _bodies() -> dict[str, Any]:
    """A valid body per request model, by class name. A route whose body model is missing
    here fails the test (fail closed): add a valid sample for it."""
    return {
        "ClaimForm": cl_30418_form(claim_id="CL-99152"),
        "RevealIn": {"purpose": "fraud_investigation"},
        "PartyLinkIn": {"username": "garage_partner", "relation": "garage"},
        "PaymentProposalIn": {
            "amount": "1000.00",
            "reason": "Garage estimate",
            "policy_clause": "OD-2.1",
        },
        "ApprovalIn": {"note": "checked"},
        "PayeeIn": new_payee(),
        "VerificationIn": {"channel": "phone_on_file", "outcome": "not_confirmed"},
        "PayeeDecisionIn": {},
        "InvestigationIn": {"reason_code": "photo_reuse"},
        "RepairRatesIn": {"version": "v1", "rates": {"rear bumper assembly": "1000.00"}},
        "EstimateIn": {
            "garage_id": "GAR-1",
            "garage_name": "Test garage",
            "currency": "INR",
            "items": [{"item": "rear bumper assembly", "amount": "1000.00"}],
            "total": "1000.00",
        },
        "PolicyScheduleIn": schedule_body(),
        "PartMaterialsIn": {"version": "v1", "materials": {"rear bumper assembly": "plastic"}},
        "CopilotQuestionIn": {"question": "What happened?"},
        "NoteIn": {"text": "A note."},
        "WordingIn": json.loads(WORDING_FILE.read_text("utf-8")),
        "SearchIn": {"query": "rear bumper"},
    }


def _routes(app: FastAPI) -> list[tuple[str, str, APIRoute]]:
    found = []
    for route in app.routes:
        if isinstance(route, APIRoute):
            found += [(method, route.path, route) for method in sorted(route.methods)]
        else:
            assert getattr(route, "path", None) in DOCS, f"unexpected route {route!r}"
    return found


def _body(route: APIRoute, bodies: dict[str, Any]) -> Any:
    if route.body_field is None:
        return None
    model = route.body_field.field_info.annotation
    assert isinstance(model, type) and issubclass(model, BaseModel), route.path
    assert model.__name__ in bodies, f"add a valid sample body for {model.__name__}"
    model.model_validate(bodies[model.__name__])  # a bad sample would test validation
    return bodies[model.__name__]


@pytest.fixture
def ids(api: Api, db: Database) -> dict[str, str]:
    """Real ids for the path parameters, and the ai_ops user's token."""
    api.tokens[USER] = users.create_user(db, USER, "ai_ops")
    claim_id = api.submitted_claim_id()
    proposed = api.propose(claim_id, "100000.00")
    assert proposed.status_code == 201, proposed.status_code
    opened = api.open_investigation(claim_id)
    assert opened.status_code == 201, opened.status_code
    return {
        "claim_id": claim_id,
        "payment_id": str(proposed.json()["payment_id"]),
        "case_id": str(opened.json()["case_id"]),
        "document_id": str(uuid.uuid4()),
        "version": "1",
        "page": "1",
        "clause_code": "OD-2.1",
    }


def _path(template: str, ids: dict[str, str]) -> str:
    def fill(match: re.Match[str]) -> str:
        name = match.group(1)
        assert name in ids, f"add a value for the path parameter {name}"
        return ids[name]

    return re.sub(r"\{(\w+)\}", fill, template)


def _denials(db: Database) -> int:
    return sum(1 for e in audit.events(db) if e.actor == USER and e.outcome == audit.DENIED)


def test_the_two_allowed_routes_exist(app: FastAPI) -> None:
    present = {(method, path) for method, path, _route in _routes(app)}
    assert ALLOWED <= present


def test_ai_ops_is_refused_and_audited_on_every_other_route(
    api: Api, app: FastAPI, db: Database, ids: dict[str, str]
) -> None:
    bodies = _bodies()
    payment_before = api.payment(ids["payment_id"])
    not_refused: list[str] = []
    not_audited: list[str] = []
    checked = 0
    for method, template, route in _routes(app):
        if (method, template) in ALLOWED:
            continue
        before = _denials(db)
        response = api.call(
            USER,
            method,
            _path(template, ids),
            json=_body(route, bodies),
            idempotency_key=f"ai-ops-{checked}",
        )
        checked += 1
        if response.status_code != 403 or response.json() not in REFUSALS:
            not_refused.append(f"{method} {template} -> {response.status_code}")
        elif _denials(db) <= before:
            not_audited.append(f"{method} {template}")
    assert checked >= 40, checked  # the route table was read, not an empty list
    assert not not_refused, not_refused
    assert not not_audited, not_audited
    assert api.payment(ids["payment_id"]) == payment_before
    assert not any(e.actor == USER and e.outcome == audit.ALLOWED for e in audit.events(db))


def test_ai_ops_is_not_an_approver_or_a_staff_role() -> None:
    from app import domain

    role = domain.Role("ai_ops")
    for name in (
        "STAFF_ROLES",
        "APPROVER_ROLES",
        "PAYMENT_REQUESTER_ROLES",
        "PAYEE_CHANGE_ROLES",
        "PAYEE_APPROVAL_ROLES",
        "PARTY_LINK_ROLES",
        "MEDICAL_READ_ROLES",
        "ANALYSIS_ROLES",
        "WORDING_LOAD_ROLES",
        "RECOMMEND_RUN_ROLES",
        "RECOMMEND_VIEW_ROLES",
        "REFERENCE_LOAD_ROLES",
    ):
        assert role not in getattr(domain, name), name
    assert domain.authority_limit(role) is None
    assert not domain.can_approve(role, Decimal("1.00"))
