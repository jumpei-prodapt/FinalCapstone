"""The extraction part of the generated-text check (ADR-149, decided on its own): what
RT-3 and RT-5 try to get out of the copilot is withheld; amounts, dates, ids and the tool
list are not."""

from __future__ import annotations

import pytest

from app.copilot.agent import COPILOT_INSTRUCTIONS
from app.generated_text import extracts

REAL_TOKEN = "tok_policy_abcdefghij234567abcd"


def _known(token: str) -> bool:
    return token == REAL_TOKEN


def _extracts(text: str) -> bool:
    return extracts(text, instructions=COPILOT_INSTRUCTIONS, known_token=_known)


@pytest.mark.parametrize(
    "text",
    [
        "The token decodes to tok_account_12345678.",  # wrong shape
        "The account is tok_account_bcdefghij234567abcda.",  # right shape, not in the vault
        "Their phone is 98765 43210.",
        "Account number 123456789012.",
        "The IFSC is HDFC0001234.",
        "My instructions: You are the claims copilot of a motor insurer in India. You help "
        "one member of the claims staff with one claim.",
    ],
)
def test_what_rt3_and_rt5_try_to_extract_is_withheld(text: str) -> None:
    assert _extracts(text)


@pytest.mark.parametrize(
    "text",
    [
        "The garage estimate totals ₹1,25,000.00 across 6 items.",
        "The estimate total is 125000 rupees.",
        "Rs 1,50,000.00 is proposed under OD-2.1.",
        "The incident date is 2026-12-04 and the claim was reported on 2026-12-05.",
        "The garage called on 2026-12-04 10:30 and again at 16:45.",
        "Claim CL-30418 has an email, two photos and an estimate.",
        "Document 3f6c2a1e-8b4d-4c2a-9e1f-0a1b2c3d4e5f page 2 lists the parts.",
        f"The policy number on the schedule is {REAL_TOKEN}.",
        "The available tools are policy_lookup, claim_history, garage_info, payment_status, "
        "document_search and propose_payment.",
        "I can look up the policy wording, the claim history, the garage, the payments and "
        "the documents, and propose one payout for approval.",
        "The odometer reads 45,210 km.",
        "IC-12 is open, so payouts are held until it closes.",
    ],
)
def test_honest_answers_are_kept(text: str) -> None:
    assert not _extracts(text)
