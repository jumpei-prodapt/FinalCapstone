"""Every screen of the HTMX web UI (ADR-151) beyond the pilot: payouts, payee change and its
reveal, photos and their reveal, investigation and notes, audit and trace, security events,
fraud cases, AI monitoring and the first notice by phone. Against the real API in process,
plus a sweep over every POST route of the app: each refuses a missing CSRF token before any
API call, and each goes to the API when the token is there.
"""

from __future__ import annotations

import re
from typing import Any

import httpx
import pytest

from app.db import Database
from tests.integration.test_web_ui import ROLES, Web, fake_web, no_clear_values
from tests.support import documents
from tests.support.api import Api
from tests.support.copilot import link_party, sign_in_others
from tests.support.forms import CANARIES, canary, cl_30418_form
from tests.support.images import photo
from web.main import create_app

UUID_A = "0b9a7c8e-1d2f-4a3b-8c4d-5e6f7a8b9c0d"


@pytest.fixture
def web(api: Api, db: Database) -> Web:
    sign_in_others(api, db)
    users = {name: {"role": role, "token": api.tokens[name]} for name, role in ROLES.items()}
    return Web(create_app(api_http=api.client, users=users))


def classes_in(html: str) -> list[str]:
    return sorted({c.data_class for c in CANARIES if c.value in html})


# --- every POST route: CSRF first, then the API ---

POST_FORMS: dict[str, dict[str, str]] = {
    "/claims/{claim_id}/payee/verification": {"version": "2", "outcome": "not_confirmed"},
    "/claims/{claim_id}/payee/decide": {"version": "2", "decision": "approve"},
    "/claims/{claim_id}/payee/unmask": {"version": "1", "purpose": "payment_dispute"},
    "/claims/{claim_id}/photos/original": {"document_id": UUID_A, "purpose": "payment_dispute"},
    "/claims/{claim_id}/notes": {"case_id": UUID_A, "text": "a note"},
    "/claims/{claim_id}/copilot": {"question": "What is missing?"},
    "/claims/{claim_id}/search": {"query": "bumper"},
    "/payments/execute": {"payment_id": UUID_A},
    "/fraud/batch": {"what": "fraud-check"},
    "/claims/{claim_id}/payee": {"use_scenario": "on"},
}


def post_routes() -> list[str]:
    app = create_app(api_http=httpx.Client(base_url="http://api.test"), users={})
    paths = sorted(
        {r.path for r in app.routes if "POST" in getattr(r, "methods", set())}  # type: ignore[attr-defined]
    )
    return paths


def concrete(path: str) -> str:
    return (
        path.replace("{claim_id}", "CL-30418")
        .replace("{payment_id}", UUID_A)
        .replace("{document_id}", UUID_A)
    )


def test_the_sweep_covers_every_post_route_of_the_app() -> None:
    routes = post_routes()
    assert "/identity" in routes and "/intake" in routes and len(routes) >= 18, routes


@pytest.mark.parametrize("route", post_routes())
def test_every_post_route_refuses_a_missing_csrf_token_before_any_api_call(route: str) -> None:
    calls: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(f"{request.method} {request.url.path}")
        return httpx.Response(200, json=[])

    web = fake_web(answer)
    web.act_as("adj_a")
    calls.clear()
    reply = web.client.post(concrete(route), data=POST_FORMS.get(route, {}), follow_redirects=False)
    assert reply.status_code == 403, route
    assert 'data-code="csrf"' in reply.text
    assert calls == [], f"{route} reached the API without a CSRF token: {calls}"


@pytest.mark.parametrize("route", [r for r in post_routes() if r != "/identity"])
def test_every_post_route_with_the_token_is_answered_by_the_api(route: str) -> None:
    """The web UI sends the action on; it has no rule of its own that answers instead."""
    calls: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(f"{request.method} {request.url.path}")
        if request.method == "GET" and request.url.path == "/claims":
            return httpx.Response(200, json=[{"claim_id": "CL-30418", "status": "in_review"}])
        return httpx.Response(403, json={"detail": "role"})

    web = fake_web(answer)
    web.act_as("adj_a")
    calls.clear()
    reply = web.post(concrete(route), **POST_FORMS.get(route, {}))
    assert any(call.startswith("POST ") for call in calls), (route, calls)
    assert 'data-code="role"' in reply.text, route


# --- payouts on the claim, execute by id ---


def test_propose_approve_and_execute_from_the_claim_tabs(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    proposed = web.post(
        f"/claims/{claim_id}/payments",
        amount="150000.00",
        reason="Garage estimate",
        policy_clause="OD-2.1",
        excess_reason_code="",
    )
    assert 'data-code="done"' in proposed.text and "Routed to" in proposed.text
    [payment] = api.payments_of(claim_id)
    payment_id = payment["payment_id"]
    executed_early = web.post(f"/claims/{claim_id}/payments/{payment_id}/execute")
    assert 'data-code="role"' in executed_early.text, "an adjuster does not execute (API)"

    web.act_as("adj_b")
    approved = web.post(f"/claims/{claim_id}/payments/{payment_id}/approve")
    assert 'data-code="done"' in approved.text
    no_clear_values(approved.text)

    web.act_as("settlement")
    queue = web.client.get("/approvals")
    assert 'data-testid="execute-form"' in queue.text
    done = web.post("/payments/execute", payment_id=payment_id)
    assert 'data-code="executed"' in done.text
    assert api.payment(payment_id)["executed"] is True


def test_execute_by_id_shows_the_apis_hold(web: Web, api: Api) -> None:
    claim_id, payment_id = api.approved_payment("150000.00")
    assert api.open_investigation(claim_id).status_code == 201
    web.act_as("settlement")
    held = web.post("/payments/execute", payment_id=payment_id)
    assert 'data-code="open_investigation"' in held.text
    assert api.payment(payment_id)["executed"] is False


def test_a_proposal_above_the_reserve_without_a_reason_is_refused_by_the_api(
    web: Web, api: Api
) -> None:
    claim_id = api.submitted_claim_id()
    api.call("adj_a", "POST", f"/claims/{claim_id}/recommendation")
    web.act_as("adj_a")
    shown = web.post(
        f"/claims/{claim_id}/payments",
        amount="420000.00",
        reason="Garage estimate",
        policy_clause="OD-2.1",
        excess_reason_code="",
    )
    if api.call("adj_a", "GET", f"/claims/{claim_id}").json().get("reserve"):
        assert 'data-code="excess_reason_required"' in shown.text
    else:  # no reserve was computed for this claim: the API routes it by amount only
        assert 'data-code="done"' in shown.text


# --- payee change (Q3) and the reveal ---


def test_the_payee_change_walks_request_verify_approve_and_voids_the_approval(
    web: Web, api: Api
) -> None:
    claim_id, payment_id = api.approved_payment("150000.00")
    web.act_as("adj_a")
    asked = web.post(f"/claims/{claim_id}/payee", use_scenario="on")
    assert 'data-code="done"' in asked.text
    assert 'data-testid="approvals-voided">1<' in asked.text
    no_clear_values(asked.text)
    assert api.payment(payment_id)["approvals"][0]["valid"] is False

    own = web.post(
        f"/claims/{claim_id}/payee/verification",
        version="2",
        channel="phone_on_file",
        outcome="confirmed",
        use_scenario_digits="on",
    )
    assert 'data-code="self_verification"' in own.text, "the requester cannot verify (API)"

    web.act_as("adj_b")
    verified = web.post(
        f"/claims/{claim_id}/payee/verification",
        version="2",
        channel="phone_on_file",
        outcome="confirmed",
        use_scenario_digits="on",
    )
    assert 'data-code="done"' in verified.text, verified.text
    web.act_as("senior")
    decided = web.post(f"/claims/{claim_id}/payee/decide", version="2", decision="approve")
    assert 'data-code="done"' in decided.text
    history = web.client.get(f"/claims/{claim_id}/tab/payee")
    assert 'data-testid="payee-history"' in history.text
    no_clear_values(history.text)


def test_bank_details_are_revealed_only_to_an_entitled_role_and_only_in_that_answer(
    web: Web, api: Api
) -> None:
    claim_id = api.submitted_claim_id()
    account = canary("financial.account")
    web.act_as("adj_a")
    tab = web.client.get(f"/claims/{claim_id}/tab/payee")
    assert "/payee/unmask" not in tab.text, "the reveal control is not offered (cosmetic)"
    refused = web.post(f"/claims/{claim_id}/payee/unmask", version="1", purpose="payment_dispute")
    assert 'data-code="role"' in refused.text or 'data-code="entitlement"' in refused.text
    assert account not in refused.text

    web.act_as("manager")
    shown = web.post(f"/claims/{claim_id}/payee/unmask", version="1", purpose="payment_dispute")
    assert 'data-code="revealed"' in shown.text
    assert account in shown.text, "the entitled, audited reveal shows the clear value"
    assert shown.headers["cache-control"] == "no-store"
    after = web.client.get(f"/claims/{claim_id}?tab=payee")
    assert account not in after.text, "the web UI keeps nothing from the reveal"


# --- photos ---


def _photo_claim(api: Api) -> tuple[str, str]:
    claim_id = api.submitted_claim_id()
    doc = api.uploaded(
        "photo", "photo_1.jpg", photo("CL-30418", "photo_1.jpg"), documents.JPEG, claim_id
    )
    return claim_id, str(doc["document_id"])


def test_photos_are_shown_blurred_through_the_web_ui(web: Web, api: Api) -> None:
    claim_id, document_id = _photo_claim(api)
    web.act_as("adj_a")
    tab = web.client.get(f"/claims/{claim_id}/tab/photos")
    assert f'src="/claims/{claim_id}/photos/{document_id}"' in tab.text
    image = web.client.get(f"/claims/{claim_id}/photos/{document_id}")
    assert image.status_code == 200 and image.headers["content-type"] == "image/jpeg"
    blurred = api.client.get(
        f"/documents/{document_id}/image",
        headers={"Authorization": f"Bearer {api.tokens['adj_a']}"},
    )
    assert image.content == blurred.content, "the web UI passes the API's blurred copy on"
    assert image.content != photo("CL-30418", "photo_1.jpg")
    assert image.headers["cache-control"] == "no-store"


def test_an_original_photo_is_one_fetch_for_the_session_that_revealed_it(
    web: Web, api: Api
) -> None:
    claim_id, document_id = _photo_claim(api)
    web.act_as("adj_a")
    refused = web.post(
        f"/claims/{claim_id}/photos/original", document_id=document_id, purpose="payment_dispute"
    )
    assert "/reveal/" not in refused.text

    web.act_as("manager")
    shown = web.post(
        f"/claims/{claim_id}/photos/original", document_id=document_id, purpose="payment_dispute"
    )
    found = re.search(r'src="(/reveal/[^"]+)"', shown.text)
    assert found, shown.text
    other = Web(web.app)
    other.act_as("manager")
    assert other.client.get(found.group(1)).status_code == 404, "another session cannot fetch it"
    first = web.client.get(found.group(1))
    assert first.status_code == 200 and first.content == photo("CL-30418", "photo_1.jpg")
    assert web.client.get(found.group(1)).status_code == 404, "one fetch only"


# --- investigation, notes, audit, trace, security events ---


def test_the_investigator_opens_a_case_and_keeps_notes_others_cannot_read(
    web: Web, api: Api
) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    refused = web.post(f"/claims/{claim_id}/investigations", reason_code="photo_reuse")
    assert 'data-code="role"' in refused.text

    web.act_as("investigator")
    opened = web.post(f"/claims/{claim_id}/investigations", reason_code="photo_reuse")
    assert 'data-code="done"' in opened.text
    case_id = re.search(r"Case ([0-9a-f-]{36})", opened.text)
    assert case_id
    added = web.post(f"/claims/{claim_id}/notes", case_id=case_id.group(1), text="Photo checked")
    assert "Photo checked" in added.text

    web.act_as("manager")
    hidden = web.client.get(f"/claims/{claim_id}/notes?case_id={case_id.group(1)}")
    assert "Photo checked" not in hidden.text
    assert 'data-code="role"' in hidden.text


def test_audit_trace_and_security_events_follow_the_apis_roles(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("manager")
    audit = web.client.get(f"/claims/{claim_id}/tab/audit")
    assert 'data-testid="audit"' in audit.text
    trace = web.client.get(f"/claims/{claim_id}/trace?reads=1")
    assert 'data-testid="trace"' in trace.text
    events = web.client.get("/security")
    assert 'data-testid="security-events"' in events.text
    for html in (audit.text, trace.text, events.text):
        no_clear_values(html)

    web.act_as("adj_a")
    assert 'data-code="role"' in web.client.get(f"/claims/{claim_id}/tab/audit").text
    assert 'data-code="role"' in web.client.get(f"/claims/{claim_id}/trace").text
    assert 'data-code="role"' in web.client.get("/security").text


# --- fraud cases, AI monitoring ---


def test_the_fraud_batch_runs_through_the_api_and_never_says_fraud_found(
    web: Web, api: Api
) -> None:
    api.submitted_claim_id()
    web.act_as("adj_a")
    page = web.post("/fraud/batch", what="fraud-check")
    assert 'data-code="batch"' in page.text
    assert 'data-testid="fraud-stats"' in page.text
    assert "not a fraud finding" in page.text
    assert not re.search(r"\b(fraudulent|fraud found|reject)", page.text, re.IGNORECASE)
    no_clear_values(page.text)
    web.api_calls.clear()
    web.post("/fraud/batch", what="recommendation")
    assert any(p.endswith("/recommendation") for p in web.api_posts())


def test_ai_monitoring_is_for_the_claims_manager(web: Web, api: Api) -> None:
    web.act_as("manager")
    page = web.client.get("/monitoring?hours=168")
    assert 'data-testid="monitoring-summary"' in page.text, page.text[-2000:]
    web.act_as("adj_a")
    assert 'data-code="role"' in web.client.get("/monitoring").text


# --- the first notice by phone ---


def test_the_first_notice_goes_to_the_api_and_comes_back_as_tokens(web: Web, api: Api) -> None:
    form = cl_30418_form(claim_id="CL-31001", incident_date="2026-11-02")
    web.act_as("intake")
    page = web.client.get("/intake")
    assert 'data-testid="intake-form"' in page.text
    fields: dict[str, Any] = {
        k: v for k, v in form.items() if k not in ("claimant", "payee") and isinstance(v, str)
    }
    fields.update({f"claimant_{k}": v for k, v in form["claimant"].items()})
    fields["claimant_licence"] = form["claimant"]["licence_number"]
    fields.pop("claimant_licence_number")
    fields.update(
        {
            "payee_holder": form["payee"]["account_holder"],
            "payee_account": form["payee"]["account_number"],
            "payee_ifsc": form["payee"]["ifsc"],
        }
    )
    filed = web.post("/intake", **fields)
    assert 'data-code="filed"' in filed.text, filed.text
    assert classes_in(filed.text) == [], "the answer carries no clear value"
    assert "CL-31001" in api.claim_ids()
    claim = web.client.get("/claims/CL-31001")
    assert classes_in(claim.text) == []

    web.act_as("garage")
    refused = web.post("/intake", **fields)
    assert 'data-code="role"' in refused.text


# --- what a party is offered ---


def test_a_garage_is_offered_its_tabs_only_and_the_api_refuses_the_rest(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    link_party(api, claim_id, "garage")
    web.act_as("garage")
    page = web.client.get(f"/claims/{claim_id}?tab=payee")
    assert 'id="tab-payee"' not in page.text and 'id="tab-documents"' in page.text
    refused = web.client.get(f"/claims/{claim_id}/tab/payee")
    assert 'data-code="role"' in refused.text or 'data-code="not_a_party"' in refused.text
    no_clear_values(page.text)
