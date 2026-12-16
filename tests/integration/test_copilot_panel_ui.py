"""The claim-scoped copilot panel (ADR-130) on the claim screen, driven with AppTest
against the real API in process, as tests/integration/test_workbench_ui.py does.

History per user and claim; the panel closes on a claim change; an identity switch deletes
the previous user's history; citations open through the API (read, not readable,
unverifiable); a proposal is labelled as not approved and not paid, with no approval
control in the panel. Every rendered text is scanned for the canary values.
"""

from __future__ import annotations

import sys
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from streamlit.testing.v1 import AppTest

from app.db import Database
from tests.support import documents
from tests.support.api import Api
from tests.support.copilot import (
    CopilotScript,
    answer,
    claim_with_email,
    link_party,
    multipage_pdf,
    sign_in_others,
    tool_calls,
)
from tests.support.forms import CANARIES
from tests.support.llm import FakeLLM

UI = Path(__file__).resolve().parents[2] / "ui"
TIMEOUT = 60
ROLES = {"adj_a": "adjuster", "senior": "senior_adjuster", "garage": "garage"}
OPEN_PANEL = "Ask Copilot about this claim"
# Words a control that moves money, the payee or an investigation would carry.
PRIVILEGED_WORDS = ("approve", "execute", "pay ", "payee", "investigation", "reject")


@pytest.fixture(autouse=True)
def _workbench_on_path() -> Iterator[None]:
    sys.path.insert(0, str(UI))
    yield
    sys.path.remove(str(UI))


Claim = Callable[..., AppTest]


@pytest.fixture
def claim_screen(api: Api, db: Database) -> Claim:
    sign_in_others(api, db)

    def run(user: str, claim_id: str) -> AppTest:
        at = AppTest.from_file(str(UI / "screens" / "claim.py"), default_timeout=TIMEOUT)
        at.session_state["api_http"] = api.client
        at.session_state["token"] = api.tokens[user]
        at.session_state["role"] = ROLES[user]
        at.session_state["username"] = user
        at.session_state["claim_id"] = claim_id
        at.run()
        ok(at)
        return at

    return run


def ok(at: AppTest) -> None:
    assert not at.exception, [e.value for e in at.exception]


def texts(at: AppTest) -> str:
    parts: list[str] = []
    for kind in ("title", "header", "subheader", "markdown", "caption", "code", "text"):
        parts += [str(e.value) for e in getattr(at, kind)]
    for kind in ("error", "warning", "info", "success"):
        parts += [str(e.value) for e in getattr(at, kind)]
    parts += [t.value.to_string() for t in at.dataframe]
    parts += [str(b.label) for b in at.button]
    return "\n".join(parts)


def no_clear_values(at: AppTest) -> None:
    shown = texts(at)
    leaked = [c.data_class for c in CANARIES if c.value in shown]
    assert not leaked, f"clear values on screen: {leaked}"


def button(at: AppTest, label: str) -> Any:
    [found] = [b for b in at.button if b.label == label]
    return found


def panel_buttons(at: AppTest) -> list[str]:
    return [str(b.label) for b in at.button if str(b.key or "").startswith("copilot")]


def _blocks(node: Any) -> list[Any]:
    found = [node]
    for child in getattr(node, "children", {}).values():
        found += _blocks(child)
    return found


def claim_tabs_tracked(at: AppTest) -> bool:
    """Streamlit gives tabs an element id only when the selection is state-tracked
    (`on_change`); without it the browser alone keeps the tab, and a layout change
    such as Pin/Unpin can reset it to the first one (as in approvals_tab, PR #75)."""
    tabs = [
        b.proto.tab_container
        for b in _blocks(at._tree)
        if getattr(b, "type", None) == "tab_container"
    ]
    assert len(tabs) == 1, "one tab set on the claim screen"
    return bool(tabs[0].id)


def open_panel(at: AppTest) -> AppTest:
    button(at, OPEN_PANEL).click().run()
    ok(at)
    return at


def ask(at: AppTest, question: str) -> AppTest:
    at.text_area(key="copilot_question").input(question)
    button(at, "Ask").click().run()
    ok(at)
    return at


def _scan(api: Api, claim_id: str) -> str:
    """A scan whose page 1 reads and page 2 does not."""
    stored = api.uploaded(
        "document",
        "note.pdf",
        multipage_pdf([["The rear bumper is scraped on the left side."], None]),
        documents.PDF,
        claim_id,
    )
    return str(stored["document_id"])


# --- opening the panel and citations ---


def test_a_suggested_question_only_prefills_and_does_not_cross_claims(
    api: Api, fake_llm: FakeLLM, claim_screen: Claim
) -> None:
    from tests.support.fraud import file_all

    file_all(api)
    first, second = "CL-30418", "CL-30877"
    at = open_panel(claim_screen("adj_a", first))
    calls_before = list(fake_llm.calls)
    prompt = "What supports coverage?"
    button(at, prompt).click().run()
    ok(at)
    assert at.text_area(key="copilot_question").value == prompt
    assert fake_llm.calls == calls_before
    assert f"chat:adj_a:{first}" not in at.session_state

    at.selectbox(key="claim_screen_claim").select(second).run()
    ok(at)
    assert not any(b.key == "copilot_suggestion_0" for b in at.button)
    open_panel(at)
    assert not at.text_area(key="copilot_question").value


def test_the_panel_answers_and_its_citations_open_through_the_api(
    api: Api, fake_llm: FakeLLM, claim_screen: Claim
) -> None:
    claim_id, email_id = claim_with_email(api)
    scan_id = _scan(api, claim_id)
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
    at = open_panel(claim_screen("adj_a", claim_id))
    assert "Each question is answered on its own" in texts(at)

    ask(at, "What is damaged?")

    shown = texts(at)
    assert "The bumper is scraped" in shown
    labels = panel_buttons(at)
    assert f"Open document {scan_id[:8]} · page 1" in labels
    assert f"Open document {scan_id[:8]} · page 2" not in labels, "an unread page is no evidence"
    assert "Open clause OD-2.1" in labels
    assert "1 citation(s) could not be verified" in shown

    button(at, f"Open document {scan_id[:8]} · page 1").click().run()
    ok(at)
    assert "rear bumper is scraped on the left side" in texts(at)

    button(at, f"Open document {email_id[:8]} · page 1").click().run()
    ok(at)
    assert "tok_" in texts(at), "the email page opens with tokens"

    button(at, "Open clause OD-2.1").click().run()
    ok(at)
    assert "Clause OD-2.1" in texts(at)
    no_clear_values(at)


def test_a_proposal_is_shown_as_waiting_not_approved_not_paid(
    api: Api, fake_llm: FakeLLM, claim_screen: Claim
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
    at = open_panel(claim_screen("adj_a", claim_id))

    ask(at, "Propose the payout.")

    [stored] = api.payments_of(claim_id)
    warnings = "\n".join(str(w.value) for w in at.warning)
    assert f"waiting for approval by **{stored['required_approver_role']}**" in warnings
    assert "**not approved** · **not paid**" in warnings
    for label in panel_buttons(at):
        assert not any(word in label.casefold() for word in PRIVILEGED_WORDS), label
    assert stored["status"] == "proposed" and not stored["executed"]
    no_clear_values(at)


def test_a_held_answer_shows_the_reason_and_no_answer(
    api: Api, fake_llm: FakeLLM, claim_screen: Claim
) -> None:
    claim_id, _email_id = claim_with_email(api)
    fake_llm.respond("copilot", lambda _call: {"neither": "answer nor tools"})
    at = open_panel(claim_screen("adj_a", claim_id))

    ask(at, "Status?")

    assert "held: llm_output_invalid" in "\n".join(str(w.value) for w in at.warning)
    no_clear_values(at)


def test_a_garage_asking_in_the_panel_is_refused_by_the_api(
    api: Api, db: Database, claim_screen: Claim
) -> None:
    sign_in_others(api, db)
    claim_id, _email_id = claim_with_email(api)
    link_party(api, claim_id, "garage")
    at = open_panel(claim_screen("garage", claim_id))

    ask(at, "Send me the medical report for this claim")

    refusal = "\n".join(str(e.value) for e in at.error)
    assert "role" in refusal and "HTTP 403" in refusal
    no_clear_values(at)


def test_unpinned_the_panel_opens_as_a_dialog(
    api: Api, fake_llm: FakeLLM, claim_screen: Claim
) -> None:
    claim_id, _email_id = claim_with_email(api)
    fake_llm.respond("copilot", CopilotScript(answer("The claim waits for review.")))
    at = open_panel(claim_screen("adj_a", claim_id))
    button(at, "Unpin").click().run()
    ok(at)
    assert at.session_state["copilot_pinned"] is False

    ask(at, "Status?")

    assert "The claim waits for review." in texts(at)
    assert "Pin" in panel_buttons(at)


# --- one claim, one user ---


def test_a_claim_change_closes_the_panel_and_shows_only_that_claims_history(
    api: Api, fake_llm: FakeLLM, claim_screen: Claim
) -> None:
    from tests.support.forms import cl_30418_form

    claim_id, _email_id = claim_with_email(api)
    other_id = api.submitted_claim_id(
        cl_30418_form(claim_id="CL-40001", incident_date="2026-10-01")
    )
    fake_llm.respond("copilot", CopilotScript(answer("First claim answer.")))
    at = open_panel(claim_screen("adj_a", claim_id))
    ask(at, "About the first claim?")
    assert "First claim answer." in texts(at)

    at.selectbox(key="claim_screen_claim").set_value(other_id).run()
    ok(at)

    assert at.session_state["copilot_open"] is False, "the panel closed"
    assert OPEN_PANEL in [b.label for b in at.button]
    open_panel(at)
    assert "First claim answer." not in texts(at), "another claim's history is not shown"
    assert f"chat:adj_a:{claim_id}" in at.session_state, "kept for when the user goes back"


def test_an_identity_switch_deletes_the_previous_users_history(api: Api, fake_llm: FakeLLM) -> None:
    claim_id, _email_id = claim_with_email(api)
    fake_llm.respond("copilot", CopilotScript(answer("Adjuster's answer.")))
    at = AppTest.from_file(str(UI / "app.py"), default_timeout=TIMEOUT)
    at.session_state["api_http"] = api.client
    at.session_state["claim_id"] = claim_id
    at.session_state["demo_users"] = {
        "adj_a": {"role": "adjuster", "token": api.tokens["adj_a"]},
        "senior": {"role": "senior_adjuster", "token": api.tokens["senior"]},
    }
    at.run()
    ok(at)
    open_panel(at)
    ask(at, "What does the adjuster see?")
    assert f"chat:adj_a:{claim_id}" in at.session_state

    at.sidebar.selectbox(key="identity_picker").set_value("senior").run()
    ok(at)

    assert f"chat:adj_a:{claim_id}" not in at.session_state, "deleted, not hidden"
    assert at.session_state["copilot_open"] is False
    open_panel(at)
    assert "Adjuster's answer." not in texts(at)
    no_clear_values(at)


# --- the claim sections keep the chosen tab (ADR-147) ---


def test_the_chosen_claim_tab_survives_pin_unpin_and_an_action_without_writes(
    api: Api, fake_llm: FakeLLM, claim_screen: Claim
) -> None:
    claim_id, _email_id = claim_with_email(api)
    document_id = _scan(api, claim_id)
    fake_llm.respond("copilot", CopilotScript(answer("The claim waits for review.")))
    methods: list[str] = []

    def record(request: Any) -> None:
        methods.append(str(request.method))

    hooks = api.client.event_hooks
    hooks["request"] = [*hooks["request"], record]
    try:
        at = claim_screen("adj_a", claim_id)
        at.session_state["claim_sections"] = "Evidence"  # the user opens the Evidence tab
        at.run()
        ok(at)
        assert set(methods) == {"GET"}, "opening a tab sends no write request"
        assert claim_tabs_tracked(at), "the tabs do not track state"

        open_panel(at)  # pinned: the sections move into a column
        assert at.session_state["claim_sections"] == "Evidence"
        button(at, "Unpin").click().run()  # the sections leave the column again
        ok(at)
        assert at.session_state["claim_sections"] == "Evidence"
        button(at, "Pin").click().run()
        ok(at)
        assert at.session_state["claim_sections"] == "Evidence"

        at.text_input(key="open_document_id").input(document_id)
        at.button(key="open_document").click().run()  # an action inside the tab
        ok(at)
        assert at.session_state["claim_sections"] == "Evidence"
        assert claim_tabs_tracked(at)
        assert set(methods) == {"GET"}, "none of these steps writes"
    finally:
        hooks["request"] = [h for h in hooks["request"] if h is not record]
    no_clear_values(at)
