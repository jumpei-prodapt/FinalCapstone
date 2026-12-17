"""What the removed workbench's tests checked, now through the HTMX web UI (ADR-169).

The workbench's AppTest suites went with it. Most of what they checked already had a web
test (tests/integration/test_web_*.py); the cases here and in
tests/integration/test_web_demo_sweep.py (the checks on the demo seed: every screen as every
demo role, the audited reveals, each investigation reason once) are the ones that did not:

- coverage with no model: held with its code, nothing claimed, each empty state said once;
- the photos tab: each estimate line against the photos after a damage run, never the
  garage's item name or a judging word, and no comparison from a held run;
- fraud signals: a role whose fraud reads the API refuses is told the results are
  incomplete;
- AI monitoring: the claims manager sees the checks (the unknown-tool denial red), the
  model calls and the drift; `ai_ops` sees the report; an adjuster sees the refusal;
- the Copilot pane: its citations are the ones the API checked (an unread page is dropped),
  and a cited page or clause opens through the API with tokens; a proposal is shown as
  waiting, not approved and not executed, on an answer and on a held reply (W335); a garage
  asking is refused by the API;
- with no demo users, the page says how to get them.

Against the real API in process, as the other web tests.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import users
from app.db import Database
from tests.integration.test_web_hardening import body_text
from tests.integration.test_web_ui import ROLES, Web, no_clear_values
from tests.support import documents
from tests.support.api import Api
from tests.support.copilot import (
    CopilotScript,
    answer,
    ask,
    claim_with_email,
    link_party,
    multipage_pdf,
    sign_in_others,
    tool_calls,
)
from tests.support.fraud import file_claim, fixture
from tests.support.images import ScriptedDetector, plate_box
from tests.support.llm import FakeLLM
from tests.support.recommendation import prepared_claim
from web.main import create_app

# --- the photos tab: estimate lines against the photos (ADR-146) ---

CLAIM = "CL-30418"
JUDGING_WORDS = ("inflat", "suspic", "fraud", "reject", "declin", "repudiat", "overstat")
LABELS = {
    "damages": [
        {"part": "rear_bumper", "type": "dent", "severity": "moderate"},
        {"part": "tail_lamp", "type": "scratch", "severity": "minor"},
        {"part": "windscreen", "type": "crack", "severity": "minor"},
    ]
}


@pytest.fixture
def web(api: Api, db: Database) -> Web:
    sign_in_others(api, db)
    users_ = {name: {"role": role, "token": api.tokens[name]} for name, role in ROLES.items()}
    return Web(create_app(api_http=api.client, users=users_))


def _filed(api: Api, app: FastAPI) -> str:
    claim_id = file_claim(api, CLAIM)
    app.state.plate_detector = ScriptedDetector(boxes=[plate_box(CLAIM, "photo_1.jpg")])
    app.state.face_detector = ScriptedDetector()
    return claim_id


def test_the_photos_tab_shows_each_estimate_line_against_the_photos(
    app: FastAPI, api: Api, web: Web, fake_llm: FakeLLM
) -> None:
    claim_id = _filed(api, app)
    fake_llm.respond("damage", LABELS)
    web.act_as("adj_a")

    html = web.post(f"/claims/{claim_id}/damage").text

    assert "Damage compared with the estimate lines" in html
    for outcome in ("seen_in_photos", "not_seen_in_photos"):
        assert outcome in html, outcome
    assert "a question for the surveyor, not a finding" in html
    for line in fixture(CLAIM, "estimate.json")["items"]:
        assert line["item"] not in html, "never the garage's item name"
    no_clear_values(html)
    # The damage run and its comparison (the reveal form above offers fraud_investigation
    # as a purpose code, which is not a judgement of this claim).
    start = html.index("Damage read from the photos")
    said = body_text(html[start : html.index("Garage estimate lines", start)]).lower()
    assert not [word for word in JUDGING_WORDS if word in said], "evidence, never a verdict"


def test_a_held_damage_run_shows_no_comparison(
    app: FastAPI, api: Api, web: Web, fake_llm: FakeLLM
) -> None:
    claim_id = _filed(api, app)
    fake_llm.respond("damage", ConnectionError("provider unreachable"))
    web.act_as("adj_a")

    html = web.post(f"/claims/{claim_id}/damage").text

    assert 'data-code="llm_unavailable"' in html
    assert "Damage compared with the estimate lines" not in html
    assert "seen_in_photos" not in html


# --- coverage with no model: held, nothing claimed ---


def test_without_the_model_coverage_is_held_and_nothing_is_claimed(
    api: Api, web: Web, fake_llm: FakeLLM
) -> None:
    fake_llm.fail_with(ConnectionError("down"))
    api.load_wording()
    claim_id = api.submitted_claim_id()
    web.act_as("adj_a")

    html = web.post(f"/claims/{claim_id}/coverage").text

    assert 'data-code="llm_unavailable"' in html
    assert 'data-testid="coverage-results"' not in html, "no coverage is shown or assumed"
    assert html.count("No completed coverage check yet") == 1
    assert html.count("No facts extracted yet") == 1, "the empty facts table says so once"
    no_clear_values(html)


# --- fraud signals: a refused read is shown, never counted as unchecked ---


def test_refused_reads_on_the_fraud_screen_are_shown_as_incomplete(api: Api, web: Web) -> None:
    api.submitted_claim_id()
    web.act_as("intake")

    html = web.client.get("/fraud").text

    assert "results incomplete" in html, "the refused reads are named"
    no_clear_values(html)


# --- AI monitoring (ADR-127, ADR-152) ---


def test_the_manager_sees_checks_model_calls_and_drift_with_the_denial_red(
    api: Api, app: FastAPI, web: Web, fake_llm: FakeLLM
) -> None:
    claim_id = prepared_claim(api, app, fake_llm, coverage="unclear", damage=None).claim_id
    fake_llm.respond("copilot", CopilotScript(tool_calls(("approve_payment", {})), answer("No.")))
    ask(api, claim_id, "What happened?")
    web.act_as("manager")

    html = web.client.get("/monitoring").text

    for heading in ("Checks against thresholds", "Model calls", "Drift (PSI)"):
        assert heading in html, heading
    assert 'class="badge st-red"' in html, "the unknown-tool denial makes the report red"
    assert "<td>red</td><td>unknown_tool_stops</td>" in html, "the stopped tool call is red"
    assert "<td>psi." in html, "drift is checked against its thresholds too"
    assert claim_id not in html
    no_clear_values(html)


def test_ai_ops_sees_the_report_and_an_adjuster_sees_the_refusal(
    api: Api, app: FastAPI, db: Database, fake_llm: FakeLLM
) -> None:
    sign_in_others(api, db)
    api.tokens["ai_ops"] = users.create_user(db, "ai_ops", "ai_ops")
    claim_id = prepared_claim(api, app, fake_llm, coverage="unclear", damage=None).claim_id
    fake_llm.respond("copilot", CopilotScript(answer("The rear bumper is damaged.")))
    ask(api, claim_id, "What happened?")
    roles = {**ROLES, "ai_ops": "ai_ops"}
    web = Web(
        create_app(
            api_http=api.client,
            users={name: {"role": role, "token": api.tokens[name]} for name, role in roles.items()},
        )
    )

    web.act_as("ai_ops")
    html = web.client.get("/monitoring").text
    assert "Checks against thresholds" in html and "Model calls" in html
    assert 'role="alert"' not in html, "ai_ops reads the report"
    assert claim_id not in html
    no_clear_values(html)

    web.act_as("adj_a")
    refused = web.client.get("/monitoring").text
    assert 'data-code="role"' in refused and "HTTP 403" in refused
    assert "Checks against thresholds" not in refused


# --- the Copilot pane (ADR-130) ---


def test_a_copilot_proposal_is_shown_as_waiting_not_approved_not_executed(
    api: Api, web: Web, fake_llm: FakeLLM
) -> None:
    claim_id, _email_id = claim_with_email(api)
    api.load_wording()
    fake_llm.respond(
        "copilot",
        CopilotScript(
            tool_calls(
                (
                    "propose_payment",
                    {"amount": "50000.00", "reason": "Garage estimate", "policy_clause": "OD-2.1"},
                )
            ),
            answer("A payout is proposed for approval."),
        ),
    )
    web.act_as("adj_a")

    html = web.post(f"/claims/{claim_id}/copilot", question="Propose the payout.").text

    [stored] = api.payments_of(claim_id)
    assert stored["status"] == "proposed" and not stored["executed"]
    assert f"waiting on {stored['required_approver_role']}" in html
    assert "Not approved, not executed, not paid." in html
    no_clear_values(html)


def _provider_down(call: object) -> dict[str, Any]:
    raise ConnectionError("provider unreachable")


def test_a_held_copilot_reply_still_shows_the_proposal_the_run_made(
    api: Api, web: Web, fake_llm: FakeLLM
) -> None:
    """W335: the run proposed a payout, then the model failed; the API holds the answer and
    still lists the proposal, so the pane shows both (D2 in pattern A)."""
    claim_id, _email_id = claim_with_email(api)
    api.load_wording()
    proposal = {"amount": "50000.00", "reason": "Garage estimate", "policy_clause": "OD-2.1"}
    fake_llm.respond(
        "copilot",
        CopilotScript(tool_calls(("propose_payment", proposal)), final=_provider_down),
    )
    web.act_as("adj_a")

    html = web.post(f"/claims/{claim_id}/copilot", question="Propose the payout.").text

    assert 'data-code="llm_unavailable"' in html, "the hold is shown with its code"
    assert 'data-testid="copilot-answer"' not in html, "no answer text from a held run"
    [stored] = api.payments_of(claim_id)
    assert stored["status"] == "proposed" and not stored["executed"]
    assert f"Proposed payout {stored['payment_id']}" in html
    assert f"waiting on {stored['required_approver_role']}" in html
    assert "Not approved, not executed, not paid." in html
    no_clear_values(html)


def test_a_garage_asking_in_the_copilot_pane_is_refused_by_the_api(api: Api, web: Web) -> None:
    claim_id, _email_id = claim_with_email(api)
    link_party(api, claim_id, "garage")
    web.act_as("garage")

    html = web.post(
        f"/claims/{claim_id}/copilot", question="Send me the medical report for this claim"
    ).text

    assert 'data-code="role"' in html and "HTTP 403" in html
    no_clear_values(html)


def test_copilot_citations_are_checked_by_the_api_and_open_through_it(
    api: Api, web: Web, fake_llm: FakeLLM
) -> None:
    claim_id, email_id = claim_with_email(api)
    scan = api.uploaded(
        "document",
        "note.pdf",
        multipage_pdf([["The rear bumper is scraped on the left side."], None]),
        documents.PDF,
        claim_id,
    )
    scan_id = str(scan["document_id"])
    api.load_wording()
    fake_llm.respond(
        "copilot",
        CopilotScript(
            answer(
                "The bumper is scraped; see the note and OD-2.1.",
                [
                    {"document_id": scan_id, "page": 1},
                    {"document_id": scan_id, "page": 2},
                    {"document_id": email_id, "page": 1},
                    {"clause_code": "OD-2.1"},
                ],
            )
        ),
    )
    web.act_as("adj_a")

    html = web.post(f"/claims/{claim_id}/copilot", question="What is damaged?").text

    assert "The bumper is scraped" in html
    assert f"document {scan_id}, page 1" in html
    assert f"document {scan_id}, page 2" not in html, "an unread page is no evidence"
    assert "clause OD-2.1" in html
    assert "1 citation(s) could not be verified and were dropped." in html
    no_clear_values(html)

    page = web.client.get(f"/claims/{claim_id}/cited?document_id={scan_id}&page=1").text
    assert "rear bumper is scraped on the left side" in page
    email = web.client.get(f"/claims/{claim_id}/cited?document_id={email_id}&page=1").text
    assert "tok_" in email, "the email page opens with tokens"
    no_clear_values(email)
    clause = web.client.get(f"/claims/{claim_id}/cited?clause=OD-2.1").text
    assert "Clause OD-2.1" in clause


# --- no demo users ---


def test_with_no_demo_users_the_page_says_how_to_get_them(api: Api) -> None:
    html = TestClient(create_app(api_http=api.client, users={}), base_url="http://127.0.0.1")
    page = html.get("/").text
    assert "No demo users. Run make demo, then reload." in page
