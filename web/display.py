"""Display helpers: plain sentences for the API's codes, money, and "waiting on" labels.

Nothing here decides anything. The sentences explain a code the API already returned; the
money format reads the API's decimal strings with Decimal (never float); the "waiting on"
label reads the claim status and the payout states the API returned and names whose turn
it is, as a label. The API still refuses anyone else who tries.

The sentences began as a copy of a subset of the removed workbench's messages
(W261, closed by ADR-169: this is now the only copy).
"""

from __future__ import annotations

import re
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
    "excess_reason_required": (
        "The total exceeds the reserve. Select the reason for the excess and submit again."
    ),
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
    "idempotency_key_required": "The form had no key against double submission. Reload the "
    "page and send it again; nothing was sent to the API.",
    "page_not_found": "There is no such page in the web UI.",
    "empty_file": "No file was chosen, or the file is empty. Nothing was stored.",
    "unsupported_file": "Intake cannot read this file (PDF, JPG or PNG). Nothing was stored.",
    "upload_too_large": "The file is larger than the limit (10 MB here). Nothing was stored.",
    "length_required": "The upload did not state its size, so it was not read. Nothing was stored.",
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


def rupees(value: Any, *, with_lakh: bool = True) -> str:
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
    formatted = f"{sign}₹{grouped}.{paise}"
    if not with_lakh:
        return formatted
    lakh = (abs(amount) / LAKH).quantize(Decimal("0.01"))
    return f"{formatted} ({sign}₹{lakh} lakh)"


# Claim status -> (what the claim waits on, whose turn it is). Labels only.
STATUS_WAITING: dict[str, tuple[str, str]] = {
    "received": ("Assessment of the first notice", "adjuster"),
    "pending_docs": ("Missing documents", "intake_agent"),
    "in_review": ("Assessment, recommendation and reserve", "adjuster"),
    "investigation": ("The open investigation", "investigator"),
    "approved": ("Payout execution", "settlement_service"),
    "paid": ("Nothing: paid", "—"),
    "closed": ("Nothing: closed", "—"),
}
OPEN_PAYMENT = ("proposed", "held", "approved")
# An open payee change: its step and who usually takes it (a label, as above).
PAYEE_WAITING: dict[str, tuple[str, str]] = {
    "pending_verification": ("call-back verification", "adjuster"),
    "pending_approval": ("approval", "senior_adjuster"),
}


def waiting_on(
    status: str,
    payments: Iterable[Mapping[str, Any]] = (),
    payee: Mapping[str, Any] | None = None,
    translations: Mapping[str, str] | None = None,
) -> tuple[str, str]:
    """A label for the claim header: an open payee change first (payouts wait until it is
    decided, ADR-070), then an open payout (its own state says whose turn), else the claim
    status."""

    def phrase(text: str, **values: Any) -> str:
        return (translations or {}).get(text, text).format(**values)

    if payee is not None and payee.get("status") in PAYEE_WAITING:
        stage, actor = PAYEE_WAITING[str(payee.get("status"))]
        return phrase(
            "Payee change v{version}: {stage}",
            version=payee.get("payee_version"),
            stage=phrase(stage),
        ), actor
    for p in payments:
        if p.get("executed") or p.get("status") not in OPEN_PAYMENT:
            continue
        if p.get("status") == "proposed":
            role = str(p.get("required_approver_role") or "approver")
            return phrase("Approval of a {amount} payout", amount=rupees(p.get("amount"))), role
        if p.get("status") == "held":
            return (f"Payout held: {p.get('hold_reason') or 'held'}", "investigator")
        return phrase(
            "Execution of an approved {amount} payout", amount=rupees(p.get("amount"))
        ), "settlement_service"
    return STATUS_WAITING.get(status, (status, "—"))


# --- the redesign (ADR-151, third revision): words for the screens, read from the API ---

# Claim status -> (plain words, tone). The API's code is shown beside the words.
STATUS_TAGS: dict[str, tuple[str, str]] = {
    "received": ("New claim", "info"),
    "pending_docs": ("Waiting for documents", "warn"),
    "in_review": ("In assessment", "info"),
    "investigation": ("Under investigation", "warn"),
    "approved": ("Payout approved", "info"),
    "paid": ("Paid", "ok"),
    "closed": ("Closed", "ok"),
}
SETTLED = frozenset({"paid", "closed"})
# The claim's steps, as the stepper shows them.
STEPS = ("First notice", "Assessment", "Payout approval", "Payment", "Closed")
# Where the next piece of work sits on the claim page, by the step the claim is on.
STEP_TAB = ("assessment", "assessment", "payments", "payments", "audit")
REASON_LABELS = {
    "all_checks_clear": "All checks cleared.",
    "investigation_open": "Review the open investigation.",
    "fraud_signal_open": "An investigator needs to review the open fraud signal.",
    "coverage_not_met": "Check the policy conditions marked unmet.",
    "coverage_unclear": "Check the missing evidence for unclear coverage.",
    "document_unread": "Some document text could not be read.",
    "claimant_identity_unverified": "Confirm the claimant's identity.",
    "facts_pending_review": "Extracted facts need review.",
    "reserve_not_computed": "Check the inputs needed to calculate the reserve.",
    "reserve_provisional": "The reserve is provisional. Check unresolved estimate lines.",
    "reserve_above_fast_track_limit": "The reserve exceeds the fast track limit.",
    "late_notice": "Review the delay in reporting the incident.",
}
REC_LABELS = {
    "fast_track": "Fast track",
    "standard_review": "Standard review",
    "refer_to_investigation": "Refer to investigation",
}


def status_tag(status: str) -> tuple[str, str]:
    return STATUS_TAGS.get(status, (status or "—", "info"))


# The open payee change's step -> the words on the claim's next-step button.
PAYEE_NEXT = {
    "pending_verification": "Verify payee change",
    "pending_approval": "Decide payee change",
}


def open_payee_change(changes: Any) -> Mapping[str, Any] | None:
    """The latest payee change still waiting for verification or approval, from the API's
    payee history (GET /claims/{id}/payee-changes); None when none is open."""
    if not isinstance(changes, list):
        return None
    pending = [c for c in changes if isinstance(c, Mapping) and c.get("status") in PAYEE_NEXT]
    return max(pending, key=lambda c: int(c.get("payee_version") or 0)) if pending else None


def open_payment(payments: Iterable[Mapping[str, Any]]) -> Mapping[str, Any] | None:
    """The payout a reader looks at first: the newest one not executed and still open."""
    open_ = [
        p
        for p in payments
        if isinstance(p, Mapping) and not p.get("executed") and p.get("status") in OPEN_PAYMENT
    ]
    return open_[-1] if open_ else None


def step(status: str, payments: Iterable[Mapping[str, Any]] = ()) -> int:
    """Which of STEPS the claim is on, 0-4: a label read from the API's claim status and
    payout states. It decides nothing."""
    pays = [p for p in payments if isinstance(p, Mapping)]
    if current := open_payment(pays):
        return 3 if current.get("status") == "approved" else 2
    if status in SETTLED or any(p.get("executed") for p in pays):
        return 4
    if status == "approved":
        return 3
    if status in ("in_review", "investigation"):
        return 1
    return 0


def decimal_or_none(value: Any) -> Decimal | None:
    try:
        amount = Decimal(str(value))
    except InvalidOperation:
        return None
    return amount if amount.is_finite() else None


def positive(value: Any) -> bool:
    """True for an API amount above zero (Decimal, never float)."""
    amount = decimal_or_none(value)
    return amount is not None and amount > 0


def meters(pairs: Iterable[tuple[str, Any]]) -> list[tuple[str, Any, str, str]]:
    """(label, amount, value, max) for <meter> bars compared side by side, scaled to the
    largest amount. The CSP allows no inline style, so the bar is a <meter> element."""
    items = [(name, value, decimal_or_none(value)) for name, value in pairs]
    largest = max((a for _, _, a in items if a is not None and a > 0), default=Decimal(0))
    return [
        (name, value, f"{a:.2f}" if a is not None and a > 0 else "0", f"{largest:.2f}")
        for name, value, a in items
    ]


# The API's token shape (app/privacy/free_text.py TOKEN), copied: web/ imports nothing from
# app/. A field that is wholly a token (a place word a recogniser took for a name) is shown
# as "hidden value" in the lists; the masked-identifiers panel still shows the tokens.
TOKEN = re.compile(r"^tok_[a-z]+_[a-z2-7]{20}$")


def is_token(value: Any) -> bool:
    return isinstance(value, str) and TOKEN.match(value) is not None


def location_label(value: str, hidden: str) -> str:
    """A location can include both a token and a city. Keep the readable part."""
    return ", ".join(
        hidden if is_token(part.strip()) else part.strip() for part in value.split(",")
    )
