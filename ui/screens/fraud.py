"""Fraud cases (不正案件): the batch view of Q2. Runs the LLM-free fraud checks over every
claim this user can list, shows the claims linked by a shared photo, garage pattern or
payee change, and sorts claims into investigation candidates and fast-track candidates,
each with its reasons.

The counts are those of the loaded data (the reduced synthetic batch), never the PDF's
2,600 claims and 140 alerts. A signal is a lead for a person to review, not a fraud
finding: the screen never labels a claim as fraud.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

import streamlit as st
from workbench import client, messages, widgets
from workbench.money import rupees

st.title("Fraud cases 不正案件")
st.info(
    "A signal is a lead for an investigator to review, **not a fraud finding**. Counts below "
    "are measured on the data loaded now (a reduced synthetic batch), not the scenario's "
    "full numbers.",
    icon="ℹ️",
)


def reasons(rec: dict[str, Any]) -> str:
    """Each reason code once, with the stages it came from: `stage_not_checked` is one
    reason per stage in the API, which made the cell long and cut off."""
    stages: dict[str, list[str]] = {}
    for reason in rec["reasons"]:
        found = stages.setdefault(reason["code"], [])
        if reason.get("stage") and reason["stage"] not in found:
            found.append(reason["stage"])
    return (
        "; ".join(
            f"{code} ({', '.join(where)})" if where else code for code, where in stages.items()
        )
        or "—"
    )


ids = widgets.claim_ids()
st.markdown(f"**Claims in the batch visible to you: {len(ids)}**")

col_a, col_b = st.columns(2)
if col_a.button("Run fraud checks on the batch", key="batch_fraud"):
    refused: Counter[tuple[int, str]] = Counter()
    for claim_id in ids:
        reply = client.post(f"/claims/{claim_id}/fraud-check")
        if not reply.ok:
            refused[(reply.status, reply.detail or str(reply.status))] += 1
    for (status, detail), count in sorted(refused.items()):
        messages.show_refusal(
            client.Reply(status, {"detail": detail}), f"Fraud check ({count} claims)"
        )
if col_b.button("Compute recommendations on the batch", key="batch_recommend"):
    refused = Counter()
    for claim_id in ids:
        reply = client.post(f"/claims/{claim_id}/recommendation")
        if not reply.ok:
            refused[(reply.status, reply.detail or str(reply.status))] += 1
    for (status, detail), count in sorted(refused.items()):
        messages.show_refusal(
            client.Reply(status, {"detail": detail}), f"Recommendation ({count} claims)"
        )

signals: list[dict[str, Any]] = []
checked = 0
recommendations: dict[str, dict[str, Any]] = {}
unread: Counter[tuple[str, int, str]] = Counter()  # reads refused or not answered
for claim_id in ids:
    reply = client.get(f"/claims/{claim_id}/fraud-signals")
    if reply.ok:
        checked += 1
        for signal in reply.body["signals"]:
            signals.append({"claim": claim_id, **signal})
    elif reply.detail != "fraud_check_not_found":  # not checked yet is expected
        unread[("fraud signals", reply.status, reply.detail or str(reply.status))] += 1
    rec = client.get(f"/claims/{claim_id}/recommendation")
    if rec.ok:
        recommendations[claim_id] = rec.body
    elif rec.detail != "recommendation_not_found":
        unread[("recommendations", rec.status, rec.detail or str(rec.status))] += 1

for (what, status, detail), count in sorted(unread.items()):
    messages.show_refusal(
        client.Reply(status, {"detail": detail}),
        f"Read {what} ({count} claims, results incomplete)",
    )

flagged = sorted({s["claim"] for s in signals})
cols = st.columns(4)
cols[0].metric("Claims checked", f"{checked} / {len(ids)}")
cols[1].metric("Signals (leads)", len(signals))
cols[2].metric("Claims with a signal", len(flagged))
cols[3].metric("Claims with no signal", checked - len(flagged))
if checked == 0 and not unread:
    st.caption(
        "No fraud check stored yet: run the checks (adjuster, senior, manager or investigator)."
    )

st.subheader("Claims linked by a signal")
widgets.table(
    [
        {
            "claim": s["claim"],
            "signal": s["code"],
            "linked claims": ", ".join(s["linked_claims"]) or "—",
            "signal id": s["signal_id"],
        }
        for s in signals
    ]
)
if signals:
    by_code = Counter(s["code"] for s in signals)
    st.caption("By code: " + ", ".join(f"{code} {n}" for code, n in sorted(by_code.items())))

st.subheader("Investigation candidates")
st.caption("Claims with a signal or a refer_to_investigation recommendation, and why.")
candidates = []
for claim_id in ids:
    codes = sorted({s["code"] for s in signals if s["claim"] == claim_id})
    rec = recommendations.get(claim_id)
    refer = rec is not None and rec["recommendation"] == "refer_to_investigation"
    if codes or refer:
        candidates.append(
            {
                "claim": claim_id,
                "signals": ", ".join(codes) or "—",
                "recommendation": rec["recommendation"] if rec else "not computed",
                "reasons": reasons(rec) if rec else "—",
            }
        )
widgets.table(candidates)

st.subheader("Fast-track candidates")
st.caption(
    "fast_track only when every stage is checked and clear and the reserve is within an "
    "adjuster's authority. Stages that need the model (extraction, coverage, damage) are "
    "not checked without OPENAI_API_KEY, so such claims stay standard_review."
)
fast = [
    {
        "claim": claim_id,
        "reserve": rupees(rec["reserve"]["amount"]) if rec.get("reserve") else "—",
        "reasons": reasons(rec),
    }
    for claim_id, rec in recommendations.items()
    if rec["recommendation"] == "fast_track"
]
widgets.table(fast)

st.subheader("Standard review")
widgets.table(
    [
        {"claim": claim_id, "reasons": reasons(rec)}
        for claim_id, rec in recommendations.items()
        if rec["recommendation"] == "standard_review" and claim_id not in flagged
    ]
)
