"""The conditions of the independent review of ADR-151 (Fable, relayed by the PM session),
each with a test. mypy and bandit look at app/ and harness/ only, so these tests stand in
for them on web/: no clear value in pages or logs, no rejection wording, no decision logic,
and the input, error and session rules below.

The double-submission key and the GET sweep are in test_web_screens.py.
"""

from __future__ import annotations

import inspect
import json
import logging
import re
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from app.db import Database
from app.schemas import POLICY_CLAUSE_PATTERN
from tests.integration.test_web_ui import ROLES, Web, fake_web, no_clear_values
from tests.support.api import Api
from tests.support.copilot import link_party, sign_in_others
from tests.support.forms import CANARIES, canary
from tests.support.recommendation import REJECTION
from web import claim_screens, core
from web.api import safe_path
from web.core import CLAUSE, Ui
from web.main import create_app
from web.sessions import COOKIE

WEB = Path(__file__).resolve().parents[2] / "web"
TEMPLATES = sorted((WEB / "templates").rglob("*.html"))
SOURCES = sorted(p for p in WEB.glob("*.py"))


@pytest.fixture
def web(api: Api, db: Database) -> Web:
    sign_in_others(api, db)
    users = {name: {"role": role, "token": api.tokens[name]} for name, role in ROLES.items()}
    return Web(create_app(api_http=api.client, users=users))


def body_text(html: str) -> str:
    """What a reader sees: tags, attributes and Jinja-free comments removed."""
    return re.sub(r"<[^>]+>", " ", html)


# --- path elements: checked before they go into an API path ---


@pytest.mark.parametrize(
    "path",
    [
        "/claims/../users",
        "/claims/CL-30418/clauses/..",
        "/claims/CL-30418/clauses/.",
        "/claims/CL-30418/x%2F..",
        "/claims//payments",
        "claims/CL-30418",
        "/claims/CL-30418?next=/admin",
        "/claims/CL-30418#frag",
        "/documents/a b",
    ],
)
def test_the_api_client_refuses_a_path_that_could_climb_to_another_route(path: str) -> None:
    calls: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        calls.append(request.url.path)
        return httpx.Response(200, json={})

    web = fake_web(answer)
    assert not safe_path(path)
    reply = web.app.state.api.get("token", path)
    assert reply.code == "invalid_input" and calls == []


def test_ordinary_api_paths_pass_the_check() -> None:
    for path in (
        "/claims",
        "/claims/CL-30418/payments",
        "/claims/CL-30418/clauses/OD-2.1",
        "/payments/0b9a7c8e-1d2f-4a3b-8c4d-5e6f7a8b9c0d/approve",
        "/monitoring/ai?hours=24",
    ):
        assert safe_path(path), path


def test_a_cited_clause_of_dots_never_reaches_the_api(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    web.api_calls.clear()
    for clause in ("..", ".", "OD-..", "od-1", "OD-1/../x"):
        shown = web.client.get(f"/claims/{claim_id}/cited", params={"clause": clause})
        assert shown.status_code == 400, clause
    assert web.api_calls == []


def test_the_clause_pattern_is_the_apis() -> None:
    assert CLAUSE.pattern == POLICY_CLAUSE_PATTERN


# --- Host and Origin ---


def test_a_request_for_another_host_is_refused(web: Web) -> None:
    rebound = TestClient(web.app, base_url="http://attacker.example")
    assert rebound.get("/").status_code == 400
    assert web.client.get("/").status_code == 200
    local = TestClient(web.app, base_url="http://localhost:8700")
    assert local.get("/").status_code == 200


def test_a_post_with_origin_null_is_refused_before_any_api_call(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    token = web.csrf()
    web.api_calls.clear()
    reply = web.client.post(
        f"/claims/{claim_id}/recommendation",
        data={"csrf_token": token},
        headers={"Origin": "null"},
    )
    assert 'data-code="csrf"' in reply.text and web.api_calls == []


def test_the_csrf_token_is_compared_in_constant_time() -> None:
    assert "secrets.compare_digest(" in inspect.getsource(Ui.csrf_ok)


# --- the session and the identity switch ---


def test_the_cookie_has_a_name_of_its_own() -> None:
    """Cookies are not kept apart by port: the name must not clash with the workbench's or
    any other app's on 127.0.0.1."""
    assert COOKIE == "claims_copilot_htmx_sid"


def test_identity_takes_a_listed_user_name_and_never_a_token(web: Web, api: Api) -> None:
    web.act_as("adj_a")
    token = web.csrf()
    as_token = web.client.post(
        "/identity",
        data={"username": api.tokens["manager"], "csrf_token": token},
        follow_redirects=False,
    )
    assert as_token.status_code == 400 and 'data-code="no_identity"' in as_token.text
    with_token = web.client.post(
        "/identity",
        data={"username": "adj_b", "token": api.tokens["manager"], "csrf_token": web.csrf()},
        follow_redirects=False,
    )
    assert with_token.status_code == 303
    page = web.client.get("/")
    assert 'data-testid="acting-as">adj_b<' in page.text, "the extra token field is ignored"
    assert api.tokens["manager"] not in page.text


def test_the_session_id_changes_on_every_identity_switch(web: Web) -> None:
    seen = set()
    for user in ("adj_a", "adj_b", "adj_a"):
        web.act_as(user)
        seen.add(web.client.cookies.get(COOKIE))
    assert len(seen) == 3


# --- htmx: no history cache, no-store on fragments ---


def test_htmx_keeps_no_page_in_local_storage(web: Web) -> None:
    page = web.client.get("/").text
    config = re.search(r'name="htmx-config" content=\'([^\']+)\'', page)
    assert config and json.loads(config.group(1))["historyCacheSize"] == 0
    assert 'hx-history="false"' in page
    for template in TEMPLATES:
        assert "hx-push-url" not in template.read_text("utf-8"), template.name


def test_a_fragment_is_no_store_too(web: Web, api: Api) -> None:
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    part = web.client.get(f"/claims/{claim_id}/tab/payments", headers={"HX-Request": "true"})
    assert part.headers["cache-control"] == "no-store"
    answer = web.post(f"/claims/{claim_id}/recommendation")
    assert answer.headers["cache-control"] == "no-store"


# --- errors: fixed sentences only ---


def test_a_422_does_not_echo_the_input(web: Web, api: Api) -> None:
    value = canary("personal.name")
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")
    shown = web.client.get(f"/claims/{claim_id}/copilot/input", params={"q": value})
    assert shown.status_code == 422 and 'data-code="invalid_input"' in shown.text
    assert value not in shown.text


def test_a_404_does_not_echo_the_path(web: Web) -> None:
    value = canary("personal.phone")
    shown = web.client.get(f"/no-such-page/{value}")
    assert shown.status_code == 404 and 'data-code="page_not_found"' in shown.text
    assert value not in shown.text


def test_a_500_is_a_fixed_sentence_with_nothing_in_the_log(
    web: Web, api: Api, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    value = canary("financial.account")
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")

    def broken(*_args: object, **_kwargs: object) -> str:
        raise RuntimeError(f"broken for {value}")

    monkeypatch.setattr("web.display.waiting_on", broken)
    with caplog.at_level(logging.DEBUG):
        shown = web.client.get(f"/claims/{claim_id}")
    assert shown.status_code == 500 and 'data-code="internal_error"' in shown.text
    assert value not in shown.text and "RuntimeError" not in shown.text
    assert value not in caplog.text and "Traceback" not in caplog.text


# --- Jinja: autoescape fixed on, every attribute quoted ---


def test_autoescape_is_fixed_on() -> None:
    env = core.environment()
    assert env.autoescape is True
    assert env.from_string("{{ x }}").render(x="<b>") == "&lt;b&gt;"


def test_no_template_marks_a_value_safe_or_leaves_an_attribute_unquoted() -> None:
    unquoted = re.compile(r"\s[A-Za-z_:][\w:.-]*\s*=\s*\{[{%]")
    for template in TEMPLATES:
        text = template.read_text("utf-8")
        assert "|safe" not in text.replace(" ", ""), template.name
        assert "autoescape false" not in text, template.name
        assert not unquoted.search(text), f"{template.name}: an attribute value is unquoted"


# --- the copilot panel: text only, fixed sentences for holds, known or not ---


@pytest.mark.parametrize(
    "reason", ["wording_withheld", "copilot_time_budget", "a reason never seen"]
)
def test_any_hold_reason_is_shown_with_the_fixed_hold_sentence(reason: str) -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            202, json={"status": "held", "reason": reason, "answer": "partial <b>text</b>"}
        )

    web = fake_web(answer)
    web.act_as("adj_a")
    shown = web.post("/claims/CL-30418/copilot", question="What is missing?")
    code = reason if re.fullmatch(r"[a-z_]+", reason) else "unrecognised_code"
    assert f'data-code="{code}"' in shown.text
    assert "Held: the stage ran but gave no usable answer" in shown.text
    assert "partial" not in shown.text, "a held answer's text is never drawn"


def test_the_model_text_is_drawn_as_escaped_text_only() -> None:
    value = canary("personal.name")

    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "answer": f'<a href="javascript:alert(1)">{value}</a>',
                "citations": [],
                "proposals": [],
                "dropped_citations": 0,
            },
        )

    web = fake_web(answer)
    web.act_as("adj_a")
    shown = web.post("/claims/CL-30418/copilot", question="q")
    assert '<a href="javascript' not in shown.text and "&lt;a href=" in shown.text


# --- roles the web UI does not know (ai_ops, ADR-152) ---


def test_an_unknown_role_in_the_user_list_does_not_break_a_page() -> None:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, json={"detail": "role"})

    web = fake_web(answer, {"ops": "ai_ops", "adj_a": "adjuster"})
    menu = web.client.get("/").text
    assert 'data-user="ops"' in menu and "ai_ops" in menu
    web.act_as("ops")
    for path in ("/", "/approvals"):
        page = web.client.get(path)
        assert page.status_code == 200, path
        assert 'data-code="nothing_to_see"' in page.text, path
    claim = web.client.get("/claims/CL-30418")
    assert claim.status_code == 200 and 'data-code="nothing_to_see"' in claim.text


def test_a_claim_the_api_refuses_shows_the_fixed_sentence_only() -> None:
    """A role no list names (ai_ops, ADR-152) opening a claim by URL: no tabs, no Copilot
    panel, no staff controls, only the fixed sentence. Decided by the API's 403, not by
    a role list in web/."""
    seen: list[str] = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        return httpx.Response(403, json={"detail": "role"})

    web = fake_web(answer, {"ops": "ai_ops"})
    web.act_as("ops")
    seen.clear()
    page = web.client.get("/claims/CL-30418?tab=payments")
    assert 'data-code="nothing_to_see"' in page.text
    for control in (
        'role="tablist"',
        'data-testid="copilot-panel"',
        '<form method="post" action="/claims',
    ):
        assert control not in page.text, control
    assert seen == ["/claims/CL-30418"], "nothing else is asked once the claim is refused"


# --- pages and logs carry no clear value and no rejection wording ---


def test_a_walk_through_every_screen_leaks_nothing_and_rejects_nothing(
    web: Web, api: Api, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        claim_id, payment_id = api.approved_payment("150000.00")
        link_party(api, claim_id, "garage")
        pages: list[str] = []
        for user in ("adj_a", "adj_b", "senior", "manager", "investigator", "settlement"):
            web.act_as(user)
            pages += [web.client.get("/").text, web.client.get("/approvals").text]
            pages.append(web.client.get(f"/claims/{claim_id}").text)
            for tab in claim_screens.TABS:
                pages.append(web.client.get(f"/claims/{claim_id}/tab/{tab}").text)
            for screen in ("/intake", "/fraud", "/security", "/monitoring"):
                pages.append(web.client.get(screen).text)
            pages.append(web.client.get(f"/claims/{claim_id}/trace?reads=1").text)
            pages.append(web.post(f"/claims/{claim_id}/recommendation").text)
            pages.append(web.post(f"/payments/{payment_id}/approve").text)
            pages.append(web.post("/claims/CL-30418/copilot", question="What is missing?").text)
        web.act_as("adj_a")
        pages.append(web.post(f"/claims/{claim_id}/payee", use_scenario="on").text)
        web.act_as("adj_b")
        pages.append(
            web.post(
                f"/claims/{claim_id}/payee/verification",
                version="2",
                channel="phone_on_file",
                outcome="confirmed",
                use_scenario_digits="on",
            ).text
        )
        web.act_as("senior")
        pages.append(
            web.post(f"/claims/{claim_id}/payee/decide", version="2", decision="send_back").text
        )
        pages.append(web.client.get("/approvals").text)
        web.act_as("manager")
        pages.append(web.post("/fraud/batch", what="fraud-check").text)
        pages.append(web.client.get("/security").text)
        web.act_as("garage")
        pages.append(web.client.get(f"/claims/{claim_id}").text)
    for html in pages:
        no_clear_values(html)
        found = REJECTION.search(body_text(html).lower())
        assert found is None, f"rejection wording on a page: {found and found.group(0)}"
    leaked = sorted({c.data_class for c in CANARIES if c.value in caplog.text})
    assert not leaked, f"clear values in the logs: {leaked}"


# --- no decision logic in web/ ---


def test_web_imports_nothing_from_the_app() -> None:
    """The web process is an HTTP client: no rule, schema or service of app/ runs in it."""
    for source in SOURCES:
        text = source.read_text("utf-8")
        assert not re.search(r"^\s*(from|import)\s+app\b", text, re.MULTILINE), source.name


def test_web_names_no_role_and_no_amount_limit() -> None:
    """Who may do what and the authority limits are the API's: no role name or rupee limit
    is written into a screen, a template or a helper."""
    roles = (
        "adjuster",
        "senior_adjuster",
        "claims_manager",
        "committee",
        "investigator",
        "settlement_service",
        "garage",
        "claimant",
        "injury_handler",
        "intake_agent",
    )
    for path in [*SOURCES, *TEMPLATES]:
        text = path.read_text("utf-8")
        # The one exception: display.STATUS_WAITING and waiting_on, the "next to act" label
        # (W266). It names a role to show, and decides nothing: the API refuses anyone else.
        text = re.sub(r"STATUS_WAITING: [\s\S]*?return STATUS_WAITING\.get\([^\n]*\n", "", text)
        # Not a role: "claimant" as the key of the first-notice body's nested object, the
        # API's field name for the caller's details (POST /claims).
        text = text.replace('"claimant": {', "")
        code = re.sub(r'"""[\s\S]*?"""|#.*|\{#[\s\S]*?#\}', "", text)
        for role in roles:
            assert f'"{role}"' not in code and f"'{role}'" not in code, (path.name, role)
        assert not re.search(r"\b(200000|500000|1000000)\b", code), path.name


def test_an_api_code_that_reads_as_a_rejection_gets_a_label_and_keeps_its_code() -> None:
    """The audit outcome "denied", a payment "rejected" by an approver, a payee change
    "declined": none is the system turning a claim down, but on screen each gets a label;
    the attribute keeps the API's code."""

    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/audit/security-events":
            row = {"seq": 1, "actor": "adj_a", "action": "payment.approve", "outcome": "denied"}
            return httpx.Response(200, json=[row])
        if request.url.path == "/claims":
            return httpx.Response(200, json=[{"claim_id": "CL-30418", "status": "in_review"}])
        return httpx.Response(403, json={"detail": "declined"})

    web = fake_web(answer)
    web.act_as("adj_a")
    for html in (web.client.get("/security").text, web.client.get("/claims/CL-30418").text):
        assert REJECTION.search(body_text(html).lower()) is None
    assert "stopped" in web.client.get("/security").text
    assert 'data-code="declined"' in web.client.get("/claims/CL-30418").text
    assert core.display.label("rejected") == "not_approved"
    assert core.display.label("CL-30418") == "CL-30418"


def test_web_writes_no_log_of_its_own() -> None:
    """AGENTS.md: logging only through app.observability.log_event, and web/ imports nothing
    from app/. So the web process logs nothing itself; a page it cannot draw is the fixed
    500 sentence (W264)."""
    for source in SOURCES:
        text = source.read_text("utf-8")
        assert not re.search(r"^\s*(import logging|from logging\b)", text, re.MULTILINE), (
            source.name
        )
        assert "getLogger" not in text and "print(" not in text, source.name
