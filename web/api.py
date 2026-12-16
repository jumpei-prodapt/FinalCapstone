"""The web UI's only way to the system: HTTP calls to the API as the chosen demo user.

Every call carries `Authorization: Bearer <token>` of the identity kept in the server-side
session; the API decides on every request (ADR-097, ADR-151). A call never raises on an HTTP
status: the page gets a `Reply` and shows refusals and holds as the API's code and a plain
sentence. A transport error becomes the fixed code `api_unreachable`; no exception text,
body or token is ever shown or logged.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

import httpx

TIMEOUT_SECONDS = 120.0  # a copilot run makes up to five model calls (W88)
IMAGE_TYPES = frozenset({"image/jpeg", "image/png"})


@dataclass(frozen=True)
class Reply:
    status: int  # 0 when the API could not be reached
    body: Any

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    @property
    def held(self) -> bool:
        """A stage that ran but stored nothing: 202 or status `held` (ADR-003)."""
        return self.status == 202 or (
            isinstance(self.body, dict) and self.body.get("status") == "held"
        )

    @property
    def code(self) -> str:
        """The API's short code: `detail` of a refusal, `reason` of a hold or a 409."""
        if isinstance(self.body, dict):
            for name in ("detail", "reason"):
                value = self.body.get(name)
                if isinstance(value, str) and value:
                    return value
                if name == "detail" and isinstance(value, list):
                    return "invalid_input"
        return "" if self.ok else f"http_{self.status}"

    @property
    def channel(self) -> str | None:
        value = self.body.get("channel") if isinstance(self.body, dict) else None
        return value if isinstance(value, str) else None


class ApiClient:
    """One shared httpx client; the token is passed per call, never stored here."""

    def __init__(self, http: httpx.Client) -> None:
        self.http = http

    def call(
        self,
        token: str | None,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        idempotent: bool = False,
    ) -> Reply:
        headers: dict[str, str] = {}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        if idempotent:
            headers["Idempotency-Key"] = f"web-{uuid.uuid4()}"
        try:
            response = self.http.request(method, path, json=json_body, headers=headers)
        except httpx.HTTPError:
            return Reply(0, {"detail": "api_unreachable"})
        try:
            body = response.json()
        except ValueError:
            body = None
        return Reply(response.status_code, body)

    def picture(
        self, token: str | None, method: str, path: str, json_body: Any = None
    ) -> tuple[Reply, str, bytes]:
        """An image route: (reply, media type, bytes). Bytes only for a 200 image answer;
        a refusal or hold comes back as a JSON Reply with empty bytes."""
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            response = self.http.request(method, path, json=json_body, headers=headers)
        except httpx.HTTPError:
            return Reply(0, {"detail": "api_unreachable"}), "", b""
        media_type = response.headers.get("content-type", "").split(";")[0].strip()
        if response.status_code == 200 and media_type in IMAGE_TYPES:
            return Reply(200, None), media_type, response.content
        try:
            body = response.json()
        except ValueError:
            body = None
        status = response.status_code if response.status_code != 200 else 502
        return Reply(status, body), "", b""

    def get(self, token: str | None, path: str) -> Reply:
        return self.call(token, "GET", path)

    def post(
        self, token: str | None, path: str, json_body: Any = None, *, idempotent: bool = False
    ) -> Reply:
        return self.call(
            token,
            "POST",
            path,
            json_body=json_body if json_body is not None else {},
            idempotent=idempotent,
        )
