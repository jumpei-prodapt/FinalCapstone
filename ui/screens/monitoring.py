"""AI monitoring (AI監視), for operations (ADR-127): model calls, tokens, cost, latency,
holds, abstentions, denials and input drift (PSI) over a window, each against its
threshold. The API decides who may see it (the claims manager); the screen only shows it.
What each status asks of whom: docs/ai-monitoring-alerts.md.
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from typing import Any
from urllib.parse import urlencode

import pandas as pd
import streamlit as st
from workbench import client, messages, widgets

STATUS_MARK = {
    "green": "🟢 green",
    "amber": "🟠 amber",
    "red": "🔴 red",
    "low_volume": "⚪ too few",
    "no_data": "⚪ no data",
}
WINDOWS = {"Last 24 hours": 24, "Last 7 days": 24 * 7, "Last 30 days": 24 * 30}


def _mark(status: str) -> str:
    return STATUS_MARK.get(status, status)


def _num(value: Any, digits: int = 4) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.{digits}f}".rstrip("0").rstrip(".") if value % 1 else f"{value:.0f}"
    return str(value)


def _codes(counts: dict[str, int]) -> str:
    return ", ".join(f"{code} {n}" for code, n in counts.items()) or "—"


def _bin_labels(feature: dict[str, Any]) -> list[str]:
    if feature["kind"] == "categorical":
        return [str(c) for c in feature["bins"]]
    edges = [_num(float(e), 2) for e in feature["bins"]]
    labels = [f"≤ {edges[0]}"]
    labels += [f"{a} – {b}" for a, b in zip(edges, edges[1:], strict=False)]
    return [*labels, f"> {edges[-1]}"]


def _query() -> str | None:
    choice = st.radio("Window", [*WINDOWS, "Dates (UTC)"], horizontal=True, key="mon_window")
    if choice in WINDOWS:
        return urlencode({"hours": WINDOWS[choice]})
    today = datetime.now(UTC).date()
    left, right = st.columns(2)
    start = left.date_input("From (UTC, inclusive)", today - timedelta(days=1), key="mon_from")
    end = right.date_input("To (UTC, inclusive)", today, key="mon_to")
    since = datetime.combine(start, time.min, UTC)
    until = datetime.combine(end, time.min, UTC) + timedelta(days=1)
    return urlencode({"since": since.isoformat(), "until": until.isoformat()})


def _checks(rows: list[dict[str, Any]]) -> None:
    widgets.table(
        [
            {
                "status": _mark(c["status"]),
                "metric": c["metric"],
                "value": _num(c["value"]),
                "n": c["count"],
                "amber at": _num(c["amber"]),
                "red at": _num(c["red"]),
                "threshold source": c["source"],
            }
            for c in rows
        ],
        all_rows=True,
    )


def _model_calls(calls: dict[str, Any]) -> None:
    st.subheader("Model calls")
    top = st.columns(5)
    top[0].metric("Calls", calls["calls"])
    top[1].metric("Held", calls["held"])
    top[2].metric("Tokens in / out", f"{calls['tokens_in']:,} / {calls['tokens_out']:,}")
    top[3].metric("Cost ₹", calls["cost_inr"])
    top[4].metric("₹ per claim", calls["cost_per_claim_inr"] or "—")
    widgets.table(
        [
            {
                "stage": s["stage"],
                "calls": s["calls"],
                "held": s["held"],
                "holds by code": _codes(s["holds_by_reason"]),
                "tokens in": s["tokens_in"],
                "cached": s["tokens_cached"],
                "tokens out": s["tokens_out"],
                "cost ₹": s["cost_inr"],
                "P50 ms": _num(s["latency_ms_p50"]),
                "P95 ms": _num(s["latency_ms_p95"]),
                "P95": _mark(s["latency_check"]["status"]),
            }
            for s in calls["by_stage"]
        ],
        all_rows=True,
    )
    prices = calls["prices_inr_per_million"]
    st.caption(
        f"Cost from the providers' token counts at ₹{prices['input']} input, "
        f"₹{prices['cached']} cached, ₹{prices['output']} output per million tokens "
        f"({prices['source']}). Calls without a token count (a held call, a stand-in model) "
        f"add no cost: {calls['calls_with_usage']} of {calls['calls']} calls had one. "
        f"Embeddings (local model, no cost): {calls['embeddings']['calls']} calls."
    )


def _stages(body: dict[str, Any]) -> None:
    st.subheader("Stage runs, holds and abstentions")
    widgets.table(
        [
            {
                "stage": s["stage"],
                "runs": s["runs"],
                "completed": s["completed"],
                "held": s["held"],
                "hold rate": _num(s["hold_rate"]),
                "holds by code": _codes(s["holds_by_reason"]),
            }
            for s in body["stages"]["by_stage"]
        ],
        all_rows=True,
    )
    coverage = body["abstentions"]["coverage"]
    copilot = body["abstentions"]["copilot"]
    cols = st.columns(2)
    cols[0].metric(
        "Coverage conditions unclear",
        f"{coverage['unclear']} / {coverage['conditions']}",
        help="Abstentions: a condition the model could not decide on the evidence.",
    )
    cols[1].metric(
        "Copilot could not answer",
        f"{copilot['cannot_answer']} / {copilot['questions']}",
        help=_codes(copilot["cannot_answer_by_reason"]),
    )


def _denials(denials: dict[str, Any]) -> None:
    st.subheader("Denials")
    st.caption(
        f"{denials['total']} refused actions; {denials['copilot_unknown_tool']} copilot calls "
        "for a tool it does not have (ADR-117)."
    )
    widgets.table(
        [{"action:reason": k, "count": n} for k, n in denials["by_action_reason"].items()]
    )


def _drift(drift: dict[str, Any]) -> None:
    st.subheader("Input drift (PSI)")
    st.caption(
        f"{drift['claims_in_window']} claims received in the window against the reference "
        f"`{drift['reference_id']}` ({drift['reference_claims']:,} claims). Below 0.10 little "
        "change, 0.10–0.25 moderate, 0.25 and above significant (Yurdakul and Naranjo 2020)."
    )
    features = drift["features"]
    widgets.table(
        [
            {
                "feature": f["feature"],
                "PSI": _num(f["psi"]),
                "status": _mark(f["check"]["status"]),
                "claims": f["count"],
                "missing": f["missing"],
            }
            for f in features
        ],
        all_rows=True,
    )
    names = [f["feature"] for f in features if f["window_shares"]]
    if not names:
        return
    picked = st.selectbox("Compare the bins of", names, key="mon_feature")
    feature = next(f for f in features if f["feature"] == picked)
    frame = pd.DataFrame(
        {"reference": feature["reference_shares"], "window": feature["window_shares"]},
        index=_bin_labels(feature),
    )
    st.bar_chart(frame, stack=False)


st.title("AI monitoring AI監視")
st.caption(
    "Counts, rates, durations, token counts, ₹ and reason codes only: no claim, person or "
    "text. Each view is audited. What each status asks of whom: docs/ai-monitoring-alerts.md."
)
query = _query()
if st.button("Show the report", key="mon_show"):
    reply = client.get(f"/monitoring/ai?{query}")
    if messages.show(reply, "AI monitoring"):
        body = reply.body
        window = body["window"]
        summary = body["summary"]
        st.markdown(
            f"**{_mark(summary['status'])}** · window {window['since'][:16]} → "
            f"{window['until'][:16]} UTC · checks: "
            + ", ".join(f"{k} {v}" for k, v in summary["checks_by_status"].items())
        )
        st.subheader("Checks against thresholds")
        flagged = [c for c in body["checks"] if c["status"] in ("red", "amber")]
        _checks(flagged or body["checks"])
        if flagged:
            with st.expander("All checks"):
                _checks(body["checks"])
        _model_calls(body["model_calls"])
        _stages(body)
        _denials(body["denials"])
        _drift(body["drift"])
