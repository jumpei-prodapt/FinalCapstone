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
    "role": "Your role is not allowed to do this. The attempt was recorded in the audit log.",
    "not_a_party": "You are not linked to this claim. The attempt was recorded.",
    "restricted_document": "This document is not available to your role. The attempt was "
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
    "open_fraud_signal": "Held: a fraud signal on this claim is open. An investigator looks at "
    "it and either dismisses it with a reason or opens an investigation; the payout waits.",
    "fraud_check_failed": "Held: the fraud check could not run, so the payout waits until it "
    "runs again. Nothing about the claim was decided.",
    "llm_unavailable": "Held: the model is not available (no OPENAI_API_KEY on the API "
    "server, or the provider did not answer). Nothing was stored.",
    "llm_prompt_blocked": "Held: the privacy check stopped the model call because the text "
    "looked like it held personal data. Nothing was sent.",
    "llm_response_blocked": "Held: the model's answer failed the privacy check and was not used.",
    "llm_output_invalid": "Held: the model's answer was not in the expected form.",
    "claim_not_found": "No such claim.",
    "fraud_check_not_found": "No fraud check has run on this claim yet.",
    "confirm_required": "Tick the box to say you checked the evidence, the amount and the "
    "payee version. Nothing was sent to the API.",
    "recommendation_not_found": "No recommendation has been computed for this claim yet.",
    "coverage_not_found": "No completed coverage check for this claim yet.",
    "api_unreachable": "The API cannot be reached. Is it running (make demo)?",
    "invalid_input": "Some fields are not valid. Check the form and try again.",
    "csrf": "The form was stale or did not come from this page. Reload and try again.",
    "no_identity": "Pick a demo identity first.",
    "idempotency_key_required": "The form had no key against double submission. Reload the "
    "page and send it again; nothing was sent to the API.",
    "page_not_found": "There is no such page in the web UI.",
    "internal_error": "The web UI could not draw this page. Nothing was changed by it; try again.",
}
HELD = "Held: the stage ran but gave no usable answer, so nothing was stored. The code says why."
OTHER = "The API answered with this code."


def explain(code: str, held: bool = False) -> str:
    """A fixed sentence for a code. A hold whose reason is not listed here (a new reason the
    API adds later) still gets the fixed hold sentence, never text from the answer."""
    if code in MESSAGES:
        return MESSAGES[code]
    return HELD if held else OTHER


# A few of the API's codes are words a reader takes for the system turning a claim down,
# though none is: an access attempt the API stopped, an approver's answer on a payment or a
# payee change, a monitoring count. On screen they get these labels (ADR-151: no rejection
# words on a page); the API's rows and codes are unchanged, and data-code keeps the code.
CODE_LABELS = {
    "denied": "stopped",
    "refused": "stopped",
    "declined": "sent_back",
    "rejected": "not_approved",
    "denials": "stopped_attempts",
    "unknown_tool_denials": "unknown_tool_stops",
}


def label(value: Any) -> Any:
    """The screen label of a code; any other value is returned as it is."""
    return CODE_LABELS.get(value, value) if isinstance(value, str) else value


def outcome_label(outcome: Any) -> str:
    return str(label(outcome))


def audit_rows(body: Any) -> list[dict[str, Any]]:
    """The API's audit or security-event rows, with the outcome shown as its label."""
    if not isinstance(body, list):
        return []
    return [
        {**row, "outcome": outcome_label(row.get("outcome"))}
        for row in body
        if isinstance(row, dict)
    ]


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


# Claim status -> (screen label, tone). Labels only; the API's status is shown beside it.
STATUS_TAGS: dict[str, tuple[str, str]] = {
    "received": ("Received", "info"),
    "pending_docs": ("Documents pending", "warn"),
    "in_review": ("In review", "info"),
    "investigation": ("Payment on hold", "error"),
    "approved": ("Payment approved", "info"),
    "paid": ("Paid", "ok"),
    "closed": ("Closed", "ok"),
}
SETTLED = frozenset({"paid", "closed"})
STAGES = ("Intake", "Assessment", "Payment request", "Approval", "Settlement")


def status_tag(status: str) -> tuple[str, str]:
    return STATUS_TAGS.get(status, (status or "—", "fine"))


def stage(status: str, payments: Iterable[Mapping[str, Any]] = (), assessed: bool = False) -> int:
    """Where the claim stands on the stage bar, 0-4: a label read from the API's claim status
    and payout states (and whether a recommendation exists). It decides nothing."""
    pays = [p for p in payments if isinstance(p, Mapping)]
    if status in SETTLED or any(p.get("executed") for p in pays):
        return 4
    if any(p.get("status") in ("approved", "held") for p in pays) or status == "approved":
        return 3
    if any(p.get("status") == "proposed" for p in pays):
        return 2
    if assessed or status == "in_review":
        return 1
    return 0


def open_payment(payments: Iterable[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    """The payout a reader looks at first: the newest one not executed, else the newest."""
    pays = [p for p in payments if isinstance(p, Mapping)]
    for p in reversed(pays):
        if not p.get("executed") and p.get("status") in OPEN_PAYMENT:
            return p
    return pays[-1] if pays else None


def ratio(part: Any, whole: Any) -> int:
    """A bar length 0-100 for the amounts compared (Decimal, never float)."""
    try:
        a, b = Decimal(str(part)), Decimal(str(whole))
    except InvalidOperation:
        return 0
    if not a.is_finite() or not b.is_finite() or b <= 0 or a <= 0:
        return 0
    return int(min(a / b, Decimal(1)) * 100)


# The recommendation's codes as the V3 mock words them; the code is kept beside the label.
REC_LABELS = {
    "fast_track": "Fast-track candidate",
    "standard_review": "Standard review",
    "refer_to_investigation": "Refer for investigation",
}


def bars(pairs: Iterable[tuple[str, Any]]) -> list[tuple[str, Any, int]]:
    """(label, amount, length 0-100) for amounts compared side by side, scaled to the largest."""
    items = list(pairs)
    largest: Decimal = Decimal(0)
    for _, value in items:
        try:
            amount = Decimal(str(value))
        except InvalidOperation:
            continue
        if amount.is_finite() and amount > largest:
            largest = amount
    return [(name, value, ratio(value, largest)) for name, value in items]


def positive(value: Any) -> bool:
    """True for an API amount above zero (Decimal, never float)."""
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return False
    return amount.is_finite() and amount > 0
