"""Trace log (追跡ログ): one claim from intake to decision, its request and model-call
spans with the audit rows of the same claim in time order, and the newest security events
across claims (ADR-115). The API decides who may see them; the screen only shows it.
"""

from __future__ import annotations

from typing import Any

import streamlit as st
from workbench import client, messages, widgets


def _span_row(span: dict[str, Any]) -> dict[str, Any]:
    attributes = span["attributes"]
    if span["name"] == "http.request":
        what = f"{attributes.get('method', '')} {attributes.get('route', '')}"
    else:
        what = attributes.get("tool") or attributes.get("stage") or ""
    status = span["status"]
    detail = [str(attributes[k]) for k in ("status_code", "outcome", "reason") if k in attributes]
    tokens = [f"{k[7:]}={attributes[k]}" for k in ("tokens_in", "tokens_out") if k in attributes]
    return {
        "time": span["started_at"][11:23],
        "what": f"{'  ↳ ' if span['parent_span_id'] else ''}{span['name']} {what}".rstrip(),
        "actor": "—",
        "result": " ".join([status, *detail]),
        "ms": span["duration_ms"],
        "tokens": " ".join(tokens) or "—",
        "trace": span["trace_id"][:8],
    }


def _event_row(event: dict[str, Any]) -> dict[str, Any]:
    return {
        "time": event["ts"][11:23],
        "what": f"audit · {event['action']}",
        "actor": event["actor"],
        "result": " ".join([event["outcome"], event["reason"] or ""]).strip(),
        "ms": "—",
        "tokens": "—",
        "trace": "—",
    }


st.title("Trace log 追跡ログ")
st.caption(
    "Names, times, codes and ids only; no request bodies, prompts or replies are kept. "
    "Times are UTC. Each view is itself audited."
)

st.subheader("One claim, intake to decision")
claim_id = widgets.claim_picker("trace_screen_claim")
reads = st.checkbox("Also show read requests (GET)", key="trace_reads")
if claim_id is not None and st.button("Show the claim's trace", key="show_trace"):
    reply = client.get(f"/claims/{claim_id}/trace")
    if messages.show(reply, "Claim trace"):
        spans = reply.body["spans"]
        if not reads:
            hidden = {s["trace_id"] for s in spans if s["attributes"].get("method") == "GET"}
            spans = [s for s in spans if s["trace_id"] not in hidden]
        timed = [(s["started_at"], _span_row(s)) for s in spans]
        timed += [(e["ts"], _event_row(e)) for e in reply.body["events"]]
        # The API writes both times in the same ISO form, so text order is time order.
        rows = [row for _, row in sorted(timed, key=lambda pair: pair[0])]
        columns = ["time", "ms", "actor", "what", "result", "tokens", "trace"]
        widgets.table(rows, columns, all_rows=True)

st.subheader("Security events, all claims")
st.caption("Refusals, reveals of clear values, payout and payee decisions; newest first.")
if st.button("Show security events", key="show_security"):
    events = client.get("/audit/security-events")
    if messages.show(events, "Security events"):
        widgets.table(
            [
                {
                    "seq": e["seq"],
                    "time": e["ts"][:19],
                    "claim": e["claim_id"] or "—",
                    "actor": e["actor"],
                    "action": e["action"],
                    "outcome": e["outcome"],
                    "reason": e["reason"] or "—",
                    "target": (e["target_id"] or "—")[:13],
                }
                for e in events.body
            ]
        )
