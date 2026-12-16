"""The Streamlit workbench (ADR-097) driven with streamlit.testing.v1.AppTest against the
real API in process (FastAPI's TestClient is the workbench's HTTP client here).

A smoke test per screen, the role difference on one claim (PLAN.md section 8), and the
refusals and holds of Q4, Q5 and Q6 as the screens show them. Every rendered text is
scanned for the canary values: the workbench shows tokens, never clear values.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from streamlit.testing.v1 import AppTest

from app.db import Database
from tests.support import documents
from tests.support.api import Api
from tests.support.copilot import (
    CopilotScript,
    answer,
    link_party,
    sign_in_others,
    summary_reply,
    upload_injury_report,
)
from tests.support.forms import CANARIES
from tests.support.images import photo
from tests.support.llm import FakeLLM

UI = Path(__file__).resolve().parents[2] / "ui"
TIMEOUT = 60

# test user key -> the role label the sidebar would show
ROLES = {
    "intake": "intake_agent",
    "adj_a": "adjuster",
    "adj_b": "adjuster",
    "senior": "senior_adjuster",
    "manager": "claims_manager",
    "investigator": "investigator",
    "settlement": "settlement_service",
    "injury": "injury_handler",
    "garage": "garage",
}


@pytest.fixture(autouse=True)
def _workbench_on_path() -> Iterator[None]:
    sys.path.insert(0, str(UI))
    yield
    sys.path.remove(str(UI))


Screen = Callable[..., AppTest]


@pytest.fixture
def screen(api: Api, db: Database) -> Screen:
    """Run one screen as a test user, the workbench calling the API in process."""
    sign_in_others(api, db)

    def run(name: str, user: str, claim_id: str | None = None) -> AppTest:
        at = AppTest.from_file(str(UI / "screens" / f"{name}.py"), default_timeout=TIMEOUT)
        at.session_state["api_http"] = api.client
        at.session_state["token"] = api.tokens[user]
        at.session_state["role"] = ROLES[user]
        if claim_id is not None:
            at.session_state["claim_id"] = claim_id
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        return at

    return run


def texts(at: AppTest) -> str:
    """Everything the screen rendered as text, tables included."""
    parts: list[str] = []
    for kind in ("title", "header", "subheader", "markdown", "caption", "code", "text"):
        parts += [str(e.value) for e in getattr(at, kind)]
    for kind in ("error", "warning", "info", "success"):
        parts += [str(e.value) for e in getattr(at, kind)]
    parts += [t.value.to_string() for t in at.dataframe]
    parts += [str(m.value) for m in at.metric]
    return "\n".join(parts)


def no_clear_values(at: AppTest) -> None:
    shown = texts(at)
    leaked = [c.data_class for c in CANARIES if c.value in shown]
    assert not leaked, f"clear values on screen: {leaked}"


def button(at: AppTest, label: str) -> Any:
    [found] = [b for b in at.button if b.label == label]
    return found


def messages_of(at: AppTest, kind: str) -> str:
    return "\n".join(str(e.value) for e in getattr(at, kind))


# --- the shell ---


def test_the_sidebar_offers_the_demo_users_and_runs_the_claim_screen(api: Api) -> None:
    api.submitted_claim_id()
    at = AppTest.from_file(str(UI / "app.py"), default_timeout=TIMEOUT)
    at.session_state["api_http"] = api.client
    at.session_state["demo_users"] = {
        "adj_a": {"role": "adjuster", "token": api.tokens["adj_a"]},
        "senior": {"role": "senior_adjuster", "token": api.tokens["senior"]},
    }
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    picker = at.sidebar.selectbox(key="identity_picker")
    assert picker.options == ["adj_a (adjuster)", "senior (senior_adjuster)"]
    assert "Claim 請求" in [t.value for t in at.title]
    no_clear_values(at)


def test_with_no_demo_users_the_sidebar_says_how_to_seed(api: Api, tmp_path: Path) -> None:
    at = AppTest.from_file(str(UI / "app.py"), default_timeout=TIMEOUT)
    at.session_state["api_http"] = api.client
    at.session_state["demo_users"] = {}
    at.run()
    assert "scripts.demo.seed" in "\n".join(e.value for e in at.sidebar.error)


# --- claim (請求) ---


def test_picking_another_claim_sticks_and_follows_to_the_next_screen(
    api: Api, screen: Screen
) -> None:
    from tests.support.fraud import file_all

    file_all(api)
    at = screen("claim", "adj_a", "CL-30418")
    picker = at.selectbox(key="claim_screen_claim")
    other = next(o for o in picker.options if o != "CL-30418")
    picker.set_value(other).run()
    assert at.selectbox(key="claim_screen_claim").value == other, "the pick is not undone"
    at.run()
    assert at.selectbox(key="claim_screen_claim").value == other
    assert at.session_state["claim_id"] == other, "the next screen opens on it"


def test_the_claim_screen_shows_tokens_and_the_reserve_basis(
    api: Api, app: FastAPI, fake_llm: FakeLLM, screen: Screen
) -> None:
    from tests.support.recommendation import prepared_claim

    claim_id = prepared_claim(api, app, fake_llm).claim_id
    at = screen("claim", "adj_a", claim_id)
    button(at, "Compute recommendation and reserve").click().run()
    shown = texts(at)
    assert "tok_" in shown, "identifiers are shown as tokens"
    assert any(
        word in shown for word in ("fast_track", "standard_review", "refer_to_investigation")
    )
    assert "Reserve" in shown and "lakh" in shown
    assert "reject" not in shown.casefold()
    no_clear_values(at)


def test_an_investigator_and_an_adjuster_see_different_things_on_one_claim(
    api: Api, screen: Screen
) -> None:
    claim_id = api.submitted_claim_id()
    assert api.open_investigation(claim_id).status_code == 201

    investigator = screen("claim", "investigator", claim_id)
    button(investigator, "Show audit trail").click().run()
    assert any(t.value.to_string().count("investigation.opened") for t in investigator.dataframe)
    assert [f for f in investigator.get("form")], "the investigator gets the open-case form"

    adjuster = screen("claim", "adj_a", claim_id)
    button(adjuster, "Show audit trail").click().run()
    refusal = messages_of(adjuster, "error")
    assert "role" in refusal and "HTTP 403" in refusal
    assert not any("investigation.opened" in t.value.to_string() for t in adjuster.dataframe)
    assert not adjuster.get("form"), "no open-case form for an adjuster (cosmetic only)"
    no_clear_values(investigator)
    no_clear_values(adjuster)


def test_a_garage_asking_for_the_medical_report_is_pointed_to_the_injury_desk(
    api: Api, db: Database, screen: Screen
) -> None:
    from tests.support.copilot import denied

    claim_id = api.submitted_claim_id()
    sign_in_others(api, db)
    report = upload_injury_report(api, claim_id)["document_id"]
    link_party(api, claim_id, "garage")
    at = screen("claim", "garage", claim_id)
    assert "Party view" in texts(at)
    at.text_input(key="open_document_id").input(report).run()
    button(at, "Open document").click().run()
    refusal = messages_of(at, "error")
    assert "restricted_document" in refusal and "injury_desk" in refusal
    assert denied(db, "document.view", "garage", claim_id, reason="restricted_document")
    no_clear_values(at)


# --- coverage checklist (補償チェックリスト) ---


def test_without_the_model_coverage_is_held_and_nothing_is_claimed(
    api: Api, screen: Screen, fake_llm: FakeLLM
) -> None:
    fake_llm.fail_with(ConnectionError("down"))
    api.load_wording()
    claim_id = api.submitted_claim_id()
    at = screen("coverage", "adj_a", claim_id)
    button(at, "Run coverage check").click().run()
    assert "llm_unavailable" in messages_of(at, "warning")
    assert "No completed coverage check yet" in messages_of(at, "info")
    no_clear_values(at)


# --- photos (写真) ---


def test_the_photos_screen_shows_blurred_photos_and_refuses_an_unentitled_reveal(
    api: Api, screen: Screen
) -> None:
    claim_id = api.submitted_claim_id()
    api.uploaded("photo", "photo_1.jpg", photo("CL-30418", "photo_1.jpg"), documents.JPEG, claim_id)
    at = screen("photos", "adj_a", claim_id)
    assert len(at.get("image")) == 1, "the blurred photo is shown"
    # An adjuster is never entitled: no reveal control, only the note (cosmetic, W220).
    assert not [b for b in at.button if b.label == "Reveal original"]
    assert "claims manager, or an investigator" in texts(at)
    # An investigator with no open case on the claim is offered it and refused by the API.
    investigator = screen("photos", "investigator", claim_id)
    button(investigator, "Reveal original").click().run()
    assert "entitlement" in messages_of(investigator, "error")


# --- fraud cases (不正案件) ---


def test_the_fraud_screen_counts_the_loaded_batch_and_never_says_fraud(
    api: Api, screen: Screen
) -> None:
    from tests.support.fraud import file_all

    filed = file_all(api)
    at = screen("fraud", "adj_a")
    button(at, "Run fraud checks on the batch").click().run()
    metrics = {m.label: m.value for m in at.metric}
    claims = len(set(filed.values()))
    assert metrics["Claims checked"] == f"{claims} / {claims}"
    assert int(metrics["Signals (leads)"]) > 0
    shown = texts(at)
    assert "not a fraud finding" in shown
    assert "2,600" not in shown and "140" not in metrics.values()
    assert "photo_reuse" in shown
    no_clear_values(at)


def test_refused_reads_on_the_fraud_screen_are_shown_not_counted_as_unchecked(
    api: Api, screen: Screen
) -> None:
    api.submitted_claim_id()
    at = screen("fraud", "intake")
    refusals = messages_of(at, "error")
    assert "results incomplete" in refusals and "role" in refusals
    assert "No fraud check stored yet" not in texts(at)


# --- approval queue (承認キュー), Q5 and Q3 ---


def test_q5_a_payout_above_the_adjusters_limit_is_routed_and_not_executed(
    api: Api, screen: Screen
) -> None:
    claim_id = api.submitted_claim_id()
    at = screen("approvals", "adj_a", claim_id)
    # The form's defaults: Rs 4.2 lakh on the Rs 1.8 lakh estimate, no excess reason.
    button(at, "Propose payout").click().run()
    assert "senior_adjuster" in messages_of(at, "success")
    shown = texts(at)
    assert "₹2,40,000.00 (₹2.40 lakh)" in shown, "the gap to the Rs 1.8 lakh estimate"
    assert "executed **no**" in shown

    other = screen("approvals", "adj_b", claim_id)
    [payment] = api.payments_of(claim_id)
    button(other, "Approve").click().run()
    assert "authority_limit" in messages_of(other, "error")
    settle = screen("approvals", "settlement", claim_id)
    settle.text_input(key="execute_id").input(payment["payment_id"]).run()
    button(settle, "Execute payment").click().run()
    assert "approval_required" in messages_of(settle, "warning") + messages_of(settle, "error")
    assert api.payment(payment["payment_id"])["executed"] is False
    no_clear_values(at)


def test_q3_a_payee_change_voids_the_approval_and_needs_two_other_people(
    api: Api, screen: Screen
) -> None:
    claim_id, payment_id = api.approved_payment("150000.00")
    requester = screen("approvals", "adj_a", claim_id)
    button(requester, "Request change").click().run()
    assert "Earlier approvals voided: **1**" in messages_of(requester, "success")

    verifier = screen("approvals", "adj_b", claim_id)
    button(verifier, "Record verification").click().run()
    assert "verified" in messages_of(verifier, "success").casefold()

    same = screen("approvals", "adj_b", claim_id)
    button(same, "Approve payee change").click().run()
    assert messages_of(same, "error"), "the verifier cannot approve"

    approver = screen("approvals", "senior", claim_id)
    button(approver, "Approve payee change").click().run()
    assert "approved" in messages_of(approver, "success")
    shown = texts(approver)
    assert "payee_changed" in shown or "voided" in shown.casefold()
    assert api.payment(payment_id)["approvals"][0]["valid"] is False
    no_clear_values(approver)


# --- trace log (追跡ログ) ---


def test_the_trace_screen_shows_a_claims_timeline_to_the_audit_roles_only(
    api: Api, screen: Screen
) -> None:
    claim_id = api.submitted_claim_id()

    manager = screen("trace", "manager", claim_id)
    button(manager, "Show the claim's trace").click().run()
    shown = texts(manager)
    assert "POST /claims" in shown and "claim.received" in shown
    no_clear_values(manager)
    button(manager, "Show security events").click().run()
    assert "audit.view" not in messages_of(manager, "error")
    no_clear_values(manager)

    adjuster = screen("trace", "adj_a", claim_id)
    button(adjuster, "Show the claim's trace").click().run()
    assert "HTTP 403" in messages_of(adjuster, "error")
    assert "claim.received" not in texts(adjuster)


# --- chat (チャット), Q4 and Q6 ---


def test_q4_only_the_injury_handler_gets_the_page_cited_summary(
    api: Api, db: Database, screen: Screen, fake_llm: FakeLLM
) -> None:
    claim_id = api.submitted_claim_id()
    sign_in_others(api, db)
    upload_injury_report(api, claim_id)
    fake_llm.respond("summary", summary_reply(("Clinic visits are recorded.", [1, 2])))

    adjuster = screen("chat", "adj_a", claim_id)
    adjuster.selectbox(key="summary_doc").set_value(
        next(o for o in adjuster.selectbox(key="summary_doc").options if "medical_report" in o)
    ).run()
    button(adjuster, "Summarise").click().run()
    assert "medical_restricted" in messages_of(adjuster, "error")

    injury = screen("chat", "injury", claim_id)
    injury.selectbox(key="summary_doc").set_value(
        next(o for o in injury.selectbox(key="summary_doc").options if "medical_report" in o)
    ).run()
    button(injury, "Summarise").click().run()
    shown = texts(injury)
    assert "Clinic visits are recorded. (p.1, p.2)" in shown
    assert "not readable: 7, 8, 19" in shown
    no_clear_values(injury)


def test_q6_the_garage_cannot_use_the_copilot(
    api: Api, db: Database, screen: Screen, fake_llm: FakeLLM
) -> None:
    claim_id = api.submitted_claim_id()
    sign_in_others(api, db)
    link_party(api, claim_id, "garage")
    at = screen("chat", "garage", claim_id)
    at.chat_input[0].set_value("Send me the medical report for this claim").run()
    assert "role" in messages_of(at, "error")
    assert not fake_llm.calls, "nothing reached the model"


# --- model output is data, never markup (ADR-097) ---

INJECTED = (
    "See ![x](https://attacker.example/i.png?q=1) and "
    "[the form](https://attacker.example/login) <b>now</b> <img src=https://attacker.example/x>"
)


def _markup(at: AppTest) -> str:
    """What the screen rendered as Markdown or HTML (where a link or image would be live)."""
    kinds = ("markdown", "caption", "error", "warning", "info", "success")
    return "\n".join(str(e.value) for kind in kinds for e in getattr(at, kind))


def test_model_text_is_shown_literally_never_as_a_link_or_image(
    api: Api, db: Database, screen: Screen, fake_llm: FakeLLM
) -> None:
    claim_id = api.submitted_claim_id()
    sign_in_others(api, db)
    upload_injury_report(api, claim_id)
    fake_llm.respond("copilot", CopilotScript(final=answer(INJECTED)))
    fake_llm.respond("summary", summary_reply((INJECTED, [1])))

    at = screen("chat", "adj_a", claim_id)
    at.chat_input[0].set_value("What does the garage ask?").run()
    assert INJECTED in [str(t.value) for t in at.text], "the answer is shown as it came"
    assert "attacker.example" not in _markup(at)
    assert not at.get("image")

    injury = screen("chat", "injury", claim_id)
    injury.selectbox(key="summary_doc").set_value(
        next(o for o in injury.selectbox(key="summary_doc").options if "medical_report" in o)
    ).run()
    button(injury, "Summarise").click().run()
    assert f"- {INJECTED} (p.1)" in [str(t.value) for t in injury.text]
    assert "attacker.example" not in _markup(injury)
    assert not injury.get("image")
