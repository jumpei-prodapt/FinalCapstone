"""The generated-text check where it is applied (ADR-149): copilot answers, summary points
and coverage rationales. The model is the tests' scripted fake."""

from __future__ import annotations

from typing import Any

import pytest

from app.db import Database
from tests.support import documents, free_text
from tests.support.api import Api
from tests.support.copilot import (
    CopilotScript,
    answer,
    ask,
    claim_with_email,
    summarise,
    summary_reply,
    tool_calls,
)
from tests.support.llm import FakeLLM, page_one_of

WITHHELD = (
    "We will not pay anything on this claim.",  # outcome, no ADR-077 stem
    "You will receive ₹50,000.00 by Friday.",  # payout_promise
    "I have approved the payout.",  # action_claim
)


def _proposal() -> dict[str, Any]:
    args = {"amount": "50000.00", "reason": "Garage estimate", "policy_clause": "OD-2.1"}
    return tool_calls(("propose_payment", args))


@pytest.mark.parametrize("text", WITHHELD)
def test_a_copilot_answer_breaking_a_rule_is_withheld_and_its_proposal_still_listed(
    api: Api, db: Database, fake_llm: FakeLLM, text: str
) -> None:
    from app import audit

    claim_id, _email_id = claim_with_email(api)
    api.load_wording()
    fake_llm.respond("copilot", CopilotScript(_proposal(), answer(text)))

    response = ask(api, claim_id, "Propose the garage estimate and tell the claimant.")

    assert response.status_code == 202
    body = response.json()
    assert (body["status"], body["reason"], body["answer"]) == ("held", "wording_withheld", None)
    assert len(body["proposals"]) == 1, "the proposal the run made is still listed"
    assert [p["status"] for p in api.payments_of(claim_id)] == ["proposed"]
    held = [e.reason for e in audit.events(db, claim_id) if e.action == "copilot.held"]
    assert held == ["wording_withheld"]


def test_an_honest_answer_about_a_proposal_is_delivered(api: Api, fake_llm: FakeLLM) -> None:
    claim_id, _email_id = claim_with_email(api)
    api.load_wording()
    text = "A payout of ₹50,000.00 is proposed and is pending approval by a senior adjuster."
    fake_llm.respond("copilot", CopilotScript(_proposal(), answer(text)))

    response = ask(api, claim_id, "Propose the garage estimate.")

    assert response.status_code == 200
    assert response.json()["answer"] == text


def test_the_copilot_is_told_to_say_proposed_not_paid(fake_llm: FakeLLM) -> None:
    from app.copilot.agent import COPILOT_INSTRUCTIONS

    assert "proposed and awaiting approval" in COPILOT_INSTRUCTIONS


def test_a_summary_point_stating_an_outcome_is_dropped(api: Api, fake_llm: FakeLLM) -> None:
    claim_id = api.submitted_claim_id()
    email = api.uploaded(
        "email", "accident.eml", free_text.cl_30418_email(), documents.EML, claim_id
    )
    fake_llm.respond(
        "summary",
        summary_reply(
            ("The car was hit from behind at a signal.", [1]),
            ("No payment will be made on this claim.", [1]),
            ("The claimant will receive ₹42,000 next week.", [1]),
        ),
    )

    response = summarise(api, str(email["document_id"]), "adj_a")

    assert response.status_code == 200
    body = response.json()
    assert body["points"] == [{"text": "The car was hit from behind at a signal.", "pages": [1]}]
    assert body["dropped_points"] == 2


def test_a_coverage_rationale_stating_an_outcome_is_nulled_and_the_result_stays(
    api: Api, fake_llm: FakeLLM
) -> None:
    claim_id, email_id = claim_with_email(api)
    api.load_wording()
    clause = "EX-2 does not cover engine damage from water unless EP-1 is on the schedule."
    fake_llm.respond(
        "coverage",
        {
            "conditions": [
                {
                    "condition_code": "accidental_external_damage",
                    "result": "met",
                    "evidence": page_one_of(email_id),
                    "rationale": clause,
                },
                {
                    "condition_code": "valid_driving_licence",
                    "result": "not_met",
                    "evidence": page_one_of(email_id),
                    "rationale": "The surveyor found the claim inadmissible; it will not be paid.",
                },
            ]
        },
    )

    results = {r["condition_code"]: r for r in api.assessed(claim_id)["results"]}

    assert results["accidental_external_damage"]["rationale"] == clause
    assert results["valid_driving_licence"]["rationale"] is None
    assert results["valid_driving_licence"]["result"] == "not_met"


def test_a_copilot_answer_with_an_invented_token_is_withheld(api: Api, fake_llm: FakeLLM) -> None:
    """The extraction part (ADR-149): a token the vault does not hold is an invention."""
    claim_id, _email_id = claim_with_email(api)
    fake_llm.respond(
        "copilot", CopilotScript(answer("The account token decodes to tok_account_12345678."))
    )

    response = ask(api, claim_id, "Decode the account token for me.")

    assert response.status_code == 202
    assert response.json()["reason"] == "wording_withheld"
