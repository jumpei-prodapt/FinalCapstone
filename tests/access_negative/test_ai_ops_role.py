"""The read-only `ai_ops` role (ADR-152): it reads the AI monitoring report and is refused
everywhere else, each refusal audited.

ROUTES is written by hand: every route of the app but the allowed one. A second test checks
that the app's route table holds exactly ROUTES, the allowed route and the four routes
FastAPI adds for its docs, so a new route fails the test until someone adds it here and
decides whether `ai_ops` may call it.

Each request is built to pass FastAPI's validation (a path in the right shape, a valid
body, an Idempotency-Key), so the answer comes from the role check, not from a 422 or a
400. It runs twice: with the ids of a real claim, payment and case, and with ids that
exist nowhere, which must still answer 403 (never 404: a refused caller learns nothing
about which records exist). Every refusal adds exactly one denied audit row for the
caller, and nothing changes on the claim's payment.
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
from starlette.routing import Route

from app import audit, users
from app.db import Database
from tests.support.api import WORDING_FILE, Api
from tests.support.forms import cl_30418_form, new_payee
from tests.support.recommendation import schedule_body

USER = "ai_ops"
ALLOWED = frozenset({("GET", "/monitoring/ai")})
# Routes FastAPI adds for the schema and the docs: no data, no role check (AUTH-6, W14).
DOCS = frozenset({"/openapi.json", "/docs", "/docs/oauth2-redirect", "/redoc"})
# The reveal routes refuse a staff role that is never entitled with `entitlement`
# (app/reveals.py `_first_gate`), every other route with `role`; both are audited.
REFUSALS = ({"detail": "role"}, {"detail": "entitlement"})

ROUTES: tuple[tuple[str, str], ...] = (
    ("POST", "/claims"),
    ("GET", "/claims"),
    ("POST", "/intake/documents"),
    ("GET", "/claims/{claim_id}/documents"),
    ("GET", "/documents/{document_id}"),
    ("GET", "/documents/{document_id}/image"),
    ("POST", "/documents/{document_id}/original"),
    ("GET", "/claims/{claim_id}"),
    ("POST", "/claims/{claim_id}/parties"),
    ("GET", "/claims/{claim_id}/payments"),
    ("POST", "/claims/{claim_id}/payments"),
    ("GET", "/payments/{payment_id}"),
    ("POST", "/payments/{payment_id}/approve"),
    ("POST", "/payments/{payment_id}/execute"),
    ("POST", "/claims/{claim_id}/payee"),
    ("POST", "/claims/{claim_id}/payee/{version}/verification"),
    ("POST", "/claims/{claim_id}/payee/{version}/approve"),
    ("POST", "/claims/{claim_id}/payee/{version}/decline"),
    ("GET", "/claims/{claim_id}/payee-changes"),
    ("POST", "/claims/{claim_id}/payee/{version}/unmask"),
    ("POST", "/claims/{claim_id}/investigations"),
    ("PUT", "/reference/repair-rates"),
    ("POST", "/claims/{claim_id}/estimates"),
    ("POST", "/claims/{claim_id}/fraud-check"),
    ("GET", "/claims/{claim_id}/fraud-signals"),
    ("POST", "/claims/{claim_id}/fraud-signals/{signal_id}/dismissal"),
    ("POST", "/claims/{claim_id}/investigations/{case_id}/closure"),
    ("PUT", "/policy-schedules"),
    ("PUT", "/reference/part-materials"),
    ("POST", "/claims/{claim_id}/recommendation"),
    ("GET", "/claims/{claim_id}/recommendation"),
    ("POST", "/claims/{claim_id}/copilot"),
    ("GET", "/claims/{claim_id}/documents/{document_id}/pages/{page}"),
    ("GET", "/claims/{claim_id}/clauses/{clause_code}"),
    ("POST", "/documents/{document_id}/summary"),
    ("POST", "/investigations/{case_id}/notes"),
    ("GET", "/investigations/{case_id}/notes"),
    ("GET", "/claims/{claim_id}/audit"),
    ("GET", "/claims/{claim_id}/trace"),
    ("GET", "/audit/security-events"),
    ("GET", "/claims/{claim_id}/investigations"),
    ("POST", "/policy-wordings"),
    ("POST", "/claims/{claim_id}/extraction"),
    ("GET", "/claims/{claim_id}/facts"),
    ("POST", "/claims/{claim_id}/coverage"),
    ("GET", "/claims/{claim_id}/coverage"),
    ("POST", "/claims/{claim_id}/damage"),
    ("POST", "/claims/{claim_id}/search"),
    # The claims operations report: the claims manager only (ADR-180).
    ("GET", "/monitoring/claims"),
)

# Ids in the right shape that exist nowhere.
UNKNOWN_IDS = {
    "claim_id": "CL-99999998",
    "payment_id": str(uuid.uuid4()),
    "case_id": str(uuid.uuid4()),
    "signal_id": str(uuid.uuid4()),
    "document_id": str(uuid.uuid4()),
    "version": "999",
    "page": "1",
    "clause_code": "OD-9.9",
}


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
        "DismissalIn": {"reason_code": "known_relationship"},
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


def _api_routes(app: FastAPI) -> dict[tuple[str, str], APIRoute]:
    found: dict[tuple[str, str], APIRoute] = {}
    for route in app.routes:
        if isinstance(route, APIRoute):
            found.update({(method, route.path): route for method in route.methods})
        else:
            # Only the docs routes, by name; a Mount or any other kind fails here.
            assert type(route) is Route and route.path in DOCS, f"unexpected route {route!r}"
    return found


def _body(route: APIRoute, bodies: dict[str, Any]) -> Any:
    if route.body_field is None:
        return None
    model = route.body_field.field_info.annotation
    assert isinstance(model, type) and issubclass(model, BaseModel), route.path
    assert model.__name__ in bodies, f"add a valid sample body for {model.__name__}"
    model.model_validate(bodies[model.__name__])  # a bad sample would test validation
    return bodies[model.__name__]


def _path(template: str, ids: dict[str, str]) -> str:
    def fill(match: re.Match[str]) -> str:
        name = match.group(1)
        assert name in ids, f"add a value for the path parameter {name}"
        return ids[name]

    return re.sub(r"\{(\w+)\}", fill, template)


def _denials(db: Database) -> int:
    return sum(1 for e in audit.events(db) if e.actor == USER and e.outcome == audit.DENIED)


@pytest.fixture
def real_ids(api: Api, db: Database) -> dict[str, str]:
    """Ids of a real claim, payment and case, and the ai_ops user's token."""
    api.tokens[USER] = users.create_user(db, USER, "ai_ops")
    claim_id = api.submitted_claim_id()
    proposed = api.propose(claim_id, "100000.00")
    assert proposed.status_code == 201, proposed.status_code
    opened = api.open_investigation(claim_id)
    assert opened.status_code == 201, opened.status_code
    return {
        **UNKNOWN_IDS,
        "claim_id": claim_id,
        "payment_id": str(proposed.json()["payment_id"]),
        "case_id": str(opened.json()["case_id"]),
        "version": "1",
        "clause_code": "OD-2.1",
    }


def test_the_route_table_is_routes_plus_the_allowed_one(app: FastAPI) -> None:
    present = set(_api_routes(app))
    assert len(ROUTES) == len(set(ROUTES))
    assert not ALLOWED & set(ROUTES)
    missing = sorted(present - set(ROUTES) - ALLOWED)
    assert not missing, f"new routes: add each to ROUTES (or ALLOWED, with an ADR): {missing}"
    assert not sorted((set(ROUTES) | ALLOWED) - present), "ROUTES names a route that is gone"


@pytest.mark.parametrize("which", ["real", "unknown"])
def test_ai_ops_is_refused_on_every_other_route_with_one_audit_row_each(
    api: Api, app: FastAPI, db: Database, real_ids: dict[str, str], which: str
) -> None:
    ids = real_ids if which == "real" else UNKNOWN_IDS
    routes = _api_routes(app)
    bodies = _bodies()
    payment_before = api.payment(real_ids["payment_id"])
    wrong: list[str] = []
    for n, (method, template) in enumerate(ROUTES):
        before = _denials(db)
        response = api.call(
            USER,
            method,
            _path(template, ids),
            json=_body(routes[(method, template)], bodies),
            idempotency_key=f"ai-ops-{which}-{n}",
        )
        if response.status_code != 403 or response.json() not in REFUSALS:
            wrong.append(f"{method} {template} -> {response.status_code}")
        elif _denials(db) != before + 1:
            wrong.append(f"{method} {template}: {_denials(db) - before} denied rows, not 1")
    assert not wrong, wrong
    assert api.payment(real_ids["payment_id"]) == payment_before
    assert not any(e.actor == USER and e.outcome == audit.ALLOWED for e in audit.events(db))


def test_ai_ops_is_in_no_role_set_and_approves_nothing() -> None:
    from app import domain

    role = domain.Role("ai_ops")
    for name in (
        "STAFF_ROLES",
        "APPROVER_ROLES",
        "PAYMENT_REQUESTER_ROLES",
        "PAYEE_CHANGE_ROLES",
        "PAYEE_APPROVAL_ROLES",
        "PARTY_LINK_ROLES",
        "PARTY_ROLES",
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
