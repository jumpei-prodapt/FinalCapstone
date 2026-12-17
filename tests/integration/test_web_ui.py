"""The HTMX + Jinja web UI (ADR-151) against the real API in process.

The web app's HTTP client is the API's TestClient, so every page and every POST goes through
the API's authorisation as it would over the network. A fake API (httpx.MockTransport) shows
that the web UI decides nothing: it shows whatever the API answered.

Checked here: what each role sees; masking; the CSRF refusal on every POST, before any API
call; that a role that may not act is refused by the API; no clear canary value in any
rendered HTML; that every POST becomes one API POST; the session cookie and the headers.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.db import Database
from tests.support.api import Api
from tests.support.copilot import link_party, sign_in_others
from tests.support.forms import CANARIES, cl_30418_form
from web.main import SECURITY_HEADERS, SUGGESTED, create_app
from web.sessions import COOKIE

ROLES = {
    "intake": "intake_agent",
    "adj_a": "adjuster",
    "adj_b": "adjuster",
    "senior": "senior_adjuster",
    "manager": "claims_manager",
    "investigator": "investigator",
    "settlement": "settlement_service",
    "garage": "garage",
}
CSRF_FIELD = re.compile(r'name="csrf_token" value="([^"]+)"')


class Web:
    """A browser stand-in: one cookie jar, the CSRF token read from the page like a form."""

    def __init__(self, app: FastAPI) -> None:
        self.app = app
        self.client = TestClient(app, base_url="http://127.0.0.1")
        self.api_calls: list[tuple[str, str]] = []
        api = app.state.api
        real_call = api.call

        def recording(token: Any, method: str, path: str, **kw: Any) -> Any:
            self.api_calls.append((method, path))
            return real_call(token, method, path, **kw)

        api.call = recording

    def csrf(self, path: str = "/") -> str:
        page = self.client.get(path)
        found = CSRF_FIELD.search(page.text)
        assert found, "every page carries the session's CSRF token in its forms"
        return found.group(1)

    def act_as(self, user: str) -> None:
        reply = self.client.post(
            "/identity",
            data={"username": user, "csrf_token": self.csrf()},
            follow_redirects=False,
        )
        assert reply.status_code == 303, reply.text

    def post(self, path: str, **data: str) -> httpx.Response:
        return self.client.post(path, data={"csrf_token": self.csrf(), **data})

    def api_posts(self) -> list[str]:
        return [path for method, path in self.api_calls if method == "POST"]


def no_clear_values(html: str) -> None:
    leaked = sorted({c.data_class for c in CANARIES if c.value in html})
    assert not leaked, f"clear values in rendered HTML: {leaked}"


@pytest.fixture
def web(api: Api, db: Database) -> Web:
    sign_in_others(api, db)
    users = {name: {"role": role, "token": api.tokens[name]} for name, role in ROLES.items()}
    return Web(create_app(api_http=api.client, users=users))


Fake = Callable[[httpx.Request], httpx.Response]


def fake_web(answer: Fake, roles: dict[str, str] | None = None) -> Web:
    """The web UI in front of a fake API that answers every call with `answer`."""
    http = httpx.Client(base_url="http://api.test", transport=httpx.MockTransport(answer))
    users = {
        name: {"role": role, "token": f"token-{name}"}
        for name, role in (roles or {"adj_a": "adjuster", "garage": "garage"}).items()
    }
    return Web(create_app(api_http=http, users=users))


# --- session, identity and CSRF ---


def test_the_cookie_holds_only_an_opaque_id_and_is_httponly_and_samesite_strict(
    web: Web, api: Api
) -> None:
    first = web.client.get("/")
    cookie = first.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE}=")
    assert "httponly" in cookie.lower()
    assert "samesite=strict" in cookie.lower()
    web.act_as("adj_a")
    sid = web.client.cookies.get(COOKIE)
    assert sid, "the identity switch issues a session cookie"
    assert all(token not in (sid or "") for token in api.tokens.values())
    page = web.client.get("/")
    assert all(token not in page.text for token in api.tokens.values()), (
        "the API token never reaches the browser"
    )
    assert 'data-testid="acting-as">adj_a<' in page.text


def test_switching_identity_starts_a_new_session_id(web: Web) -> None:
    web.client.get("/")
    before = web.client.cookies.get(COOKIE)
    web.act_as("adj_a")
    after = web.client.cookies.get(COOKIE)
    assert before and after and before != after


def test_a_post_without_the_csrf_token_is_refused_before_any_api_call(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    payment_id = api.propose(claim_id, "150000.00").json()["payment_id"]
    web.act_as("adj_b")
    web.api_calls.clear()
    for path, data in (
        ("/identity", {"username": "manager"}),
        (f"/claims/{claim_id}/recommendation", {}),
        (f"/claims/{claim_id}/coverage", {}),
        (f"/claims/{claim_id}/copilot", {"question": "What is missing?"}),
        (f"/payments/{payment_id}/approve", {}),
    ):
        for bad in ({}, {"csrf_token": "not-the-token"}):
            reply = web.client.post(path, data={**data, **bad}, follow_redirects=False)
            assert reply.status_code == 403, path
            assert 'data-code="csrf"' in reply.text
    assert web.api_posts() == [], "a refused POST must not reach the API"
    assert api.payment(payment_id)["status"] == "proposed"
    page = web.client.get("/")
    assert 'data-testid="acting-as">adj_b<' in page.text, "a forged switch changed nothing"


def test_a_post_from_another_origin_is_refused_even_with_the_token(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    token = web.csrf()
    web.api_calls.clear()
    reply = web.client.post(
        f"/claims/{claim_id}/recommendation",
        data={"csrf_token": token},
        headers={"Origin": "https://evil.example"},
    )
    assert reply.status_code == 403
    assert web.api_posts() == []


def test_the_htmx_header_carries_the_csrf_token(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    token = web.csrf()
    reply = web.client.post(
        f"/claims/{claim_id}/recommendation",
        headers={"X-CSRF-Token": token, "HX-Request": "true"},
    )
    assert reply.status_code == 200
    assert web.api_posts() == [f"/claims/{claim_id}/recommendation"]


# --- what each role sees ---


def test_the_worklist_shows_the_claims_the_api_lists_for_the_role(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    page = web.client.get("/")
    assert f'href="/claims/{claim_id}"' in page.text
    assert "What to check" in page.text and "Next owner" in page.text
    web.api_calls.clear()
    web.client.get("/")
    assert not [p for _, p in web.api_calls if p.endswith("/audit")], (
        "the queue reads no audit trail: a role without it would leave a stopped attempt"
    )
    no_clear_values(page.text)

    web.act_as("settlement")
    refused = web.client.get("/")
    assert 'data-code="nothing_to_see"' in refused.text, "a 403 list is a fixed sentence"
    assert f'href="/claims/{claim_id}"' not in refused.text


def test_a_garage_sees_only_its_claim_without_identifiers(web: Web, api: Api) -> None:
    linked = api.submitted_claim_id()
    other = api.submitted_claim_id(cl_30418_form(claim_id="CL-30419", incident_date="2026-10-01"))
    link_party(api, linked, "garage")
    web.act_as("garage")
    page = web.client.get("/")
    assert f'href="/claims/{linked}"' in page.text
    assert f'href="/claims/{other}"' not in page.text
    detail = web.client.get(f"/claims/{linked}")
    assert 'data-testid="masked-identifiers"' not in detail.text, "a party gets the party view"
    no_clear_values(detail.text)
    refused = web.client.get(f"/claims/{other}")
    assert 'data-code="not_a_party"' in refused.text or 'data-code="claim_not_found"' in (
        refused.text
    )


def test_the_claim_page_shows_identifiers_masked_as_the_api_returns_them(
    web: Web, api: Api
) -> None:
    claim_id = api.submitted_claim_id()
    claim = api.call("adj_a", "GET", f"/claims/{claim_id}").json()
    web.act_as("adj_a")
    for tab in ("assessment", "coverage", "documents", "payments"):
        page = web.client.get(f"/claims/{claim_id}?tab={tab}")
        assert page.status_code == 200
        assert f'data-testid="tab-{tab}"' in page.text
        no_clear_values(page.text)
    page = web.client.get(f"/claims/{claim_id}")
    for token in (claim["policy_number"], claim["vehicle_reg"], claim["claimant"]["name"]):
        assert token in page.text, "identifiers are shown as the API's tokens"
    assert 'data-testid="waiting-on"' in page.text
    assert 'data-testid="next-actor">adjuster<' in page.text


def test_every_tab_partial_renders_without_clear_values(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    api.propose(claim_id, "150000.00")
    web.act_as("manager")
    for tab in ("assessment", "coverage", "documents", "payments"):
        part = web.client.get(f"/claims/{claim_id}/tab/{tab}", headers={"HX-Request": "true"})
        assert part.status_code == 200
        assert "<html" not in part.text, "a tab is a fragment for htmx"
        no_clear_values(part.text)


def test_a_tab_answer_marks_the_tab_it_shows(web: Web, api: Api) -> None:
    """Found in the browser walk: the bar kept the first tab marked after a switch."""
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    part = web.client.get(f"/claims/{claim_id}/tab/payments", headers={"HX-Request": "true"})
    assert part.status_code == 200
    assert 'id="claim-tabs"' in part.text, "the bar and the tab are swapped together"
    assert 'id="tab-payments" href=' in part.text
    assert part.text.count('aria-selected="true"') == 1
    marked = part.text.split('aria-selected="true"')[0].rsplit("<a ", 1)[1]
    assert 'id="tab-payments"' in marked


# --- the approval queue: the API decides ---


def test_the_queue_lists_a_proposed_payout_and_the_api_decides_each_approval(
    web: Web, api: Api
) -> None:
    claim_id = api.submitted_claim_id()
    payment_id = api.propose(claim_id, "150000.00").json()["payment_id"]

    web.act_as("adj_a")
    queue = web.client.get("/approvals")
    assert f'id="pay-{payment_id}"' in queue.text
    no_clear_values(queue.text)
    own = web.post(f"/payments/{payment_id}/approve", note="checked")
    assert 'data-code="self_approval"' in own.text, "the requester cannot approve (API)"

    web.act_as("garage")
    garage = web.post(f"/payments/{payment_id}/approve")
    assert 'data-code="role"' in garage.text, "a role with no authority is refused by the API"

    web.act_as("adj_b")
    done = web.post(f"/payments/{payment_id}/approve")
    assert 'data-code="approved"' in done.text
    assert api.payment(payment_id)["status"] == "approved"
    no_clear_values(done.text)


def test_an_amount_above_the_role_limit_is_refused_by_the_api(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    payment_id = api.propose(
        claim_id, "420000.00", excess_reason_code="supplementary_estimate"
    ).json()["payment_id"]
    web.act_as("adj_b")
    over = web.post(f"/payments/{payment_id}/approve")
    assert 'data-code="authority_limit"' in over.text
    web.act_as("senior")
    ok = web.post(f"/payments/{payment_id}/approve")
    assert 'data-code="approved"' in ok.text


def test_an_investigation_hold_shows_in_the_claim_header(web: Web, api: Api) -> None:
    claim_id, payment_id = api.approved_payment("150000.00")
    assert api.open_investigation(claim_id).status_code == 201
    api.execute(payment_id)  # the API holds it: open_investigation
    web.act_as("manager")
    page = web.client.get(f"/claims/{claim_id}?tab=payments")
    assert "open_investigation" in page.text
    no_clear_values(page.text)


# --- every POST goes to the API; the UI holds no decision logic ---


def test_every_web_post_is_one_api_post_to_the_matching_route(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    payment_id = api.propose(claim_id, "150000.00").json()["payment_id"]
    web.act_as("adj_b")
    for path, api_path, data in (
        (f"/claims/{claim_id}/recommendation", f"/claims/{claim_id}/recommendation", {}),
        (f"/claims/{claim_id}/coverage", f"/claims/{claim_id}/coverage", {}),
        (f"/payments/{payment_id}/approve", f"/payments/{payment_id}/approve", {}),
    ):
        token = web.csrf()
        web.api_calls.clear()
        web.client.post(path, data={"csrf_token": token, **data})
        assert web.api_posts() == [api_path], path


def test_the_ui_shows_what_the_api_answered_whoever_asks() -> None:
    """A fake API that approves for anyone: the web UI passes the garage's click through and
    shows the API's answer. It has no authority rule of its own to stop it."""
    seen: list[tuple[str, str, str]] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers.get("authorization", "")))
        return httpx.Response(200, json={"payment_id": "p", "status": "approved"})

    web = fake_web(answer)
    web.act_as("garage")
    payment_id = "0b9a7c8e-1d2f-4a3b-8c4d-5e6f7a8b9c0d"
    shown = web.post(f"/payments/{payment_id}/approve")
    assert 'data-code="approved"' in shown.text
    assert ("POST", f"/payments/{payment_id}/approve", "Bearer token-garage") in seen


def test_a_refusal_is_shown_as_the_apis_code_whatever_the_role_label_says() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"detail": "self_approval"})

    web = fake_web(answer, {"senior": "senior_adjuster"})
    web.act_as("senior")
    shown = web.post("/payments/0b9a7c8e-1d2f-4a3b-8c4d-5e6f7a8b9c0d/approve")
    assert 'data-code="self_approval"' in shown.text
    assert "(HTTP 403)" in shown.text


def test_a_typed_id_cannot_reach_another_api_route(web: Web) -> None:
    web.act_as("adj_a")
    web.api_calls.clear()
    assert web.client.get("/claims/..%2Fusers").status_code == 404
    assert web.post("/payments/not-a-uuid/approve").status_code == 400
    assert web.api_posts() == []


# --- rendering: escaping, copilot, headers ---


def test_text_from_the_api_is_escaped_never_live_html() -> None:
    payload = '<script>alert(1)</script><img src=x onerror="alert(2)">'

    def answer(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/claims/CL-30418":
            return httpx.Response(
                200,
                json={
                    "claim_id": "CL-30418",
                    "status": "in_review",
                    "incident_date": "2026-12-01",
                    "reported_date": "2026-12-02",
                    "incident_type": payload,
                },
            )
        if path.endswith("/copilot"):
            return httpx.Response(
                200,
                json={
                    "status": "completed",
                    "reason": None,
                    "answer": payload,
                    "citations": [],
                    "tool_calls": [],
                    "proposals": [],
                    "dropped_citations": 0,
                },
            )
        return httpx.Response(200, json=[])

    web = fake_web(answer)
    web.act_as("adj_a")
    page = web.client.get("/claims/CL-30418?tab=documents")
    assert "<script>alert(1)" not in page.text and "&lt;script&gt;" in page.text
    said = web.post("/claims/CL-30418/copilot", question="hello")
    assert "<img src=x" not in said.text and "&lt;img" in said.text


def test_a_suggested_question_only_fills_the_input(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    web.api_calls.clear()
    filled = web.client.get(f"/claims/{claim_id}/copilot/input?q=0")
    assert SUGGESTED[0] in filled.text and "<textarea" in filled.text
    assert web.api_calls == [], "filling the box sends nothing"


def test_a_held_copilot_answer_is_shown_as_held() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            202,
            json={
                "status": "held",
                "reason": "llm_unavailable",
                "answer": None,
                "citations": [],
                "tool_calls": [],
                "proposals": [],
                "dropped_citations": 0,
            },
        )

    web = fake_web(answer)
    web.act_as("adj_a")
    shown = web.post("/claims/CL-30418/copilot", question="What is missing?")
    assert 'data-code="llm_unavailable"' in shown.text


def test_every_page_carries_the_csp_and_loads_scripts_from_self_only(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    for path in ("/", f"/claims/{claim_id}", "/approvals"):
        page = web.client.get(path)
        for name, value in SECURITY_HEADERS.items():
            assert page.headers.get(name) == value, (path, name)
        assert page.headers["cache-control"] == "no-store"
        sources = re.findall(r'<script[^>]*src="([^"]+)"', page.text)
        assert sources == ["/static/htmx.min.js"], sources
        assert "<script>" not in page.text and " hx-on" not in page.text
        assert "style=" not in page.text, "the CSP allows no inline style"
    config = re.search(r'name="htmx-config" content=\'([^\']+)\'', web.client.get("/").text)
    assert config and json.loads(config.group(1))["allowEval"] is False
    assert web.client.get("/static/htmx.min.js").status_code == 200


def test_the_unreachable_api_is_a_fixed_message() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused to secret-host")

    web = fake_web(answer)
    web.act_as("adj_a")
    page = web.client.get("/")
    assert 'data-code="api_unreachable"' in page.text
    assert "secret-host" not in page.text
