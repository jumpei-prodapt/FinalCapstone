"""Demo identity: a picker over the seeded users (ADR-097).

The prototype has no SSO (a non-goal): scripts/demo/seed.py writes each demo user's bearer
token to data/demo/tokens.json (mode 0600). The sidebar picks one; its token stays in the
server-side Streamlit session and goes only into the Authorization header. The role shown
next to the name is a label from the same file; the API re-reads the user on every request
and decides from that, so a wrong label cannot grant anything.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

import streamlit as st

ROOT = Path(__file__).resolve().parents[2]
TOKENS_FILE = Path(
    os.environ.get("WORKBENCH_TOKENS_FILE", str(ROOT / "data" / "demo" / "tokens.json"))
)


def _users() -> dict[str, dict[str, str]]:
    injected: dict[str, dict[str, str]] | None = st.session_state.get("demo_users")
    if injected is not None:
        return injected
    try:
        data: dict[str, Any] = json.loads(TOKENS_FILE.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return {
        str(name): {"role": str(entry["role"]), "token": str(entry["token"])}
        for name, entry in data.items()
        if isinstance(entry, dict) and "role" in entry and "token" in entry
    }


def sidebar_identity() -> str | None:
    """Show the user picker; put the chosen token in the session. Returns the role label."""
    users = _users()
    st.sidebar.header("Demo identity")
    if not users:
        st.sidebar.error(
            "No demo users. Run `uv run python -m scripts.demo.seed` first, then reload."
        )
        st.session_state.pop("token", None)
        return None
    names = list(users)
    current = st.session_state.get("username")
    index = names.index(current) if current in names else 0
    username = st.sidebar.selectbox(
        "Act as",
        names,
        index=index,
        format_func=lambda name: f"{name} ({users[name]['role']})",
        key="identity_picker",
    )
    if username != current:
        forget_other_users(username)  # ADR-130: deleted, not hidden
    st.session_state["username"] = username
    st.session_state["token"] = users[username]["token"]
    st.session_state["role"] = users[username]["role"]
    st.sidebar.caption(
        "Demo only: there is no real sign-in. The API decides every request from this "
        "user's role; hiding a button here is cosmetic."
    )
    return users[username]["role"]


def forget_other_users(username: str | None) -> None:
    """Delete every copilot history (`chat:{user}:{claim}`) that is not `username`'s, so
    the next person at this browser never sees it (ADR-130)."""
    mine = f"chat:{username}:"
    for key in [k for k in st.session_state if isinstance(k, str) and k.startswith("chat:")]:
        if not key.startswith(mine):
            del st.session_state[key]


def role() -> str:
    return str(st.session_state.get("role", ""))


# Roles that may ever be entitled to a reveal (app/reveals.py): the claims manager on any
# claim, the investigator while a case on the claim is open. Cosmetic: the API decides.
REVEAL_ROLES = ("claims_manager", "investigator")
NO_REVEAL = (
    "Revealing clear values is for the claims manager, or an investigator with an open case "
    "on this claim. The API decides and audits every request."
)


def may_reveal() -> bool:
    """Show a reveal control only to a role that can be entitled (hiding is cosmetic)."""
    return role() in REVEAL_ROLES
