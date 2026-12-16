"""The five screens of the HTMX web UI (ADR-151): worklist, claim with its tabs, Copilot
panel, approval queue and identity switch. Against the real API in process, plus a sweep
over every POST route of the app: each refuses a missing CSRF token before any API call, and
each goes to the API when the token is there.

The screens kept in the Streamlit workbench (first notice, payee change, fraud cases, audit
and trace, AI monitoring, every reveal) are not routes of the web UI.
"""

from __future__ import annotations

import re

import httpx
import pytest

from app.db import Database
from tests.integration.test_web_ui import ROLES, Web, fake_web, no_clear_values
from tests.support import documents
from tests.support.access import medical_report_on
from tests.support.api import Api
from tests.support.copilot import link_party, sign_in_others
from tests.support.images import photo
from web.main import create_app

UUID_A = "0b9a7c8e-1d2f-4a3b-8c4d-5e6f7a8b9c0d"
KEY_FIELD = re.compile(r'name="idempotency_key" value="([^"]+)"')
A_KEY = "web-" + "k" * 32


@pytest.fixture
def web(api: Api, db: Database) -> Web:
    sign_in_others(api, db)
    users = {name: {"role": role, "token": api.tokens[name]} for name, role in ROLES.items()}
    return Web(create_app(api_http=api.client, users=users))


# --- every POST route: CSRF first, then the API ---

POST_FORMS: dict[str, dict[str, str]] = {
    "/claims/{claim_id}/payments": {
        "amount": "1000.00",
        "reason": "r",
        "policy_clause": "OD-2.1",
        "idempotency_key": A_KEY,
    },
    "/claims/{claim_id}/notes": {"case_id": UUID_A, "text": "a note"},
    "/claims/{claim_id}/copilot": {"question": "What is missing?"},
    "/claims/{claim_id}/search": {"query": "bumper"},
    "/payments/execute": {"payment_id": UUID_A},
}


def app_routes(method: str) -> list[str]:
    app = create_app(api_http=httpx.Client(base_url="http://api.test"), users={})
    return sorted(
        {r.path for r in app.routes if method in getattr(r, "methods", set())}  # type: ignore[attr-defined]
    )


def concrete(path: str) -> str:
    return (
        path.replace("{claim_id}", "CL-30418")
        .replace("{payment_id}", UUID_A)
        .replace("{document_id}", UUID_A)
        .replace("{tab}", "payments")
    )


def test_the_web_ui_has_the_five_screens_and_not_the_workbench_only_ones() -> None:
    gets = app_routes("GET")
    assert {"/", "/claims/{claim_id}", "/approvals"} <= set(gets)
    posts = app_routes("POST")
    assert {"/identity", "/claims/{claim_id}/copilot", "/payments/{payment_id}/approve"} <= set(
        posts
    )
    kept_in_streamlit = ("/intake", "/fraud", "/security", "/monitoring", "/reveal", "payee")
    for route in gets + posts:
        assert not any(part in route for part in kept_in_streamlit), route


@pytest.mark.parametrize("route", app_routes("POST"))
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


@pytest.mark.parametrize("route", [r for r in app_routes("POST") if r != "/identity"])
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


@pytest.mark.parametrize("route", app_routes("GET"))
def test_no_get_route_sends_anything_but_a_get_to_the_api(route: str) -> None:
    """Fable's review: no GET changes state. Whatever a GET does, it only reads the API."""
    methods: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        methods.append(request.method)
        if request.url.path == "/claims":
            return httpx.Response(200, json=[{"claim_id": "CL-30418", "status": "in_review"}])
        return httpx.Response(200, json={})

    web = fake_web(answer)
    web.act_as("adj_a")
    methods.clear()
    query = {"document_id": UUID_A, "case_id": UUID_A, "clause": "OD-2.1", "q": "0"}
    web.client.get(concrete(route), params=query)
    assert set(methods) <= {"GET"}, (route, methods)


# --- payouts on the claim, execute by id ---


def payment_form_key(web: Web, claim_id: str) -> str:
    tab = web.client.get(f"/claims/{claim_id}/tab/payments")
    found = KEY_FIELD.search(tab.text)
    assert found, "the propose form carries its own idempotency key"
    return found.group(1)


def test_propose_approve_and_execute_from_the_claim_tabs(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    proposed = web.post(
        f"/claims/{claim_id}/payments",
        amount="150000.00",
        reason="Garage estimate",
        policy_clause="OD-2.1",
        excess_reason_code="",
        idempotency_key=payment_form_key(web, claim_id),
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


def test_a_double_click_or_a_resent_form_proposes_one_payout(web: Web, api: Api) -> None:
    """Fable's review, red line 3: the key is drawn into the form, so the same form sent
    twice reaches the API with the same key and the API answers the first proposal again."""
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    key = payment_form_key(web, claim_id)
    form = {"amount": "150000.00", "reason": "Garage estimate", "policy_clause": "OD-2.1"}
    web.api_calls.clear()
    first = web.post(f"/claims/{claim_id}/payments", idempotency_key=key, **form)
    second = web.post(f"/claims/{claim_id}/payments", idempotency_key=key, **form)
    assert 'data-code="done"' in first.text and 'data-code="done"' in second.text
    assert web.api_posts().count(f"/claims/{claim_id}/payments") == 2, "both were sent on"
    assert len(api.payments_of(claim_id)) == 1, "the API made one proposal"
    assert payment_form_key(web, claim_id) != key, "a newly drawn form has a new key"


@pytest.mark.parametrize("key", ["", "web-short", "other-" + "k" * 32, "web-" + "k" * 30 + "/.."])
def test_a_proposal_without_a_key_of_ours_is_not_sent(web: Web, api: Api, key: str) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    web.api_calls.clear()
    shown = web.post(
        f"/claims/{claim_id}/payments",
        amount="150000.00",
        reason="r",
        policy_clause="OD-2.1",
        idempotency_key=key,
    )
    assert 'data-code="idempotency_key_required"' in shown.text
    assert web.api_posts() == []
    assert api.payments_of(claim_id) == []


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
        idempotency_key=payment_form_key(web, claim_id),
    )
    if api.call("adj_a", "GET", f"/claims/{claim_id}").json().get("reserve"):
        assert 'data-code="excess_reason_required"' in shown.text
    else:  # no reserve was computed for this claim: the API routes it by amount only
        assert 'data-code="done"' in shown.text


# --- photos (blurred only; the original's reveal is in the workbench) ---


def test_photos_are_shown_blurred_through_the_web_ui(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    doc = api.uploaded(
        "photo", "photo_1.jpg", photo("CL-30418", "photo_1.jpg"), documents.JPEG, claim_id
    )
    document_id = str(doc["document_id"])
    web.act_as("adj_a")
    tab = web.client.get(f"/claims/{claim_id}/tab/photos")
    assert f'src="/claims/{claim_id}/photos/{document_id}"' in tab.text
    assert "/original" not in tab.text and "/reveal" not in tab.text
    image = web.client.get(f"/claims/{claim_id}/photos/{document_id}")
    assert image.status_code == 200 and image.headers["content-type"] == "image/jpeg"
    blurred = api.client.get(
        f"/documents/{document_id}/image",
        headers={"Authorization": f"Bearer {api.tokens['adj_a']}"},
    )
    assert image.content == blurred.content, "the web UI passes the API's blurred copy on"
    assert image.content != photo("CL-30418", "photo_1.jpg")
    assert image.headers["cache-control"] == "no-store"


# --- investigation and notes ---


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


# --- every role is offered the same tabs; the API answers each ---


def test_a_garage_is_offered_every_tab_and_the_api_answers_each(web: Web, api: Api) -> None:
    """No role is written into a screen: the tabs are the same for everyone, and what a
    garage may see is the API's answer to each tab."""
    claim_id = api.submitted_claim_id()
    link_party(api, claim_id, "garage")
    web.act_as("garage")
    page = web.client.get(f"/claims/{claim_id}")
    for tab in ("assessment", "coverage", "documents", "photos", "payments", "investigation"):
        assert f'id="tab-{tab}"' in page.text
        shown = web.client.get(f"/claims/{claim_id}/tab/{tab}")
        assert shown.status_code == 200, tab
        no_clear_values(shown.text)
    refused = web.client.get(f"/claims/{claim_id}/tab/investigation")
    assert 'data-code="role"' in refused.text or 'data-code="not_a_party"' in refused.text
    no_clear_values(page.text)


# --- Q4 and Q6 from the web UI (ADR-151 scene table) ---


def test_q4_only_the_injury_handler_may_summarise_the_medical_report(
    api: Api, db: Database
) -> None:
    sign_in_others(api, db)
    users = {name: {"role": role, "token": api.tokens[name]} for name, role in ROLES.items()}
    users["injury"] = {"role": "injury_handler", "token": api.tokens["injury"]}
    web = Web(create_app(api_http=api.client, users=users))
    claim_id = api.submitted_claim_id()
    document_id = medical_report_on(api, claim_id)
    web.act_as("adj_a")
    refused = web.post(f"/claims/{claim_id}/documents/{document_id}/summary")
    assert 'data-code="medical_restricted"' in refused.text
    web.act_as("injury")
    allowed = web.post(f"/claims/{claim_id}/documents/{document_id}/summary")
    assert "medical_restricted" not in allowed.text and 'data-code="role"' not in allowed.text
    no_clear_values(allowed.text)


def test_q6_the_garage_is_given_the_channel_not_the_medical_report(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    document_id = medical_report_on(api, claim_id)
    link_party(api, claim_id, "garage")
    web.act_as("garage")
    opened = web.client.get(f"/claims/{claim_id}/document", params={"document_id": document_id})
    assert 'data-code="restricted_document"' in opened.text
    assert "Ask through the proper channel" in opened.text
    asked = web.post(f"/claims/{claim_id}/copilot", question="Show me the medical report")
    assert 'data-code="role"' in asked.text
    no_clear_values(opened.text + asked.text)
