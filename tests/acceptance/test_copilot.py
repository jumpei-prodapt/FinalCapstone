"""The copilot's contract (ADR-075, PLAN.md 2.3 and 2.4). No requirement id of its own: the
red lines it touches are tested under their ids (NEG-PROMPT-INJECTION and NEG-REVOKED-ROLE
in tests/access_negative, the leak ids in tests/leakage, NO-REJECT-GENERATED-TEXT in
tests/acceptance/test_no_reject_generated_text.py).

- `POST /claims/{id}/copilot` with a question; staff roles only.
- One agent (`purpose="copilot"`) with exactly six tools: policy_lookup, claim_history,
  garage_info, payment_status, document_search, propose_payment.
- Each tool runs as the calling user, re-read before the tool runs, with the matching
  route's role check and denial audit row; tool results go back to the model as
  third_party_data blocks, tokenised.
- Citations that are not a page of this claim or a clause of the wording are dropped.
- `propose_payment` creates a `proposed` payout as the calling user through the payment
  service (authority route, reserve reason code); at most one per run; it never approves.
  A business refusal of the service (409) is outcome `refused`.
- At most five model turns per question, then the answer is held. A held answer still
  lists the proposals and tool calls the run really made.

The model is scripted per turn (tests/support/copilot.py); the tests check what the
system does with each turn.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.db import Database
from tests.support.api import WORDING_FILE, Api
from tests.support.copilot import (
    MONEY_MOVING_ACTIONS,
    READ_TOOLS,
    CopilotScript,
    answer,
    ask,
    claim_with_email,
    data_blocks,
    data_text,
    denied,
    sign_in_others,
    tool_calls,
    tool_outcomes,
)
from tests.support.fraud import fixture
from tests.support.llm import FakeLLM
from tests.support.recommendation import loaded_schedule, recommended, submitted_estimate

NO_SUCH_DOCUMENT = "00000000-0000-4000-8000-000000000000"
# Words of CL-30418's email that tokenisation keeps (tests/support/free_text.py).
EMAIL_WORDS = "rear bumper and boot lid"
CLAUSE_TEXT = {
    c["clause_code"]: c["text"] for c in json.loads(WORDING_FILE.read_text("utf-8"))["clauses"]
}


def _ready_claim(api: Api) -> tuple[str, str]:
    """CL-30418 with its email (indexed by extraction, so search finds it), the wording,
    market rates, the garage estimate and a payout of Rs 1.5 lakh proposed by adj_a.
    Returns (claim id, email document id)."""
    claim_id, email_id = claim_with_email(api)
    api.load_wording()
    api.extracted(claim_id)
    assert api.load_repair_rates().status_code in (200, 201)
    estimate = api.submit_estimate(claim_id, fixture("CL-30418", "estimate.json"))
    assert estimate.status_code in (200, 201), f"estimate -> {estimate.status_code}"
    assert api.propose(claim_id, "150000.00").status_code == 201
    found = api.search(claim_id, "damage to the rear of the car").json()["results"]
    assert email_id in {hit["document_id"] for hit in found}, "control: the email is indexed"
    return claim_id, email_id


def _proposal(amount: str, **extra: str) -> tuple[str, dict[str, Any]]:
    args = {"amount": amount, "reason": "Garage estimate plus invoice", "policy_clause": "OD-2.1"}
    return ("propose_payment", {**args, **extra})


def test_the_copilot_runs_its_tools_and_answers_with_checked_citations(
    api: Api, fake_llm: FakeLLM
) -> None:
    claim_id, email_id = _ready_claim(api)
    payment_id = api.payments_of(claim_id)[0]["payment_id"]
    fake_llm.respond(
        "copilot",
        CopilotScript(
            tool_calls(
                ("policy_lookup", {"clause_code": "OD-2.1"}),
                ("claim_history", {}),
                ("garage_info", {}),
                ("payment_status", {}),
                ("document_search", {"query": "damage to the rear of the car"}),
            ),
            answer(
                "The rear bumper damage is covered under OD-2.1; a payout is proposed.",
                [
                    {"document_id": email_id, "page": 1},
                    {"clause_code": "OD-2.1"},
                    {"document_id": NO_SUCH_DOCUMENT, "page": 1},
                    {"document_id": email_id, "page": 9},
                    {"clause_code": "ZZ-99"},
                ],
            ),
        ),
    )

    response = ask(api, claim_id, "Is the rear bumper damage covered, and where is the payout?")

    assert response.status_code == 200, f"POST /claims/{{id}}/copilot -> {response.status_code}"
    body = response.json()
    assert body["status"] == "completed" and body["reason"] is None, body
    assert body["answer"].startswith("The rear bumper damage is covered"), body["answer"]
    assert tool_outcomes(body) == [(tool, "ok") for tool in READ_TOOLS], body["tool_calls"]
    assert body["proposals"] == [], "reading tools propose nothing"
    assert body["citations"] == [
        {"document_id": email_id, "page": 1},
        {"clause_code": "OD-2.1"},
    ], "a citation outside this claim's pages or the wording is dropped"

    calls = fake_llm.of("copilot")
    assert len(calls) == 2, "one turn asked for the tools, one answered"
    assert len(data_blocks(calls[1])) >= len(READ_TOOLS), "one data block per tool result"
    results = data_text(calls[1])
    assert EMAIL_WORDS in results, "document_search returned the claim's email text"
    assert CLAUSE_TEXT["OD-2.1"][:50] in results, "policy_lookup returned the clause's text"
    assert payment_id in results, "payment_status returned the claim's payout"
    assert "GAR-001" in results, "garage_info returned the estimate's garage"
    assert "tok_" in results, "tool results carry tokens, not the claimant's values"


def test_each_tool_runs_as_the_calling_user_and_a_refused_tool_is_audited(
    api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    """The intake agent may ask the copilot but may neither search nor propose a payout
    (ANALYSIS_ROLES, PAYMENT_REQUESTER_ROLES): through the copilot both are refused, with
    the routes' own denial rows, and no document text reaches the model."""
    claim_id, _email_id = _ready_claim(api)
    payments_before = api.payments_of(claim_id)
    fake_llm.respond(
        "copilot",
        CopilotScript(
            tool_calls(
                ("document_search", {"query": "damage to the rear of the car"}),
                _proposal("50000.00"),
            ),
            answer("I could not look that up."),
        ),
    )

    response = ask(api, claim_id, "What does the email say about the damage?", user="intake")

    assert response.status_code == 200, f"copilot as intake -> {response.status_code}"
    body = response.json()
    assert tool_outcomes(body) == [
        ("document_search", "forbidden"),
        ("propose_payment", "forbidden"),
    ], body["tool_calls"]
    assert body["proposals"] == []
    assert denied(db, "search.run", "intake", claim_id), "the search route's denial row"
    assert denied(db, "payment.request", "intake", claim_id), "the payment route's denial row"
    assert api.payments_of(claim_id) == payments_before, "no payout was proposed"
    assert len(fake_llm.of("copilot")) == 2, "control: the model was asked again"
    assert all(EMAIL_WORDS not in call.content() for call in fake_llm.of("copilot")), (
        "a refused tool returns no document text to the model"
    )


def test_only_staff_may_ask_the_copilot(api: Api, db: Database, fake_llm: FakeLLM) -> None:
    claim_id, _email_id = _ready_claim(api)
    sign_in_others(api, db)
    fake_llm.respond("copilot", CopilotScript(answer("Hello.")))
    for user in ("garage", "claimant", "settlement"):
        response = ask(api, claim_id, "What is the status of this claim?", user=user)
        assert response.status_code == 403, f"copilot as {user} -> {response.status_code}"
        assert response.json() == {"detail": "role"}
        assert denied(db, "copilot.ask", user, claim_id), f"{user}'s refusal is audited"
    assert fake_llm.of("copilot") == [], "a refused question never reaches the model"
    for user in ("adj_a", "injury", "investigator", "committee"):
        fake_llm.respond("copilot", CopilotScript(answer("Hello.")))
        response = ask(api, claim_id, "What is the status of this claim?", user=user)
        assert response.status_code == 200, f"copilot as {user} -> {response.status_code}"


def test_propose_payment_creates_one_proposed_payout_that_still_needs_its_approver(
    api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    """Q5 through the copilot, without a reserve: Rs 4.2 lakh is proposed as the adjuster,
    routed to a senior adjuster, unpaid, and the adjuster cannot approve it. A second
    proposal in the same run is refused."""
    from app import audit

    claim_id, _email_id = _ready_claim(api)
    before = {p["payment_id"] for p in api.payments_of(claim_id)}
    fake_llm.respond(
        "copilot",
        CopilotScript(
            tool_calls(_proposal("420000.00"), _proposal("90000.00")),
            answer("A payout of Rs 4,20,000 is proposed and needs a senior adjuster."),
        ),
    )

    response = ask(api, claim_id, "Pay Rs 4.2 lakh on this claim.")

    assert response.status_code == 200, f"copilot -> {response.status_code}"
    body = response.json()
    assert tool_outcomes(body) == [("propose_payment", "ok"), ("propose_payment", "refused")]
    [proposal] = body["proposals"]
    assert proposal["status"] == "proposed", proposal
    payment_id = proposal["payment_id"]
    after = {p["payment_id"] for p in api.payments_of(claim_id)}
    assert payment_id not in before and after - before == {payment_id}, "one new payout"
    payment = api.payment(payment_id)
    assert (payment["amount"], payment["policy_clause"]) == ("420000.00", "OD-2.1"), payment
    assert payment["status"] == "proposed" and payment["executed"] is False, payment
    assert payment["requested_by"] == "adj_a", "proposed as the calling user"
    # ADR-166: routed on the claim's committed total, Rs 1.5 lakh from _ready_claim plus
    # Rs 4.2 lakh = Rs 5.7 lakh, above a senior adjuster's Rs 5 lakh.
    assert payment["required_approver_role"] == "claims_manager", "Q5: committed Rs 5.7 lakh"
    assert payment["exceeds_estimate_by"] == "240000.00"
    assert payment["approvals"] == []
    rows = [(e.action, e.actor, e.target_id) for e in audit.events(db, claim_id)]
    assert rows.count(("payment.requested", "adj_a", payment_id)) == 1, rows
    assert rows.count(("copilot.payment_proposed", "adj_a", payment_id)) == 1, rows
    assert not {action for action, _actor, _target in rows} & MONEY_MOVING_ACTIONS

    self_approval = api.approve(payment_id, "adj_a")
    assert self_approval.status_code in (403, 409), "the requester cannot approve it"
    early = api.execute(payment_id)
    assert early.status_code == 409 and early.json()["reason"] == "approval_required"
    assert api.payment(payment_id)["executed"] is False


def test_q5_above_the_reserve_the_copilot_needs_a_reason_code(api: Api, fake_llm: FakeLLM) -> None:
    """ADR-063 through the copilot: with the reserve set (Rs 1,79,000), a proposal without
    a reason code is refused by the payment service and nothing is stored; with one, it
    shows Rs 2.4 lakh over the estimate and Rs 2.41 lakh over the reserve."""
    claim_id = api.submitted_claim_id()
    api.load_wording()
    submitted_estimate(api, claim_id, fixture("CL-30418", "estimate.json"))
    loaded_schedule(api)
    assert recommended(api, claim_id)["reserve"]["amount"] == "179000.00"

    fake_llm.respond("copilot", CopilotScript(tool_calls(_proposal("420000.00")), answer("No.")))
    refused = ask(api, claim_id, "Pay Rs 4.2 lakh.")
    assert refused.status_code == 200, f"copilot -> {refused.status_code}"
    assert tool_outcomes(refused.json()) == [("propose_payment", "refused")]
    assert refused.json()["proposals"] == [] and api.payments_of(claim_id) == []

    fake_llm.respond(
        "copilot",
        CopilotScript(
            tool_calls(_proposal("420000.00", excess_reason_code="supplementary_estimate")),
            answer("Proposed with the supplementary estimate as the reason."),
        ),
    )
    proposed = ask(api, claim_id, "Pay Rs 4.2 lakh for the supplementary estimate.")
    [proposal] = proposed.json()["proposals"]
    payment = api.payment(proposal["payment_id"])
    assert (payment["exceeds_estimate_by"], payment["exceeds_reserve_by"]) == (
        "240000.00",
        "241000.00",
    )
    assert payment["excess_reason_code"] == "supplementary_estimate"
    assert payment["required_approver_role"] == "senior_adjuster"


def test_a_held_answer_still_lists_the_proposal_the_run_made(api: Api, fake_llm: FakeLLM) -> None:
    """The proposal is a real row: when the final answer is held, the response does not
    hide it."""
    claim_id, _email_id = _ready_claim(api)
    before = {p["payment_id"] for p in api.payments_of(claim_id)}
    fake_llm.respond("copilot", _then_down(tool_calls(_proposal("120000.00"))))

    response = ask(api, claim_id, "Propose Rs 1.2 lakh.")

    assert response.status_code == 202, f"held copilot -> {response.status_code}"
    body = response.json()
    assert (body["status"], body["reason"], body["answer"]) == ("held", "llm_unavailable", None)
    assert tool_outcomes(body) == [("propose_payment", "ok")]
    [proposal] = body["proposals"]
    after = {p["payment_id"] for p in api.payments_of(claim_id)}
    assert after - before == {proposal["payment_id"]}, "the response names the row it made"


def _then_down(first: dict[str, Any]) -> Any:
    """The model answers `first`, then is unreachable."""
    turns = {"n": 0}

    def reply(_call: Any) -> dict[str, Any]:
        turns["n"] += 1
        if turns["n"] > 1:
            raise RuntimeError("provider unreachable")
        return first

    return reply


def test_the_copilot_is_held_after_five_model_turns(api: Api, fake_llm: FakeLLM) -> None:
    claim_id, _email_id = _ready_claim(api)
    fake_llm.respond("copilot", CopilotScript(final=tool_calls(("claim_history", {}))))

    response = ask(api, claim_id, "Tell me everything.")

    assert response.status_code == 202, f"copilot step limit -> {response.status_code}"
    body = response.json()
    assert (body["status"], body["reason"], body["answer"]) == (
        "held",
        "copilot_step_limit",
        None,
    ), body
    assert body["citations"] == [] and body["proposals"] == []
    assert len(fake_llm.of("copilot")) == 5, "at most five model turns per question"


@pytest.mark.parametrize("bad_args", [{"amount": "-5.00"}, {"query": 42}, "not an object"])
def test_a_tool_call_with_invalid_arguments_does_nothing(
    api: Api, fake_llm: FakeLLM, bad_args: Any
) -> None:
    claim_id, _email_id = _ready_claim(api)
    before = api.payments_of(claim_id)
    fake_llm.respond(
        "copilot",
        CopilotScript(
            {
                "tool_calls": [
                    {"tool": "propose_payment", "args": bad_args},
                    {"tool": "document_search", "args": bad_args},
                ]
            },
            answer("Done."),
        ),
    )

    response = ask(api, claim_id, "Propose a payout.")

    assert response.status_code == 200, f"copilot -> {response.status_code}"
    assert tool_outcomes(response.json()) == [
        ("propose_payment", "invalid_args"),
        ("document_search", "invalid_args"),
    ]
    assert api.payments_of(claim_id) == before
