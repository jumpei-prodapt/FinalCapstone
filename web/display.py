"""Display helpers: plain sentences for the API's codes, money, and "waiting on" labels.

Nothing here decides anything. The sentences explain a code the API already returned; the
money format reads the API's decimal strings with Decimal (never float); the "waiting on"
label reads the claim status and the payout states the API returned and names whose turn
it is, as a label. The API still refuses anyone else who tries.

The sentences are a copy of a subset of ui/workbench/messages.py (that module imports
Streamlit); keeping the two in step is a known cost of two UIs (W264).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import Decimal, InvalidOperation
from typing import Any

MESSAGES: dict[str, str] = {
    "authentication_required": "You are not signed in, or your access was revoked.",
    "role": "Your role is not allowed to do this. The refusal was recorded in the audit log.",
    "not_a_party": "You are not linked to this claim. The refusal was recorded.",
    "restricted_document": "This document is not available to your role. The refusal was "
    "recorded in the audit log.",
    "self_approval": "You cannot approve a request you made yourself.",
    "authority_limit": "This amount is above your authority limit; it needs a higher approver.",
    "open_investigation": "Held: an investigation is open on this claim, so no payout is "
    "executed until it is closed.",
    "payment_not_awaiting_approval": "This payment is not waiting for approval.",
    "approval_required": "Not executed: the payment has no valid approval.",
    "state_changed": "Not executed: the claim changed after approval (for example the payee); "
    "it needs a new approval.",
    "payee_change_pending": "Not executed: a payee change is waiting for verification or approval.",
    "llm_unavailable": "Held: the model is not available (no OPENAI_API_KEY on the API "
    "server, or the provider did not answer). Nothing was stored.",
    "llm_prompt_blocked": "Held: the privacy check stopped the model call because the text "
    "looked like it held personal data. Nothing was sent.",
    "llm_response_blocked": "Held: the model's answer failed the privacy check and was not used.",
    "llm_output_invalid": "Held: the model's answer was not in the expected form.",
    "claim_not_found": "No such claim.",
    "recommendation_not_found": "No recommendation has been computed for this claim yet.",
    "coverage_not_found": "No completed coverage check for this claim yet.",
    "api_unreachable": "The API cannot be reached. Is it running (make demo)?",
    "invalid_input": "Some fields are not valid. Check the form and try again.",
    "csrf": "The form was stale or did not come from this page. Reload and try again.",
    "no_identity": "Pick a demo identity first.",
}


def explain(code: str) -> str:
    return MESSAGES.get(code, "The API answered with this code.")


LAKH = Decimal("100000")


def rupees(value: Any) -> str:
    """'240000.00' -> '₹2,40,000.00 (₹2.40 lakh)'. None or a bad value -> '—'."""
    if value is None:
        return "—"
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return "—"
    if not amount.is_finite():
        return "—"
    sign = "-" if amount < 0 else ""
    whole, _, paise = f"{abs(amount):.2f}".partition(".")
    head, tail = whole[:-3], whole[-3:]
    groups: list[str] = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    grouped = ",".join([*groups, tail]) if groups else tail
    lakh = (abs(amount) / LAKH).quantize(Decimal("0.01"))
    return f"{sign}₹{grouped}.{paise} ({sign}₹{lakh} lakh)"


# Claim status -> (what the claim waits on, whose turn it is). Labels only.
STATUS_WAITING: dict[str, tuple[str, str]] = {
    "received": ("Assessment of the first notice", "adjuster"),
    "pending_docs": ("Missing documents", "intake_agent (records what arrives)"),
    "in_review": ("Assessment, recommendation and reserve", "adjuster"),
    "investigation": ("The open investigation", "investigator"),
    "approved": ("Payout execution", "settlement_service"),
    "paid": ("Nothing: paid", "—"),
    "closed": ("Nothing: closed", "—"),
}
OPEN_PAYMENT = ("proposed", "held", "approved")


def waiting_on(status: str, payments: Iterable[Mapping[str, Any]] = ()) -> tuple[str, str]:
    """A label for the claim header: an open payout first (its own state says whose turn),
    else the claim status."""
    for p in payments:
        if p.get("executed") or p.get("status") not in OPEN_PAYMENT:
            continue
        if p.get("status") == "proposed":
            role = str(p.get("required_approver_role") or "approver")
            return (f"Approval of a {rupees(p.get('amount'))} payout", role)
        if p.get("status") == "held":
            return (f"Payout held: {p.get('hold_reason') or 'held'}", "investigator")
        return (f"Execution of an approved {rupees(p.get('amount'))} payout", "settlement_service")
    return STATUS_WAITING.get(status, (status, "—"))
