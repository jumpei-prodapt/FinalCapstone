"""Server-side sessions (ADR-151): the browser holds only an opaque random id.

The cookie carries `secrets.token_urlsafe(32)` and nothing else; it is HttpOnly and
SameSite=Strict. The chosen user's API token, the user name and the CSRF token live here, in
the web process's memory, keyed by that id. A process restart forgets every session (the
presenter picks an identity again). Choosing an identity starts a new session id, so an id
seen before the switch never carries the new user's token.
"""

from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field

# A name of its own: cookies are not kept apart by port, and the workbench, the API and
# any other app on 127.0.0.1 share the jar.
COOKIE = "claims_copilot_htmx_sid"
IDLE_SECONDS = 8 * 60 * 60  # a working day; the demo runs on 127.0.0.1 only
MAX_SESSIONS = 1000


@dataclass
class Session:
    sid: str
    csrf: str
    username: str | None = None
    role: str | None = None
    token: str | None = field(default=None, repr=False)
    # The claim last opened: a navigation hint for the sidebar and the queue's "Continue"
    # card only. Every page still asks the API, which decides what this user may see.
    last_claim: str | None = None
    # The screen language, a UI preference: "en" (English with Japanese subtitles) or "ja".
    lang: str = "en"
    seen: float = field(default_factory=time.monotonic)


class SessionStore:
    def __init__(self, idle_seconds: float = IDLE_SECONDS) -> None:
        self._sessions: dict[str, Session] = {}
        self._lock = threading.Lock()
        self._idle = idle_seconds

    def _new(self) -> Session:
        session = Session(sid=secrets.token_urlsafe(32), csrf=secrets.token_urlsafe(32))
        self._sessions[session.sid] = session
        return session

    def _expire(self, now: float) -> None:
        stale = [sid for sid, s in self._sessions.items() if now - s.seen > self._idle]
        for sid in stale:
            del self._sessions[sid]
        while len(self._sessions) >= MAX_SESSIONS:  # oldest first
            oldest = min(self._sessions.values(), key=lambda s: s.seen)
            del self._sessions[oldest.sid]

    def get_or_create(self, sid: str | None) -> Session:
        now = time.monotonic()
        with self._lock:
            session = self._sessions.get(sid) if sid else None
            if session is not None and now - session.seen <= self._idle:
                session.seen = now
                return session
            self._expire(now)
            return self._new()

    def sign_in(self, old: Session, username: str, role: str, token: str) -> Session:
        """A fresh session id and CSRF token for the chosen identity; the old id is dropped."""
        with self._lock:
            self._sessions.pop(old.sid, None)
            session = self._new()
            session.username, session.role, session.token = username, role, token
            session.last_claim = old.last_claim
            session.lang = old.lang
            return session

    def __len__(self) -> int:
        return len(self._sessions)
