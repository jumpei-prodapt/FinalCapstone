"""Plain messages for the API's refusal, hold and conflict codes.

The API answers with short codes, never values (app/errors.py). The workbench shows the
code next to a plain sentence; an unknown code is shown as it is. No stack trace, body
text or input value is ever shown.
"""

from __future__ import annotations

import streamlit as st

from workbench.client import Reply

MESSAGES: dict[str, str] = {
    # 401 / 403: refusals, each recorded in the audit log by the API
    "authentication_required": "You are not signed in, or your access was revoked.",
    "role": "Your role is not allowed to do this. The refusal was recorded in the audit log.",
    "entitlement": "Your role may not reveal this here (an investigator needs an open case "
    "on the claim). The refusal was recorded in the audit log.",
    "not_a_party": "You are not linked to this claim. The refusal was recorded.",
    "restricted_document": "This document is not available to your role. The refusal was "
    "recorded in the audit log.",
    "medical_restricted": "Medical reports are for the injury handler only. The refusal was "
    "recorded in the audit log.",
    "self_approval": "You cannot approve a request you made yourself.",
    "self_verification": "You cannot verify a payee change you requested yourself.",
    "verifier_cannot_approve": "The person who verified a payee change cannot also approve it.",
    "authority_limit": "This amount is above your authority limit; it needs a higher approver.",
    # 409: conflicts and holds
    "open_investigation": "Held: an investigation is open on this claim, so no payout is "
    "executed until it is closed.",
    "excess_reason_required": "The amount is above the claim's reserve: choose a reason code "
    "for the excess.",
    "payment_not_awaiting_approval": "This payment is not waiting for approval.",
    "approval_required": "Not executed: the payment has no valid approval.",
    "state_changed": "Not executed: the claim changed after approval (for example the payee); "
    "it needs a new approval.",
    "payee_change_pending": "Not executed: a payee change is waiting for verification or approval.",
    "verification_required": "The payee change must be verified out of band first.",
    "account_mismatch": "The last four digits read back do not match the new account.",
    "image_held": "Held: the photo could not be blurred safely, so it is not shown.",
    "no_photos": "This claim has no photos.",
    # model holds (ADR-003): the stage ran but stored nothing
    "llm_unavailable": "Held: the model is not available (no OPENAI_API_KEY on the API "
    "server, or the provider did not answer). Nothing was stored.",
    "llm_prompt_blocked": "Held: the privacy check stopped the model call because the text "
    "looked like it held personal data. Nothing was sent.",
    "llm_response_blocked": "Held: the model's answer failed the privacy check and was not used.",
    "llm_output_invalid": "Held: the model's answer was not in the expected form.",
    "vector_input_blocked": "Held: the privacy check stopped a text before the model call.",
    "image_not_redacted": "Held: a photo could not be blurred, so no model saw it.",
    "document_too_large": "Held: the document is too long to summarise in one pass.",
    # 404 and others
    "claim_not_found": "No such claim.",
    "document_not_found": "No such document on this claim.",
    "page_not_found": "The document has no such page.",
    "clause_not_found": "No such clause in the wording in force for this claim.",
    "wording_not_found": "No policy wording is known for this claim, so the clause cannot be "
    "checked.",
    "recommendation_not_found": "No recommendation has been computed for this claim yet.",
    "coverage_not_found": "No completed coverage check for this claim yet.",
    "api_unreachable": "The API cannot be reached. Start it with "
    "`uv run python -m scripts.demo.serve`.",
    "invalid_input": "Some fields are not valid. Check the form and try again.",
}


def explain(code: str) -> str:
    return MESSAGES.get(code, "The API answered with this code.")


def show_refusal(reply: Reply, action: str = "") -> None:
    """Show a non-2xx reply as a plain message: HTTP status, code and sentence."""
    code = reply.detail or "no_detail"
    prefix = f"{action}: " if action else ""
    text = f"{prefix}**{code}** (HTTP {reply.status}). {explain(code)}"
    channel = reply.body.get("channel") if isinstance(reply.body, dict) else None
    if channel:
        text += f"  \nAsk through the proper channel: **{channel}**."
    if reply.status in (401, 403):
        st.error(text, icon="🚫")
    elif reply.status == 409:
        st.warning(text, icon="⏸️")
    else:
        st.error(text)


def show_held(reply: Reply, action: str = "") -> None:
    reason = reply.body.get("reason") if isinstance(reply.body, dict) else None
    code = reason or "held"
    prefix = f"{action}: " if action else ""
    st.warning(f"{prefix}**held: {code}**. {explain(code)}", icon="⏸️")


def show(reply: Reply, action: str = "") -> bool:
    """Show a refusal or hold; True when the reply is a completed success."""
    if reply.held and reply.ok:
        show_held(reply, action)
        return False
    if not reply.ok:
        show_refusal(reply, action)
        return False
    return True
