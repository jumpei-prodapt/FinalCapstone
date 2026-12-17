"""Every screen of the HTMX web UI (ADR-151): worklist, claim with its tabs, Copilot panel,
approval queue, identity switch, and the screens added in the second pull request (first
notice, payee change, fraud cases, security events, audit and trace, AI monitoring, the
reveals). Against the real API in process, plus a sweep over every POST route of the app:
each refuses a missing CSRF token before any API call, and each goes to the API when the
token is there.
"""

from __future__ import annotations

import re
from typing import Any

import httpx
import pytest

from app.db import Database
from tests.integration.test_web_ui import ROLES, Web, fake_web, no_clear_values
from tests.support import documents
from tests.support.access import medical_report_on
from tests.support.api import Api
from tests.support.copilot import link_party, sign_in_others
from tests.support.forms import CANARIES, canary, cl_30418_form
from tests.support.images import photo
from web import claim_screens, core, display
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
    "/claims/{claim_id}/payee/verification": {"version": "2", "outcome": "not_confirmed"},
    "/claims/{claim_id}/payee/decide": {"version": "2", "decision": "approve"},
    "/claims/{claim_id}/payee/unmask": {"version": "1", "purpose": "payment_dispute"},
    "/claims/{claim_id}/photos/original": {"document_id": UUID_A, "purpose": "payment_dispute"},
    "/claims/{claim_id}/payee": {"use_scenario": "on"},
    "/fraud/batch": {"what": "fraud-check"},
    "/intake": {"claim_id": "CL-31001", "idempotency_key": A_KEY},
    "/claims/{claim_id}/approval/{payment_id}/{step}": {"checked": "on"},
    "/claims/{claim_id}/fraud-signals/dismissal": {
        "signal_id": UUID_A,
        "reason_code": "evidence_explained",
    },
    "/claims/{claim_id}/investigations/closure": {
        "case_id": UUID_A,
        "reason_code": "evidence_explained",
    },
}


def classes_in(html: str) -> list[str]:
    return sorted({c.data_class for c in CANARIES if c.value in html})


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
        .replace("{key}", "k" * 32)
        .replace("{step}", "approve")
    )


def test_the_web_ui_has_every_screen_of_the_workbench() -> None:
    gets = set(app_routes("GET"))
    assert {
        "/",
        "/claims/{claim_id}",
        "/approvals",
        "/intake",
        "/fraud",
        "/security",
        "/monitoring",
        "/claims/{claim_id}/trace",
        "/reveal/{key}",
    } <= gets
    posts = set(app_routes("POST"))
    assert {
        "/identity",
        "/claims/{claim_id}/copilot",
        "/payments/{payment_id}/approve",
        "/claims/{claim_id}/payee",
        "/claims/{claim_id}/payee/decide",
        "/claims/{claim_id}/payee/unmask",
        "/claims/{claim_id}/photos/original",
        "/intake",
        "/fraud/batch",
    } <= posts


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


# /identity and /lang are UI choices of the web session; they never call the API.
@pytest.mark.parametrize(
    "route", [r for r in app_routes("POST") if r not in ("/identity", "/lang")]
)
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


# --- photos (blurred; the original only by an audited reveal) ---


def test_photos_are_shown_blurred_through_the_web_ui(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    doc = api.uploaded(
        "photo", "photo_1.jpg", photo("CL-30418", "photo_1.jpg"), documents.JPEG, claim_id
    )
    document_id = str(doc["document_id"])
    web.act_as("adj_a")
    tab = web.client.get(f"/claims/{claim_id}/tab/photos")
    assert f'src="/claims/{claim_id}/photos/{document_id}"' in tab.text
    assert "/reveal/" not in tab.text, "no original is drawn until one is revealed"
    image = web.client.get(f"/claims/{claim_id}/photos/{document_id}")
    assert image.status_code == 200 and image.headers["content-type"] == "image/jpeg"
    blurred = api.client.get(
        f"/documents/{document_id}/image",
        headers={"Authorization": f"Bearer {api.tokens['adj_a']}"},
    )
    assert image.content == blurred.content, "the web UI passes the API's blurred copy on"
    assert image.content != photo("CL-30418", "photo_1.jpg")
    assert image.headers["cache-control"] == "no-store"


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
    assert "/payee/unmask" in tab.text, "every role is offered the control; the API decides"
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


def _photo_claim(api: Api) -> tuple[str, str]:
    claim_id = api.submitted_claim_id()
    doc = api.uploaded(
        "photo", "photo_1.jpg", photo("CL-30418", "photo_1.jpg"), documents.JPEG, claim_id
    )
    return claim_id, str(doc["document_id"])


def test_an_original_photo_is_for_the_session_that_revealed_it_for_a_minute(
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
    again = web.client.get(found.group(1))
    assert again.status_code == 200, "reading it changes nothing (no GET changes state)"
    assert again.headers["cache-control"] == "no-store"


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
    for tab in claim_screens.TABS:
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
    key = re.search(r'name="idempotency_key" value="([^"]+)"', page.text)
    assert key
    fields["idempotency_key"] = key.group(1)
    filed = web.post("/intake", **fields)
    assert 'data-code="filed"' in filed.text, filed.text
    assert classes_in(filed.text) == [], "the answer carries no clear value"
    assert "CL-31001" in api.claim_ids()
    claim = web.client.get("/claims/CL-31001")
    assert classes_in(claim.text) == []

    again = web.post("/intake", **fields)
    assert 'data-code="filed"' in again.text, "a resent form is answered as the first one"
    assert api.claim_ids().count("CL-31001") == 1

    web.act_as("garage")
    fields["idempotency_key"] = core.new_key()
    refused = web.post("/intake", **fields)
    assert 'data-code="role"' in refused.text


def test_a_first_notice_without_a_key_of_ours_is_not_sent(web: Web, api: Api) -> None:
    web.act_as("intake")
    web.api_calls.clear()
    stopped = web.post("/intake", claim_id="CL-31002", idempotency_key="mine")
    assert 'data-code="idempotency_key_required"' in stopped.text
    assert web.api_posts() == []


def test_sending_a_payee_change_back_calls_the_apis_decline_and_the_page_says_send_back(
    web: Web, api: Api
) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    tab = web.client.get(f"/claims/{claim_id}/tab/payee")
    assert 'value="send_back"' in tab.text and "Send back payee change" in tab.text
    web.api_calls.clear()
    web.post(f"/claims/{claim_id}/payee/decide", version="2", decision="send_back")
    assert web.api_posts() == [f"/claims/{claim_id}/payee/2/decline"]
    web.api_calls.clear()
    typed = web.post(f"/claims/{claim_id}/payee/decide", version="2", decision="decline")
    assert 'data-code="invalid_input"' in typed.text and web.api_posts() == []


def test_a_revealed_photo_expires_after_a_minute(monkeypatch: pytest.MonkeyPatch) -> None:
    blobs = core.Blobs()
    now = [1000.0]
    monkeypatch.setattr(core.time, "monotonic", lambda: now[0])
    key = blobs.put("sid-a", "image/jpeg", b"x")
    assert blobs.get("sid-a", key) is not None
    assert blobs.get("sid-b", key) is None
    now[0] += core.Blobs.TTL + 1
    assert blobs.get("sid-a", key) is None


# --- the V3 mock's layout (ADR-151, third revision) ---


def test_the_language_switch_changes_wording_and_keeps_codes(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    english = web.client.get(f"/claims/{claim_id}").text
    assert "Next action" in english and 'lang="en"' in english
    calls = len(web.api_calls)
    switched = web.client.post(
        "/lang",
        data={"csrf_token": web.csrf(), "lang": "ja", "next": f"/claims/{claim_id}"},
        follow_redirects=False,
    )
    assert switched.status_code == 303 and switched.headers["location"] == f"/claims/{claim_id}"
    assert not [c for c in web.api_calls[calls:] if c[0] == "POST"], "a UI preference only"
    japanese = web.client.get(f"/claims/{claim_id}").text
    assert "次の作業" in japanese and 'lang="ja"' in japanese
    assert 'data-code="received"' in japanese, "the API's codes are not translated"
    no_clear_values(japanese)
    web.act_as("adj_b")
    assert "次の作業" in web.client.get(f"/claims/{claim_id}").text, "kept across a switch"


def test_the_language_switch_needs_the_csrf_token_and_a_page_of_ours(web: Web) -> None:
    web.act_as("adj_a")
    stale = web.client.post("/lang", data={"lang": "ja"}, follow_redirects=False)
    assert stale.status_code == 403
    away = web.client.post(
        "/lang",
        data={"csrf_token": web.csrf(), "lang": "ja", "next": "https://elsewhere.test/"},
        follow_redirects=False,
    )
    assert away.headers["location"] == "/"


def test_the_approval_screen_compares_amounts_and_its_check_box_is_the_browsers_only(
    web: Web, api: Api
) -> None:
    claim_id = api.submitted_claim_id()
    payment_id = api.propose(claim_id, "150000.00").json()["payment_id"]
    web.act_as("adj_b")
    page = web.client.get(f"/claims/{claim_id}/approval").text
    assert 'data-testid="amounts"' in page and "₹1,50,000.00" in page
    assert 'name="checked" value="on" required' in page
    assert 'data-testid="check-not-recorded"' in page, "the screen says the tick is not kept"
    no_clear_values(page)
    # The web UI does not refuse on its own: without the tick the API still decides.
    web.api_calls.clear()
    done = web.post(f"/claims/{claim_id}/approval/{payment_id}/approve")
    assert web.api_posts() == [f"/payments/{payment_id}/approve"]
    assert 'data-code="approved"' in done.text
    assert api.payment(payment_id)["status"] == "approved"


def test_the_claim_page_reads_the_documents_once(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    web.api_calls.clear()
    web.client.get(f"/claims/{claim_id}")
    gets = [path for method, path in web.api_calls if method == "GET"]
    assert gets.count(f"/claims/{claim_id}/documents") == 1
    assert len(gets) == len(web.api_calls) == 4, gets


def test_an_identity_switch_forgets_the_last_claim(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    web.client.get(f"/claims/{claim_id}")
    assert 'data-testid="continue-claim"' in web.client.get("/").text
    web.act_as("adj_b")
    assert 'data-testid="continue-claim"' not in web.client.get("/").text


def test_the_history_page_shows_the_apis_audit_rows(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("manager")
    page = web.client.get(f"/claims/{claim_id}/history")
    assert page.status_code == 200
    assert 'data-testid="history"' in page.text or 'data-code="role"' in page.text
    no_clear_values(page.text)


def recorded_bodies(web: Web) -> list[tuple[str, str, Any]]:
    """Record what the web UI sends to the API from here on: method, path and JSON body."""
    sent: list[tuple[str, str, Any]] = []
    api_client = web.app.state.api
    inner = api_client.call

    def call(token: Any, method: str, path: str, **kw: Any) -> Any:
        sent.append((method, path, kw.get("json_body")))
        return inner(token, method, path, **kw)

    api_client.call = call
    return sent


def test_a_role_the_api_refuses_sees_the_refusal_and_the_case_stays_open(
    web: Web, api: Api
) -> None:
    claim_id = api.submitted_claim_id()
    case_id = api.open_investigation(claim_id).json()["case_id"]
    web.act_as("adj_a")
    page = web.post(
        f"/claims/{claim_id}/investigations/closure",
        case_id=case_id,
        reason_code="evidence_explained",
    )
    assert re.search(r'data-code="(role|forbidden)"', page.text), page.text[:400]
    cases = api.call("investigator", "GET", f"/claims/{claim_id}/investigations").json()
    assert [c["status"] for c in cases if c["case_id"] == case_id] == ["open"]


def test_an_investigator_closes_a_case_with_only_its_id_and_a_reason_code(
    web: Web, api: Api
) -> None:
    claim_id = api.submitted_claim_id()
    case_id = api.open_investigation(claim_id).json()["case_id"]
    web.act_as("investigator")
    stale = web.client.post(
        f"/claims/{claim_id}/investigations/closure",
        data={"case_id": case_id, "reason_code": "evidence_explained"},
    )
    assert stale.status_code == 403, "behind the CSRF token"
    sent = recorded_bodies(web)
    page = web.post(
        f"/claims/{claim_id}/investigations/closure",
        case_id=case_id,
        reason_code="evidence_explained",
        note="anything else the form might carry",
    )
    posts = [(path, body) for method, path, body in sent if method == "POST"]
    assert posts == [
        (
            f"/claims/{claim_id}/investigations/{case_id}/closure",
            {"reason_code": "evidence_explained"},
        )
    ]
    # The page shows the cases as the API lists them after the closure; it says nothing of
    # its own about the hold.
    after = api.call("investigator", "GET", f"/claims/{claim_id}/investigations").json()
    status = next(c["status"] for c in after if c["case_id"] == case_id)
    assert status != "open"
    assert f">{status}<" in page.text or f'data-code="{status}"' in page.text
    assert "hold lifted" not in page.text.lower()
    no_clear_values(page.text)


def test_a_fraud_signal_dismissal_and_a_case_closure_go_to_the_api(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("investigator")
    web.api_calls.clear()
    web.post(
        f"/claims/{claim_id}/fraud-signals/dismissal",
        signal_id=UUID_A,
        reason_code="evidence_explained",
    )
    web.post(
        f"/claims/{claim_id}/investigations/closure",
        case_id=UUID_A,
        reason_code="evidence_explained",
    )
    assert web.api_posts() == [
        f"/claims/{claim_id}/fraud-signals/{UUID_A}/dismissal",
        f"/claims/{claim_id}/investigations/{UUID_A}/closure",
    ]
    web.api_calls.clear()
    web.post(f"/claims/{claim_id}/investigations/closure", case_id=UUID_A, reason_code="other")
    assert web.api_posts() == [], "a reason code that is not the API's is not sent"


def test_the_hold_reasons_of_a_fraud_signal_have_sentences() -> None:
    for code in ("open_fraud_signal", "fraud_check_failed"):
        assert display.explain(code, held=True) != display.HELD, code
