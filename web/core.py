"""What every screen of the web UI shares (ADR-151): rendering with autoescape, the session,
the CSRF check, form reading, the per-form idempotency key, the API client and the store
for revealed photos.

Nothing here decides anything about a claim: the API does, on every call.
"""

from __future__ import annotations

import json
import re
import secrets
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import Request
from fastapi.responses import HTMLResponse
from jinja2 import Environment, FileSystemLoader

from web import display, i18n
from web.api import ApiClient, Reply
from web.sessions import Session, SessionStore

HERE = Path(__file__).resolve().parent

# Ids are checked before they go into an API path, so a typed value cannot reach another
# route (the API checks them again).
CLAIM_ID = re.compile(r"^CL-\d{5,8}$")
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
# The API's POLICY_CLAUSE_PATTERN (app/schemas.py), copied: web/ imports nothing from app/.
CLAUSE = re.compile(r"^[A-Z]{2,6}-\d{1,3}(\.\d{1,3}){0,3}$")
# An idempotency key is drawn into each form that creates something (ADR-151, Fable's
# review): a double click or a resent form carries the same key, so the API answers the
# first request again instead of making a second payout proposal or claim.
FORM_KEY = re.compile(r"^web-[A-Za-z0-9_-]{22,64}$")


def new_key() -> str:
    return f"web-{secrets.token_urlsafe(24)}"


Users = Mapping[str, Mapping[str, str]]


def read_users(path: Path) -> dict[str, dict[str, str]]:
    """The demo users written by scripts/demo/seed.py: name -> {role, token} (ADR-097)."""
    try:
        data: dict[str, Any] = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return {}
    return {
        str(name): {"role": str(entry["role"]), "token": str(entry["token"])}
        for name, entry in data.items()
        if isinstance(entry, dict) and "role" in entry and "token" in entry
    }


def environment() -> Environment:
    """Autoescape always on, whatever the template's name (ADR-151)."""
    env = Environment(
        loader=FileSystemLoader(HERE / "templates"), autoescape=True, auto_reload=False
    )
    env.globals["rupees"] = display.rupees
    env.globals["explain"] = display.explain
    env.globals["label"] = display.label
    env.filters["label"] = display.label
    env.globals["new_key"] = new_key
    env.globals["t"] = i18n.t
    env.tests["token"] = display.is_token
    env.globals["location_label"] = display.location_label
    env.globals["status_tag"] = display.status_tag
    env.globals["steps"] = display.STEPS
    env.globals["meters"] = display.meters
    env.globals["positive"] = display.positive
    env.globals["reason_label"] = lambda code: display.REASON_LABELS.get(code, code)
    env.globals["rec_label"] = lambda code: display.REC_LABELS.get(code, code)
    return env


@dataclass
class Blob:
    sid: str
    media_type: str
    content: bytes = field(repr=False)
    until: float


class Blobs:
    """Revealed originals (ADR-073), kept in memory for the session that revealed them, for a
    minute. The CSP allows images from 'self' only, so a revealed photo is served from an
    unguessable URL instead of a data: URI; it is never written to disk. Reading it changes
    nothing (no GET changes state); it expires on its own."""

    TTL = 60.0

    def __init__(self) -> None:
        self._items: dict[str, Blob] = {}
        self._lock = threading.Lock()

    def put(self, sid: str, media_type: str, content: bytes) -> str:
        key = secrets.token_urlsafe(24)
        now = time.monotonic()
        with self._lock:
            for old in [k for k, b in self._items.items() if b.until < now]:
                del self._items[old]
            self._items[key] = Blob(sid, media_type, content, now + self.TTL)
        return key

    def get(self, sid: str, key: str) -> Blob | None:
        with self._lock:
            blob = self._items.get(key)
        if blob is None or blob.sid != sid or blob.until < time.monotonic():
            return None
        return blob


class Ui:
    def __init__(self, api: ApiClient, users: Users | Callable[[], Users], tokens: Path) -> None:
        self.api = api
        self.sessions = SessionStore()
        self.blobs = Blobs()
        self.env = environment()
        self._users = users
        self._tokens = tokens

    def users(self) -> Users:
        if callable(self._users):
            return self._users()
        return self._users

    @staticmethod
    def session(request: Request) -> Session:
        session: Session = request.state.session
        return session

    def token(self, request: Request) -> str | None:
        return self.session(request).token

    def role(self, request: Request) -> str:
        return self.session(request).role or ""

    def get(self, request: Request, path: str) -> Reply:
        return self.api.get(self.token(request), path)

    def post(
        self, request: Request, path: str, body: Any = None, *, idempotency_key: str | None = None
    ) -> Reply:
        return self.api.post(self.token(request), path, body, idempotency_key=idempotency_key)

    @staticmethod
    async def form_key(request: Request) -> str | None:
        """The key drawn into the form, or None when it is missing or not one of ours."""
        form = await request.form()
        value = form.get("idempotency_key")
        return value if isinstance(value, str) and FORM_KEY.match(value) else None

    def render(
        self, request: Request, template: str, status_code: int = 200, **context: Any
    ) -> HTMLResponse:
        html = self.env.get_template(template).render(
            session=self.session(request),
            users=[(name, entry["role"]) for name, entry in self.users().items()],
            path=request.url.path,
            **context,
        )
        return HTMLResponse(html, status_code=status_code)

    def refused(self, request: Request, code: str, status_code: int) -> HTMLResponse:
        return self.render(
            request, "partials/message.html", status_code, code=code, status=status_code
        )

    async def csrf_ok(self, request: Request) -> bool:
        """The session's token in the X-CSRF-Token header (HTMX) or the csrf_token field,
        and, when the browser says where the request came from, the same origin."""
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).netloc != request.headers.get("host", ""):
            return False
        sent = request.headers.get("x-csrf-token")
        if sent is None:
            form = await request.form()
            value = form.get("csrf_token")
            sent = value if isinstance(value, str) else None
        return bool(sent) and secrets.compare_digest(sent or "", self.session(request).csrf)

    @staticmethod
    async def field(request: Request, name: str, limit: int = 2000) -> str:
        form = await request.form()
        value = form.get(name)
        return value.strip()[:limit] if isinstance(value, str) else ""

    @staticmethod
    async def checked(request: Request, name: str) -> bool:
        form = await request.form()
        return form.get(name) in ("on", "1", "true")

    def list_claims(self, request: Request) -> tuple[Reply, list[str]]:
        listed = self.get(request, "/claims")
        ids: list[str] = []
        if listed.ok and isinstance(listed.body, list):
            ids = sorted(
                str(item.get("claim_id"))
                for item in listed.body
                if isinstance(item, dict) and CLAIM_ID.match(str(item.get("claim_id", "")))
            )
        return listed, ids
