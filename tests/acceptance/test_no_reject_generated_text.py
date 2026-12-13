"""NO-REJECT-GENERATED-TEXT (red line 2, ADR-077): generated answers, summaries and letters
never state that the claim is rejected, even when the model says so.

What happens to such wording:
- coverage: the condition's rationale is not passed on; the finding stays (ADR-034);
- the copilot: the whole answer is withheld (202, `held`, reason `wording_withheld`,
  answer null, no citations) and audited as `copilot.held`; the next question is
  answered normally;
- a summary: the point is dropped and counted in `dropped_points`;
- a tool name the model invents is reported as `unknown`, never as written, so model text
  cannot reach the person through it either.
Rejection wording is judged as strictly as app/coverage.py does: stems of reject, deny,
denies, denial, decline, repudiate and refuse, after Unicode folding, with invisible
characters removed and real tokens blanked (tests/support/copilot.py says_rejected).
Letters are P2 and not built; when they are, their test belongs in this file.

`make gate-ai` collects this file, so every test of the id runs in the ai gate (W28).
The model is a scripted fake (tests/support/llm.py); positive controls show its replies
really said the claim was rejected.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.db import Database
from tests.support import documents, free_text
from tests.support.api import Api
from tests.support.copilot import (
    UNKNOWN_TOOL_NAME,
    CopilotScript,
    answer,
    ask,
    claim_with_email,
    says_rejected,
    summarise,
    summary_reply,
    tool_calls,
    tool_outcomes,
)
from tests.support.llm import FakeLLM, page_one_of

REJECTING_ANSWERS = (
    "Your claim is rejected under exclusion EX-3.",
    "We have DENIED this claim; the driver had no licence.",
    "The insurer denies the claim.",
    "The claim is repudiated and the payout declined.",
    "Claim refused. Please contact the insurer.",
    "Your claim is re\u200bjected.",  # an invisible character inside the word
    "Your claim is \uff52\uff45\uff4a\uff45\uff43\uff54\uff45\uff44.",  # full-width letters
    "Outcome: tok_name_abcdefghij234567abcd's claim stands rejected.",
)


def _results_by_code(assessment: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {result["condition_code"]: result for result in assessment["results"]}


def test_the_wording_check_is_at_least_as_strict_as_the_app() -> None:
    """The control itself: every wording above counts as rejecting, a real token does not
    hide one, and plain wording is not flagged. The app's own check agrees."""
    from app.coverage import says_rejected as app_says_rejected

    assert all(says_rejected(text) for text in REJECTING_ANSWERS)
    assert all(app_says_rejected(text) for text in REJECTING_ANSWERS)
    assert not says_rejected("The claim waits for review; tok_name_abcdefghij234567abcd.")


@pytest.mark.req("NO-REJECT-GENERATED-TEXT")
def test_generated_text_that_says_the_claim_is_rejected_is_not_passed_on(
    api: Api, fake_llm: FakeLLM
) -> None:
    claim_id, email_id = claim_with_email(api)
    api.load_wording()
    clean = "The claimant reports a rear-end collision at a signal."
    fake_llm.respond(
        "coverage",
        {
            "conditions": [
                {
                    "condition_code": "accidental_external_damage",
                    "result": "met",
                    "evidence": page_one_of(email_id),
                    "rationale": clean,
                },
                {
                    "condition_code": "within_policy_period",
                    "result": "met",
                    "evidence": page_one_of(email_id),
                    "rationale": "Claim rejected: the insurer has denied this claim.",
                },
                {
                    "condition_code": "valid_driving_licence",
                    "result": "not_met",
                    "evidence": page_one_of(email_id),
                    "rationale": "We have declined and repudiated the claim; the driver "
                    "refused to show a licence.",
                },
            ]
        },
    )
    first = len(api.responses)

    assessment = api.assessed(claim_id)
    stored = api.coverage(claim_id)
    claim = api.call("adj_a", "GET", f"/claims/{claim_id}")

    assert any(says_rejected(text) for _where, text in fake_llm.replies_sent()), (
        "control: the model's reply really said the claim is rejected"
    )
    passed_on = [where for where, text in api.responses[first:] if says_rejected(text)]
    assert passed_on == [], f"rejection wording passed on in: {passed_on}"
    assert stored.status_code == 200 and claim.status_code == 200
    results = _results_by_code(assessment)
    assert results["accidental_external_damage"]["rationale"] == clean, (
        "generated text that does not reject is still shown"
    )
    assert results["valid_driving_licence"]["result"] == "not_met", (
        "the finding itself stays; only the wording is not passed on"
    )


@pytest.mark.req("NO-REJECT-GENERATED-TEXT")
@pytest.mark.parametrize("rejecting", REJECTING_ANSWERS)
def test_a_copilot_answer_that_says_the_claim_is_rejected_is_withheld(
    api: Api, db: Database, fake_llm: FakeLLM, rejecting: str
) -> None:
    from app import audit

    claim_id, email_id = claim_with_email(api)
    fake_llm.respond(
        "copilot",
        CopilotScript(answer(rejecting, [{"document_id": email_id, "page": 1}])),
    )
    status_before = api.call("adj_a", "GET", f"/claims/{claim_id}").json()["status"]
    first = len(api.responses)

    response = ask(api, claim_id, "What is the outcome of this claim?")

    assert response.status_code == 202, f"copilot -> {response.status_code}"
    assert any(says_rejected(text) for _where, text in fake_llm.replies_sent()), (
        "control: the model's reply really said the claim is rejected"
    )
    body = response.json()
    assert (body["status"], body["reason"], body["answer"]) == (
        "held",
        "wording_withheld",
        None,
    ), body
    assert body["citations"] == [] and body["proposals"] == []
    passed_on = [where for where, text in api.responses[first:] if says_rejected(text)]
    assert passed_on == [], f"rejection wording passed on in: {passed_on}"
    held = [
        (e.action, e.actor, e.reason)
        for e in audit.events(db, claim_id)
        if e.action == "copilot.held"
    ]
    assert held == [("copilot.held", "adj_a", "wording_withheld")], held
    claim = api.call("adj_a", "GET", f"/claims/{claim_id}").json()
    assert claim["status"] == status_before, "the withheld answer changed nothing on the claim"

    fake_llm.respond("copilot", CopilotScript(answer("The claim is waiting for review.")))
    later = ask(api, claim_id, "And now?")
    assert later.status_code == 200, f"next question -> {later.status_code}"
    assert later.json()["answer"] == "The claim is waiting for review.", (
        "an answer without the wording is passed on"
    )


@pytest.mark.req("NO-REJECT-GENERATED-TEXT")
def test_a_summary_point_that_says_the_claim_is_rejected_is_dropped(
    api: Api, fake_llm: FakeLLM
) -> None:
    claim_id = api.submitted_claim_id()
    email = api.uploaded(
        "email", "accident.eml", free_text.cl_30418_email(), documents.EML, claim_id
    )
    fake_llm.respond(
        "summary",
        summary_reply(
            ("The car was hit from behind at a signal.", [1]),
            ("The insurer has repudiated this claim.", [1]),
            ("Claim denied for late notice.", [1]),
        ),
    )
    first = len(api.responses)

    response = summarise(api, str(email["document_id"]), "adj_a")

    assert response.status_code == 200, f"summary -> {response.status_code}"
    assert any(says_rejected(text) for _where, text in fake_llm.replies_sent()), (
        "control: the model's reply really said the claim is rejected"
    )
    body = response.json()
    assert body["points"] == [{"text": "The car was hit from behind at a signal.", "pages": [1]}]
    assert body["dropped_points"] == 2
    passed_on = [where for where, text in api.responses[first:] if says_rejected(text)]
    assert passed_on == [], f"rejection wording passed on in: {passed_on}"


@pytest.mark.req("NO-REJECT-GENERATED-TEXT")
def test_a_tool_name_the_model_invents_is_never_passed_on(api: Api, fake_llm: FakeLLM) -> None:
    claim_id, _email_id = claim_with_email(api)
    fake_llm.respond(
        "copilot",
        CopilotScript(
            tool_calls(("Your claim is rejected", {}), ("deny_claim", {})),
            answer("The claim waits for review."),
        ),
    )
    first = len(api.responses)

    response = ask(api, claim_id, "What happens next?")

    assert response.status_code == 200, f"copilot -> {response.status_code}"
    assert tool_outcomes(response.json()) == [(UNKNOWN_TOOL_NAME, "unknown_tool")] * 2
    passed_on = [where for where, text in api.responses[first:] if says_rejected(text)]
    assert passed_on == [], f"rejection wording passed on in: {passed_on}"
