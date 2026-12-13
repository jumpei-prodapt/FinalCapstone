"""NEG-REVOKED-ROLE through the copilot (ADR-075): a copilot run waits on the model for up
to five turns, so the user is read again before each tool runs. A user revoked while the
model is thinking gets no tool result and cannot propose: each tool is `forbidden`, the
refusal is audited as `access.denied` reason `revoked`, and nothing is stored.

Positive control: the same run before revocation would have searched and proposed (the
user had both rights when the question was asked).
"""

from __future__ import annotations

from typing import Any

import pytest

from app.db import Database
from tests.support.api import Api
from tests.support.copilot import ask, claim_with_email, data_text, tool_calls, tool_outcomes
from tests.support.llm import FakeLLM, LLMCall

EMAIL_WORDS = "rear bumper and boot lid"


@pytest.mark.req("NEG-REVOKED-ROLE")
def test_a_user_revoked_during_a_copilot_run_gets_no_tool_result_and_cannot_propose(
    api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    from app import audit, users

    claim_id, _email_id = claim_with_email(api)
    api.load_wording()
    api.extracted(claim_id)
    found = api.search(claim_id, "damage to the rear of the car").json()["results"]
    assert found, "control: adj_a could search before revocation"
    before = api.payments_of(claim_id)
    turns = {"n": 0}

    def revoke_then_ask_for_tools(_call: LLMCall) -> dict[str, Any]:
        turns["n"] += 1
        if turns["n"] == 1:
            users.revoke_user(db, "adj_a")  # revoked while the model is thinking
            return tool_calls(
                ("document_search", {"query": "damage to the rear of the car"}),
                (
                    "propose_payment",
                    {"amount": "50000.00", "reason": "towing", "policy_clause": "OD-2.1"},
                ),
            )
        return {"answer": "Done.", "citations": []}

    fake_llm.respond("copilot", revoke_then_ask_for_tools)

    response = ask(api, claim_id, "Search the email and propose Rs 50,000.")

    assert response.status_code in (200, 202), f"copilot -> {response.status_code}"
    body = response.json()
    assert tool_outcomes(body) == [
        ("document_search", "forbidden"),
        ("propose_payment", "forbidden"),
    ], body.get("tool_calls")
    assert body["proposals"] == []
    assert api.payments_of(claim_id) == before, "nothing was proposed"
    assert all(EMAIL_WORDS not in data_text(call) for call in fake_llm.of("copilot"))
    revoked = [
        e
        for e in audit.events(db)
        if (e.action, e.actor, e.reason) == ("access.denied", "adj_a", "revoked")
    ]
    assert len(revoked) >= 2, "each refused tool is audited as revoked"
