"""Claim (請求): the claim as this user may see it, its documents, the recommendation and
reserve with their basis, investigation cases and notes, and the audit trail.

Q1 (reserve basis, missing documents), the role difference on one claim (PLAN.md 8), and
Q6 (a garage asking for the medical report) start here. Every call is the API's decision.

"Ask Copilot about this claim" opens the claim-scoped copilot panel (ADR-130): pinned, the
right column of this screen; unpinned, a right-side dialog.
"""

from __future__ import annotations

from typing import Any

import streamlit as st
from workbench import client, copilot_panel, messages, widgets
from workbench.identity import role
from workbench.money import rupees

INVESTIGATION_REASONS = [
    "photo_reuse",
    "inflated_estimate",
    "payee_change_before_settlement",
    "garage_cluster",
    "shared_bank_account",
    "shared_phone",
    "late_reporting",
    "inconsistent_statements",
    "document_tampering",
    "other",
]


CLAIM_LABELS = {
    "received": "Received",
    "pending_docs": "Waiting for documents",
    "in_review": "In review",
    "investigation": "Under investigation",
    "approved": "Approved",
    "paid": "Paid",
    "closed": "Closed",
}


def show_claim(claim: dict[str, Any]) -> None:
    st.subheader(str(claim["claim_id"]), anchor=False)
    label = CLAIM_LABELS.get(claim.get("status"), "Status unavailable")
    st.badge(label, color="gray")
    st.caption(
        f"Incident: {claim.get('incident_type', '—')} on {claim.get('incident_date', '—')}"
        f" · Reported: {claim.get('reported_date', '—')}"
    )
    if "estimate_amount" not in claim:
        st.caption(
            "Party view (claimant or garage): status and dates only. No tokens, reserve, "
            "approver or free text are sent to this role."
        )
        return
    # Information for the adjuster, never a fraud signal (ADR-123 option 4).
    age = claim.get("policy_age_days")
    policy = "schedule not loaded" if age is None else f"{age} days old at the incident"
    days = claim.get("days_to_report")
    elapsed = (
        "1 day" if days == 1 else f"{days} days" if days is not None else "an unknown interval"
    )
    st.caption(
        f"Reported {elapsed} after the incident"
        f" (notice over 7 days means standard review, CN-1) · policy {policy}."
        " Shown for context only; it does not change the recommendation."
    )
    # Claim text comes from forms and emails: shown literally (ADR-097).
    widgets.plain(f"Location: {claim['location']}")
    widgets.plain(f"Description: {claim['description']}")
    left, right = st.columns(2)
    left.markdown(f"**Garage estimate** {rupees(claim['estimate_amount'])}")
    right.markdown(f"**Reserve** {rupees(claim.get('reserve'))}")
    with st.expander("Masked identifiers"):
        st.caption("Tokens only; the clear values stay in the vault.")
        claimant = claim.get("claimant", {})
        payee = claim.get("payee", {})
        widgets.table(
            [
                {"field": "policy number", "value": widgets.masked(claim.get("policy_number"))},
                {"field": "vehicle reg", "value": widgets.masked(claim.get("vehicle_reg"))},
                {"field": "VIN", "value": widgets.masked(claim.get("vin"))},
                {"field": "claimant name", "value": widgets.masked(claimant.get("name"))},
                {"field": "claimant phone", "value": widgets.masked(claimant.get("phone"))},
                {
                    "field": f"payee account (version {payee.get('version')})",
                    "value": widgets.masked(payee.get("account_token")),
                },
                {"field": "payee verification", "value": payee.get("verification", "—")},
            ]
        )


def claim_sections(claim_id: str) -> None:
    """Keep the claim identity visible above each section of the V3 workbench."""
    reply = client.get(f"/claims/{claim_id}")
    if messages.show(reply, "Claim"):
        with st.container(border=True):
            st.caption("CLAIM OVERVIEW")
            show_claim(reply.body)

    if role() in ("garage", "claimant"):
        # The API is still authoritative. Do not request insurer-only data for parties.
        show_documents(claim_id)
        st.caption("The rest of this screen is for insurer staff.")
        return

    # Use native tabs, preserving the widgets and API requests of the existing screen.
    # Opening a tab itself never sends a write request. Keyed and state-tracked, so Pin/
    # Unpin (which moves these sections into or out of a column) and an action's redraw
    # keep the chosen tab (same fix as approvals_tab, PR #75).
    overview, evidence, investigation, audit = st.tabs(
        ["Assessment", "Evidence", "Investigation", "Audit"],
        key="claim_sections",
        on_change="rerun",
    )
    with overview:
        show_assessment(claim_id)
    with evidence:
        show_documents(claim_id)
        st.caption(
            "For policy checks or damage photos, use Coverage checklist or Photos in the sidebar."
        )
    with investigation:
        show_investigations(claim_id)
    with audit:
        show_audit(claim_id)


def show_documents(claim_id: str) -> None:
    st.subheader("Documents")
    docs = client.get(f"/claims/{claim_id}/documents")
    if messages.show(docs, "Documents"):
        widgets.table(
            docs.body,
            ["document_id", "kind", "ocr_status", "page_count", "link", "received_at"],
        )
    with st.expander("Open a document by id"):
        st.caption(
            "Asks GET /documents/{id}. A party asking for a document outside its list (a "
            "medical report, say) gets a refusal with the proper channel, and it is audited."
        )
        document_id = st.text_input("Document id", key="open_document_id")
        if st.button("Open document", key="open_document") and document_id.strip():
            opened = client.get(f"/documents/{document_id.strip()}")
            if messages.show(opened, "Open document"):
                body = opened.body
                st.markdown(
                    f"**{body.get('kind')}**, {body.get('page_count')} page(s), "
                    f"OCR {body.get('ocr_status', '—')}"
                )
                if body.get("text"):
                    st.text_area("Text (tokenised)", body["text"], height=240, disabled=True)


def show_assessment(claim_id: str) -> None:
    st.subheader("Recommendation and reserve")
    st.caption(
        "The recommendation is fast_track, standard_review or refer_to_investigation. The "
        "system only recommends; a person makes every decision on the claim."
    )
    if st.button("Compute recommendation and reserve", key="recommend"):
        computed = client.post(f"/claims/{claim_id}/recommendation")
        messages.show(computed, "Recommendation")
    current = client.get(f"/claims/{claim_id}/recommendation")
    if current.detail == "recommendation_not_found":
        st.info("No recommendation computed yet for this claim.")
    elif messages.show(current, "Recommendation"):
        rec = current.body
        st.markdown(f"### `{rec['recommendation']}`")
        st.caption(f"Rules version {rec['rules_version']}")
        st.markdown("**Reasons, each with its evidence**")
        widgets.table(
            [
                {
                    "reason": r["code"],
                    "stage": r["stage"],
                    "evidence": "; ".join(f"{e['type']}:{e['id']}" for e in r["evidence"]),
                }
                for r in rec["reasons"]
            ]
        )
        st.markdown("**Stages**")
        widgets.table([{"stage": k, "state": v} for k, v in rec["stages"].items()])
        reserve = rec.get("reserve")
        if reserve:
            st.markdown(
                f"**Reserve {rupees(reserve['amount'])}** ({reserve['status']}) from the "
                f"garage estimate {rupees(reserve['estimate_total'])}, wording "
                f"{reserve['wording']['product_code']} {reserve['wording']['version']}, "
                f"zero depreciation {'yes' if reserve['zero_depreciation'] else 'no'}"
            )
            st.markdown("How the reserve was computed (each step cites its clause):")
            widgets.table(
                [
                    {
                        "step": s["step"],
                        "clause": s["clause_code"],
                        "amount": rupees(s["amount"]),
                        "subtotal": rupees(s["subtotal"]),
                    }
                    for s in reserve["steps"]
                ]
            )
            st.markdown("Estimate lines:")
            widgets.table(
                [
                    {
                        "line": line["line_no"],
                        "amount": rupees(line["amount"]),
                        "material": line["material"] or "—",
                        "depreciation": rupees(line["depreciation"]),
                        "clause": line["clause_code"],
                    }
                    for line in reserve["lines"]
                ]
            )
        else:
            st.info("No reserve: see the reserve reason above (for example a missing input).")


def show_investigations(claim_id: str) -> None:
    st.subheader("Investigation cases")
    if st.button("Show investigation cases", key="show_cases"):
        cases = client.get(f"/claims/{claim_id}/investigations")
        if messages.show(cases, "Investigation cases"):
            widgets.table(
                cases.body, ["case_id", "status", "reason_code", "opened_by", "opened_at"]
            )
            st.session_state["cases"] = cases.body
    if role() == "investigator":
        with st.form("open_case"):
            st.markdown("**Open an investigation** (investigator only; holds every payout)")
            reason = st.selectbox("Reason code", INVESTIGATION_REASONS)
            signal_id = st.text_input("Fraud signal id to cite (optional)")
            if st.form_submit_button("Open investigation"):
                body: dict[str, Any] = {"reason_code": reason}
                if signal_id.strip():
                    body["signal_id"] = signal_id.strip()
                opened_case = client.post(f"/claims/{claim_id}/investigations", body)
                if messages.show(opened_case, "Open investigation"):
                    st.success(f"Case {opened_case.body['case_id']} opened; payouts are held.")

    with st.expander("Investigation notes (investigator only)"):
        case_id = st.text_input("Case id", key="notes_case_id")
        note = st.text_area("New note", key="notes_text")
        col_a, col_b = st.columns(2)
        if col_a.button("Read notes", key="read_notes") and case_id.strip():
            notes = client.get(f"/investigations/{case_id.strip()}/notes")
            if messages.show(notes, "Notes"):
                widgets.table(notes.body, ["created_at", "author", "text"])
        if col_b.button("Add note", key="add_note") and case_id.strip() and note.strip():
            added = client.post(f"/investigations/{case_id.strip()}/notes", {"text": note})
            if messages.show(added, "Add note"):
                st.success("Note added (stored tokenised).")


def show_audit(claim_id: str) -> None:
    st.subheader("Audit trail")
    st.caption("Ids, actions, outcomes and reason codes only; rows never hold personal values.")
    if st.button("Show audit trail", key="show_audit"):
        trail = client.get(f"/claims/{claim_id}/audit")
        if messages.show(trail, "Audit trail"):
            st.caption(f"{len(trail.body)} rows, newest first (time in UTC).")
            widgets.table(
                [
                    {
                        "seq": row["seq"],
                        "time": row["ts"][11:19],
                        "actor": row["actor"],
                        "action": row["action"],
                        "outcome": row["outcome"],
                        "reason": row["reason"] or "—",
                        "target": (row["target_id"] or "—")[:13],
                    }
                    for row in reversed(trail.body)
                ]
            )


st.caption("MOTOR CLAIMS WORKBENCH")
st.title("Claim 請求")
with st.container(border=True):
    selector, action = st.columns([3, 2], vertical_alignment="bottom")
    with selector:
        claim_id = widgets.claim_picker("claim_screen_claim")
    if claim_id is None:
        st.stop()
    copilot_panel.sync(claim_id)  # a new claim or user closes the panel (ADR-130)
    with action:
        copilot_panel.open_button()
if copilot_panel.is_open() and copilot_panel.is_pinned():
    main, side = st.columns([3, 2])
    with side:
        copilot_panel.show(claim_id)
    with main:
        claim_sections(claim_id)
else:
    if copilot_panel.is_open():
        copilot_panel.show(claim_id)  # the right-side dialog
    claim_sections(claim_id)
