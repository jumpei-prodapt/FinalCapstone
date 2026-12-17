"""What the removed workbench's tests checked, now through the HTMX web UI (ADR-169).

The workbench's AppTest suites went with it. Most of what they checked already had a web
test (tests/integration/test_web_*.py); the cases here are the ones that did not:

- every web screen as every role the demo seed creates, on the demo's own data: no clear
  value, no rejection wording, every refusal or hold shown with its code, no server error;
- the reveals: an entitled photo or bank-detail reveal writes an audit row, an investigator
  with no open case on the claim is refused with `entitlement` and the refusal is audited;
- coverage with no model: held with its code, nothing claimed, each empty state said once;
- the photos tab: each estimate line against the photos after a damage run, never the
  garage's item name or a judging word, and no comparison from a held run;
- fraud signals: a role whose fraud reads the API refuses is told the results are
  incomplete; each investigation reason is listed once, with every stage it came from;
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

import os
import re
import secrets
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import pytest
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app import audit, users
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
from tests.support.recommendation import REJECTION, prepared_claim
from web import claim_screens
from web.main import create_app

CASE_CLAIM = "CL-30502"  # the seeded demo's open investigation (photo reuse with CL-30418)
SERVER_ERROR = "Something went wrong"


# --- the demo seed on a fresh app ---


@dataclass
class Demo:
    http: TestClient
    tokens: dict[str, str]
    db: Database

    def web(self) -> Web:
        from scripts.demo import seed

        roles = seed.USERS.items()
        users_ = {name: {"role": role, "token": self.tokens[name]} for name, role in roles}
        return Web(create_app(api_http=self.http, users=users_))

    def audit_rows(self, claim_id: str) -> list[Any]:
        return audit.events(self.db, claim_id)


@pytest.fixture(scope="module")
def demo(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Demo]:
    """The loaders of scripts/demo/seed.py on a fresh app, then fraud checks, an open
    investigation on CL-30502 and the recommendations, so the screens show filled tables.
    No model: every model stage is held."""
    from app.config import Settings
    from app.main import create_app as create_api
    from app.models import Base
    from scripts.demo import seed
    from tests.support.llm import FakeEmbedder

    with pytest.MonkeyPatch.context() as patch:
        patch.delenv("OPENAI_API_KEY", raising=False)
        url = os.environ.get("TEST_DATABASE_URL") or (
            f"sqlite:///{tmp_path_factory.mktemp('web-sweep') / 'sweep.db'}"
        )
        settings = Settings(
            database_url=url,
            token_pepper=secrets.token_urlsafe(32),
            vault_key=Fernet.generate_key().decode(),
        )
        application = create_api(settings)
        db = application.state.db
        Base.metadata.drop_all(db.engine)
        Base.metadata.create_all(db.engine)
        application.state.llm_transport = FakeLLM()
        application.state.embedder = FakeEmbedder()
        tokens = {name: users.create_user(db, name, role) for name, role in seed.USERS.items()}
        with TestClient(application, raise_server_exceptions=False) as http:
            client = seed.Client(http, tokens)
            seed.load_reference(client)
            claims = sorted(p.name for p in (seed.FIXTURES / "claims").iterdir() if p.is_dir())
            filed = {claim: seed.file_claim(client, claim) for claim in claims}
            seed.attach_cl_30418_documents(client, filed["CL-30418"])
            filed[seed.INJURY_CLAIM] = seed.file_injury_claim(client)
            seed.approve_payout_before_payee_change(client, filed[seed.PAYEE_CLAIM])
            for claim_id in sorted(set(filed.values())):
                client.call("adjuster_a", "POST", f"/claims/{claim_id}/fraud-check")
            client.call(
                "investigator",
                "POST",
                f"/claims/{CASE_CLAIM}/investigations",
                json_body={"reason_code": "photo_reuse"},
            )
            for claim_id in sorted(set(filed.values())):
                client.call("adjuster_a", "POST", f"/claims/{claim_id}/recommendation")
            yield Demo(http, tokens, db)
        db.engine.dispose()


# --- every screen as every role ---

ALERT = re.compile(r'<div class="msg (?:error|warn)" role="alert"( data-code="[^"]*")?')


def check_page(html: str, where: str) -> None:
    no_clear_values(html)
    found = REJECTION.search(body_text(html).lower())
    assert found is None, f"{where}: rejection wording {found and found.group(0)!r}"
    assert SERVER_ERROR not in html and "Traceback" not in html, f"{where}: a server error"
    for match in ALERT.finditer(html):
        assert match.group(1) and match.group(1) != ' data-code=""', f"{where}: alert w/o code"


def _seed_users() -> list[str]:
    from scripts.demo import seed

    return sorted(seed.USERS)


@pytest.mark.parametrize("user", _seed_users())
def test_every_web_screen_as_every_demo_role(demo: Demo, user: str) -> None:
    web = demo.web()
    web.act_as(user)
    claim = "CL-30418"
    gets = ["/", "/claims", "/approvals", "/investigations", "/intake", "/fraud", "/security"]
    gets += ["/monitoring", f"/claims/{claim}", f"/claims/{claim}/trace?reads=1"]
    gets += [f"/claims/{claim}/tab/{tab}" for tab in claim_screens.TABS]
    gets += [f"/claims/{CASE_CLAIM}", f"/claims/{CASE_CLAIM}/tab/investigation"]
    for path in gets:
        reply = web.client.get(path)
        assert reply.status_code < 500, f"{user} {path}: HTTP {reply.status_code}"
        check_page(reply.text, f"{user} {path}")
    asked = web.post(f"/claims/{claim}/copilot", question="What is missing for this claim?")
    assert asked.status_code < 500
    check_page(asked.text, f"{user} copilot")
    assert "data-code=" in asked.text, "no model here: the answer is held or refused, with a code"


# --- the reveals are the API's, and audited ---


@pytest.mark.parametrize(
    ("user", "claim_id"),
    [
        pytest.param("claims_manager", "CL-30418", id="claims_manager-any-claim"),
        pytest.param("investigator", CASE_CLAIM, id="investigator-open-case"),
    ],
)
def test_a_photo_reveal_by_an_entitled_role_is_audited(
    demo: Demo, user: str, claim_id: str
) -> None:
    web = demo.web()
    web.act_as(user)
    [photo, *_] = [
        d["document_id"]
        for d in demo.http.get(
            f"/claims/{claim_id}/documents",
            headers={"Authorization": f"Bearer {demo.tokens['claims_manager']}"},
        ).json()
        if d["kind"] == "photo"
    ]
    before = len(demo.audit_rows(claim_id))
    reply = web.post(
        f"/claims/{claim_id}/photos/original", document_id=photo, purpose="payment_dispute"
    )
    assert reply.status_code == 200
    assert 'data-code="entitlement"' not in reply.text, "the reveal was not refused"
    no_clear_values(reply.text)
    after = demo.audit_rows(claim_id)
    assert len(after) > before
    assert any(
        r.action == "photo.original_viewed" and r.actor == user and r.outcome == audit.ALLOWED
        for r in after
    )


def test_an_investigator_without_an_open_case_is_refused_and_the_refusal_is_audited(
    demo: Demo,
) -> None:
    web = demo.web()
    web.act_as("investigator")
    [photo, *_] = [
        d["document_id"]
        for d in demo.http.get(
            "/claims/CL-30418/documents",
            headers={"Authorization": f"Bearer {demo.tokens['claims_manager']}"},
        ).json()
        if d["kind"] == "photo"
    ]
    reply = web.post(
        "/claims/CL-30418/photos/original", document_id=photo, purpose="payment_dispute"
    )
    assert 'data-code="entitlement"' in reply.text and "HTTP 403" in reply.text
    assert any(
        r.action == "photo.original" and r.actor == "investigator" and r.reason == "entitlement"
        for r in demo.audit_rows("CL-30418")
    )


def test_a_bank_detail_reveal_by_the_claims_manager_is_audited(demo: Demo) -> None:
    from scripts.demo import seed

    claim_id = seed.PAYEE_CLAIM
    web = demo.web()
    web.act_as("claims_manager")
    before = len(demo.audit_rows(claim_id))
    reply = web.post(f"/claims/{claim_id}/payee/unmask", version="1", purpose="payment_dispute")
    assert 'data-code="revealed"' in reply.text, "the entitled reveal is the API's answer"
    assert reply.headers["cache-control"] == "no-store"
    after = demo.audit_rows(claim_id)
    assert len(after) > before
    assert any(r.action == "payee.unmasked" and r.actor == "claims_manager" for r in after)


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


CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)


def test_each_investigation_reason_is_listed_once_with_its_stages(demo: Demo) -> None:
    web = demo.web()
    web.act_as("adjuster_a")
    html = web.client.get("/fraud").text
    start = html.index('data-testid="candidates"')
    table = html[start : html.index("</table>", start)]
    rows = [CELL.findall(row) for row in re.findall(r"<tr>(.*?)</tr>", table, re.S)]
    rows = [cells for cells in rows if len(cells) == 4]
    assert rows, "no investigation candidates on the demo data"
    for claim, _signals, _recommendation, reasons in rows:
        rec = demo.http.get(
            f"/claims/{claim}/recommendation",
            headers={"Authorization": f"Bearer {demo.tokens['adjuster_a']}"},
        ).json()
        assert rec["reasons"], claim
        for reason in rec["reasons"]:  # every reason and its stage is shown, each code once
            assert reasons.count(reason["code"]) == 1, f"{claim}: {reasons}"
            assert reason["stage"] in reasons, f"{claim}: {reasons}"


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
