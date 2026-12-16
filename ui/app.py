"""The claims workbench (Streamlit): `uv run streamlit run ui/app.py`.

A thin client over the HTTP API (ADR-097). Eight screens: claim, coverage checklist, photos,
fraud cases, approval queue, chat with the copilot, the
trace log and AI monitoring (ADR-127). The API must be running
(`uv run python -m scripts.demo.serve`) and seeded (`uv run python -m scripts.demo.seed`).
"""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:  # `workbench` is imported by the screens, run from any cwd
    sys.path.insert(0, str(HERE))

from workbench.identity import sidebar_identity  # noqa: E402

# An unexpected error in a screen shows a fixed message, never a stack trace or its text.
st.set_option("client.showErrorDetails", "none")
st.set_page_config(page_title="Motor Claims Copilot (prototype)", layout="wide")
st.logo(
    str(HERE / "assets" / "workbench.svg"),
    size=40,
    icon_image=str(HERE / "assets" / "workbench-mark.svg"),
    icon_size=32,
)

SCREENS = [
    st.Page(str(HERE / "screens" / "claim.py"), title="Claim", default=True),
    st.Page(str(HERE / "screens" / "coverage.py"), title="Coverage checklist"),
    st.Page(str(HERE / "screens" / "photos.py"), title="Photos"),
    st.Page(str(HERE / "screens" / "fraud.py"), title="Fraud cases"),
    st.Page(str(HERE / "screens" / "approvals.py"), title="Approval queue"),
    st.Page(str(HERE / "screens" / "chat.py"), title="Chat"),
    st.Page(str(HERE / "screens" / "trace.py"), title="Trace log"),
    st.Page(str(HERE / "screens" / "monitoring.py"), title="AI monitoring"),
]

page = st.navigation(SCREENS)
sidebar_identity()
st.sidebar.caption(
    "Masked by default: personal and bank values are shown as tokens. Revealing one is an "
    "audited API action for entitled roles only."
)
page.run()
