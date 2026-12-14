"""The workbench's only way to the system: HTTP calls to the API as the chosen user.

Every call carries `Authorization: Bearer <token>` of the identity picked in the sidebar;
the API decides on every request (ADR-097). A call never raises on an HTTP status: the
page gets a `Reply` and shows refusals and holds as plain messages. Transport errors
become a fixed message; no exception text, body or token is ever shown or logged.

Tests put an httpx.Client (FastAPI's TestClient is one) in st.session_state["api_http"];
otherwise a client for WORKBENCH_API_URL (default http://127.0.0.1:8000) is made once per
browser session.
"""

from __future__ import annotations

import os
import uuid
from dataclasses import dataclass
from typing import Any

import httpx
import streamlit as st

API_URL = os.environ.get("WORKBENCH_API_URL", "http://127.0.0.1:8000")
TIMEOUT_SECONDS = 120.0  # a copilot run makes up to five model calls (W88)


@dataclass(frozen=True)
class Reply:
    status: int  # 0 when the API could not be reached
    body: Any
    content: bytes = b""

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    @property
    def held(self) -> bool:
        """A stage that ran but stored nothing: 202 with status `held` (ADR-003)."""
        return self.status == 202 or (
            isinstance(self.body, dict) and self.body.get("status") == "held"
        )

    @property
    def detail(self) -> str:
        if isinstance(self.body, dict):
            detail = self.body.get("detail")
            if isinstance(detail, str):
                return detail
            if isinstance(detail, list):
                return "invalid_input"
        return ""


def _http() -> httpx.Client:
    client = st.session_state.get("api_http")
    if client is None:
        client = httpx.Client(base_url=API_URL, timeout=TIMEOUT_SECONDS)
        st.session_state["api_http"] = client
    return client


def call(
    method: str,
    path: str,
    *,
    json_body: Any = None,
    idempotent: bool = False,
    want_bytes: bool = False,
) -> Reply:
    """One API call as the signed-in demo user. `idempotent` sends a fresh
    Idempotency-Key (the routes that move state need one)."""
    token = st.session_state.get("token")
    headers: dict[str, str] = {}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if idempotent:
        headers["Idempotency-Key"] = f"wb-{uuid.uuid4()}"
    try:
        response = _http().request(method, path, json=json_body, headers=headers)
    except httpx.HTTPError:
        return Reply(0, {"detail": "api_unreachable"})
    content_type = response.headers.get("content-type", "")
    if (
        want_bytes
        and response.status_code == 200
        and not content_type.startswith("application/json")
    ):
        return Reply(response.status_code, None, response.content)
    try:
        body = response.json()
    except ValueError:
        body = None
    return Reply(response.status_code, body)


def get(path: str) -> Reply:
    return call("GET", path)


def post(path: str, json_body: Any = None, *, idempotent: bool = False) -> Reply:
    return call(
        "POST", path, json_body=json_body if json_body is not None else {}, idempotent=idempotent
    )
