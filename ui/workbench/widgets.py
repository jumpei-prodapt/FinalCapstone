"""Widgets shared by the screens: the claim picker and small renderers."""

from __future__ import annotations

from typing import Any

import pandas as pd
import streamlit as st

from workbench import client, messages


def claim_ids() -> list[str]:
    """The claims the API lets this user list (GET /claims), sorted."""
    reply = client.get("/claims")
    if not reply.ok:
        messages.show(reply, "List claims")
        return []
    return sorted(str(c["claim_id"]) for c in reply.body)


def claim_picker(key: str, default: str = "CL-30418") -> str | None:
    """A shared claim choice: picking a claim on one screen keeps it on the others."""
    ids = claim_ids()
    if not ids:
        st.info("No claims are visible to this user.")
        return None
    chosen = st.session_state.get("claim_id", default)
    if chosen not in ids:
        chosen = ids[0]
    # The shared choice wins over this screen's older state. A pick here updates the
    # shared choice first (the callback runs before the rerun), so it is never undone.
    st.session_state[key] = chosen
    claim_id = st.selectbox("Claim", ids, key=key, on_change=_share_claim, args=(key,))
    st.session_state["claim_id"] = claim_id
    return claim_id


def _share_claim(key: str) -> None:
    st.session_state["claim_id"] = st.session_state[key]


def table(
    rows: list[dict[str, Any]], columns: list[str] | None = None, *, all_rows: bool = False
) -> None:
    if not rows:
        st.caption("None.")
        return
    frame = pd.DataFrame(rows)
    if columns:
        frame = frame[[c for c in columns if c in frame.columns]]
    # st.dataframe shows cells as plain text. Not st.table: it renders every cell as
    # Markdown, so a link or image in model output or a document would be live (ADR-097).
    frame = frame.fillna("—").astype(str)  # a missing cell is a dash, never NaN
    # all_rows: no inner scroll, so a timeline reads (and captures) from top to bottom.
    height = 35 * (len(frame) + 1) + 3 if all_rows else "auto"
    st.dataframe(frame, hide_index=True, column_config=_widths(frame), height=height)


def _widths(frame: pd.DataFrame) -> dict[str, Any]:
    """Size a long column to its longest value (at most 640 px), so a reason such as
    `route:senior_adjuster;excess:supplementary_estimate` is not cut off."""
    config: dict[str, Any] = {}
    for column in frame.columns:
        longest = max([len(str(column)), *(len(str(v)) for v in frame[column])])
        if longest > 20:
            config[column] = st.column_config.TextColumn(width=min(640, 8 * longest + 24))
    return config


def plain(text: str) -> None:
    """Text from a model, a document or a person, shown literally: never Markdown or HTML,
    so an injected link or image is not live and the browser fetches nothing (ADR-097)."""
    st.text(text)


def masked(value: str | None) -> str:
    """Values the API returns as tokens are shown as they are: they are the masked form."""
    return value if value else "—"
