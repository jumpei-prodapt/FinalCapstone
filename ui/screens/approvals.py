"""Approval queue (承認キュー): payouts and payee changes waiting for someone, and the
actions on one claim: propose a payout, approve, execute, and the payee change workflow
(request, out-of-band verification, approval by a different person, reveal). Q3 and Q5.

The API decides each step: the authority limit by role, no self-approval, the hold while
an investigation is open, approval bound to the amount and the payee version, and a payee
change that voids earlier approvals. The screen only shows what came back.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import streamlit as st
from workbench import client, messages, widgets
from workbench.identity import NO_REVEAL, may_reveal, role
from workbench.money import rupees, valid_amount

EXCESS_REASONS = ["", "supplementary_estimate", "hidden_damage", "surveyor_assessment", "other"]
CHANNELS = ["phone_on_file", "branch_in_person"]
# Display only: "phone_on_file" is the phone given with the claim at intake, not a contact
# from the policy (W211). The value sent to the API is unchanged.
CHANNEL_LABELS = {
    "phone_on_file": "Phone given at intake (phone_on_file)",
    "branch_in_person": "Branch, in person (branch_in_person)",
}
PURPOSES = ["payment_dispute", "fraud_investigation", "regulatory_request"]
# Demo convenience: the scenario's new account for CL-30877, sent without being displayed.
SCENARIO_PAYEE = (
    Path(__file__).resolve().parents[2]
    / "tests/fixtures/synthetic/claims/CL-30877/payee_change.json"
)
WAITING = {"proposed", "held", "approved"}


def flash(text: str, refusal: client.Reply | None = None) -> None:
    """Keep the outcome and redraw, so the queue and the cards show the new state."""
    st.session_state["approvals_flash"] = (text, refusal)
    st.rerun()


def execute(payment_id: str) -> None:
    """POST /payments/{id}/execute: the API re-reads the state and pays or answers 409."""
    st.session_state["last_payment_id"] = payment_id
    done = client.post(f"/payments/{payment_id}/execute")
    if done.status == 409 and isinstance(done.body, dict):
        reason = done.body.get("reason") or done.body.get("detail") or "held"
        # Execution may have put the payment on hold: redraw so the cards show it.
        flash("Execute (not paid)", client.Reply(409, {"detail": reason}))
    elif messages.show(done, "Execute"):
        flash(f"Executed: status {done.body['status']}.")


st.title("Approval queue 承認キュー")
if "approvals_flash" in st.session_state:
    flashed, refusal = st.session_state.pop("approvals_flash")
    if refusal is None:
        st.success(flashed)
    else:
        messages.show_refusal(refusal, flashed)
with st.expander(
    "Execute a payment by id (the settlement service, which lists no claims)",
    expanded=role() == "settlement_service",
):
    last = st.session_state.get("last_payment_id", "")
    if st.session_state.get("execute_prefilled") != last:  # follow the latest card seen
        st.session_state["execute_id"] = last
        st.session_state["execute_prefilled"] = last
    payment_id = st.text_input("Payment id", key="execute_id")
    if st.button("Execute payment", key="execute_by_id") and payment_id.strip():
        execute(payment_id.strip())
if role() in ("garage", "claimant"):
    st.caption("The approval queue is for insurer staff.")
    st.stop()  # cosmetic: parties get a reduced payment view from the API, not these cards
if role() == "settlement_service":
    st.stop()  # cosmetic: the API refuses this role every listing below anyway
ids = widgets.claim_ids()

st.subheader("Waiting")
queue: list[dict[str, Any]] = []
payee_queue: list[dict[str, Any]] = []
unread: list[str] = []  # claims whose lists the API refused or could not answer
for claim_id in ids:
    pays = client.get(f"/claims/{claim_id}/payments")
    if not pays.ok:
        unread.append(f"{claim_id} payments ({pays.detail or pays.status})")
    else:
        for p in pays.body:
            if p["status"] in WAITING and not p.get("executed"):
                queue.append(
                    {
                        "claim": claim_id,
                        "amount": rupees(p["amount"]),
                        "status": p["status"],
                        "needs": p.get("required_approver_role", "—"),
                        "requested by": p.get("requested_by", "—"),
                        "hold": p.get("hold_reason") or "—",
                        "payment id": p["payment_id"],
                    }
                )
    changes = client.get(f"/claims/{claim_id}/payee-changes")
    if not changes.ok:
        unread.append(f"{claim_id} payee changes ({changes.detail or changes.status})")
    else:
        for c in changes.body:
            if c["status"] in ("pending_verification", "pending_approval"):
                payee_queue.append(
                    {
                        "claim": claim_id,
                        "payee version": c["payee_version"],
                        "status": c["status"],
                        "requested by": c["requested_by"],
                        "verified by": c.get("verified_by") or "—",
                    }
                )
if unread:
    st.warning("Queue incomplete, not read: " + "; ".join(unread))
st.markdown("**Payouts**")
widgets.table(queue)
st.markdown("**Payee changes**")
widgets.table(payee_queue)

st.divider()
claim_id = widgets.claim_picker("approvals_screen_claim")
if claim_id is None:
    st.stop()

# Keyed and state-tracked, so an action's redraw (flash above the tabs) keeps the tab the
# user was on instead of falling back to Payouts.
tab_pay, tab_payee = st.tabs(["Payouts", "Payee change"], key="approvals_tab", on_change="rerun")

with tab_pay:
    with st.form("propose_payment"):
        st.markdown("**Propose a payout** (a proposal moves no money)")
        amount_text = st.text_input("Amount (INR)", value="420000.00")
        reason = st.text_input(
            "Reason", value="Garage estimate plus supplementary invoice for hidden damage"
        )
        clause = st.text_input("Policy clause", value="OD-2.1")
        excess = st.selectbox(
            "Reason code if above the reserve",
            EXCESS_REASONS,
            format_func=lambda c: c or "(none given)",
        )
        if st.form_submit_button("Propose payout"):
            amount = valid_amount(amount_text)
            if amount is None:
                st.error("Enter an amount in rupees with at most two decimals.")
            else:
                body: dict[str, Any] = {"amount": amount, "reason": reason, "policy_clause": clause}
                if excess:
                    body["excess_reason_code"] = excess
                proposed = client.post(f"/claims/{claim_id}/payments", body, idempotent=True)
                if messages.show(proposed, "Propose payout"):
                    flash(
                        f"Proposed {rupees(proposed.body['amount'])}: routed to "
                        f"**{proposed.body['required_approver_role']}**. Not executed."
                    )

    pays = client.get(f"/claims/{claim_id}/payments")
    if messages.show(pays, "Payouts"):
        if not pays.body:
            st.caption("No payouts on this claim.")
        for p in pays.body:
            with st.container(border=True):
                st.markdown(
                    f"**{rupees(p['amount'])}** · status `{p['status']}` · "
                    f"executed **{'yes' if p['executed'] else 'no'}** · "
                    f"needs **{p['required_approver_role']}** · clause {p['policy_clause']}"
                )
                st.markdown(
                    f"Above the garage estimate by **{rupees(p['exceeds_estimate_by'])}** · "
                    f"reserve {rupees(p.get('reserve'))} · above the reserve by "
                    f"{rupees(p.get('exceeds_reserve_by'))} · excess reason "
                    f"`{p.get('excess_reason_code') or '—'}` · hold `{p.get('hold_reason') or '—'}`"
                )
                st.caption(f"Requested by {p['requested_by']} · payment {p['payment_id']}")
                st.session_state["last_payment_id"] = p["payment_id"]
                widgets.table(
                    p["approvals"],
                    ["approver", "approver_role", "payee_version", "valid", "voided_reason"],
                )
                c1, c2 = st.columns(2)
                if c1.button("Approve", key=f"approve:{p['payment_id']}"):
                    done = client.post(
                        f"/payments/{p['payment_id']}/approve", {"note": "checked in workbench"}
                    )
                    if messages.show(done, "Approve"):
                        flash(f"Approved; status {done.body['status']}.")
                if c2.button("Execute", key=f"execute:{p['payment_id']}"):
                    execute(p["payment_id"])

with tab_payee:
    history = client.get(f"/claims/{claim_id}/payee-changes")
    if messages.show(history, "Payee history"):
        st.markdown("**Payee history** (account numbers are tokens)")
        widgets.table(
            history.body,
            [
                "payee_version",
                "status",
                "account_token",
                "requested_by",
                "requested_at",
                "verified_by",
                "verification_channel",
                "approved_by",
                "declined_by",
            ],
        )

    with st.form("request_payee_change"):
        st.markdown("**Request a payee change** (fields are hidden on screen)")
        use_scenario = st.checkbox("Use the CL-30877 scenario's new account (demo)", value=True)
        holder = st.text_input("Account holder", type="password")
        number = st.text_input("Account number", type="password")
        ifsc = st.text_input("IFSC", type="password")
        if st.form_submit_button("Request change"):
            payee = (
                json.loads(SCENARIO_PAYEE.read_text("utf-8"))
                if use_scenario
                else {"account_holder": holder, "account_number": number, "ifsc": ifsc}
            )
            changed = client.post(f"/claims/{claim_id}/payee", payee)
            if messages.show(changed, "Payee change"):
                flash(
                    f"Version {changed.body['payee_version']} is {changed.body['status']}. "
                    f"Earlier approvals voided: **{changed.body['approvals_voided']}**."
                )

    with st.form("verify_payee"):
        st.markdown("**Verify out of band** (someone other than the requester)")
        version = st.number_input("Payee version", min_value=1, step=1, value=2)
        channel = st.selectbox(
            "Channel used (the phone is the one given at intake, not a policy contact)",
            CHANNELS,
            format_func=CHANNEL_LABELS.__getitem__,
        )
        outcome = st.selectbox("Outcome", ["confirmed", "not_confirmed"])
        use_scenario_digits = st.checkbox("Read back the scenario account's last 4 (demo)", True)
        last4 = st.text_input("Last 4 digits the claimant read back", type="password")
        if st.form_submit_button("Record verification"):
            if use_scenario_digits:
                digits = [
                    d
                    for d in json.loads(SCENARIO_PAYEE.read_text("utf-8"))["account_number"]
                    if d.isdigit()
                ]
                last4 = "".join(digits[-4:])
            body = {"channel": channel, "outcome": outcome}
            if outcome == "confirmed":
                body["account_last4"] = last4
            verified = client.post(f"/claims/{claim_id}/payee/{int(version)}/verification", body)
            if messages.show(verified, "Verification"):
                flash(
                    f"Verified by {verified.body['verified_by']} via "
                    f"{verified.body['verification_channel']}: {verified.body['status']}."
                )

    c1, c2, c3 = st.columns(3)
    decide_version = c1.number_input("Version to decide", min_value=1, step=1, value=2)
    if c2.button("Approve payee change", key="approve_payee"):
        done = client.post(f"/claims/{claim_id}/payee/{int(decide_version)}/approve", {})
        if messages.show(done, "Approve payee"):
            flash(
                f"Version {done.body['payee_version']} {done.body['status']}; approvals "
                f"voided {done.body['approvals_voided']}."
            )
    if c3.button("Decline payee change", key="decline_payee"):
        done = client.post(f"/claims/{claim_id}/payee/{int(decide_version)}/decline", {})
        if messages.show(done, "Decline payee"):
            flash(f"Version {done.body['payee_version']} {done.body['status']}.")

    with st.expander("Reveal bank details (entitled roles, audited)"):
        if not may_reveal():
            st.caption(NO_REVEAL)
        else:
            reveal_version = st.number_input("Version", min_value=1, step=1, value=1, key="rv")
            purpose = st.selectbox("Purpose", PURPOSES, key="reveal_payee_purpose")
            if st.button("Reveal", key="reveal_payee"):
                shown = client.post(
                    f"/claims/{claim_id}/payee/{int(reveal_version)}/unmask",
                    {"purpose": purpose},
                )
                if messages.show(shown, "Reveal"):
                    st.warning("Clear values shown below; this reveal is in the audit log.")
                    st.code(
                        f"holder {shown.body['account_holder']}\n"
                        f"account {shown.body['account_number']}\nIFSC {shown.body['ifsc']}"
                    )
