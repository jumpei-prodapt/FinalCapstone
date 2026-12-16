"""The HTMX + Jinja web UI (ADR-151): a FastAPI process that renders HTML and calls the API.

    uv run python -m web.serve --port 8700        (make demo starts it next to Streamlit)

Screens: the worklist, the claim (what it waits on and whose turn it is; tabs for the
recommendation and reserve, coverage, documents, photos, payouts, payee change,
investigation, audit and trace; the Copilot panel pinned on the right), the approval queue,
fraud cases, security events, AI monitoring, the first notice taken by phone, and the demo
identity switch. Screen routes live in web/claim_screens.py and web/other_screens.py.

The web process decides nothing. Every page and every POST is one or more calls to the API
with the chosen user's bearer token; refusals, holds and conflicts are shown as the API's
code and a plain sentence. Identifiers are shown as the API returns them (tokens); clear
values only after an audited reveal by an entitled role.

Security (ADR-151): Jinja autoescape on for every template; a server-side session whose id
is the only thing in the cookie (HttpOnly, SameSite=Strict); a CSRF token checked on every
POST before any API call; a strict Content-Security-Policy; htmx vendored in web/static.
"""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles

from web import claim_screens, display, other_screens
from web.api import TIMEOUT_SECONDS, ApiClient
from web.core import HERE, Ui, Users, read_users
from web.sessions import COOKIE

ROOT = HERE.parent
API_URL = os.environ.get("WEB_API_URL", "http://127.0.0.1:8000")
TOKENS_FILE = Path(os.environ.get("WEB_TOKENS_FILE", str(ROOT / "data" / "demo" / "tokens.json")))

SUGGESTED = claim_screens.SUGGESTED
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
    "connect-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
)
SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",  # "no-referrer" makes Chrome send Origin: null on POST
    "X-Frame-Options": "DENY",
    "Cross-Origin-Opener-Policy": "same-origin",
}


def create_app(
    api_http: httpx.Client | None = None,
    users: Users | Callable[[], Users] | None = None,
    *,
    cookie_secure: bool = False,
) -> FastAPI:
    """`api_http` is the client for the API (tests pass the API's TestClient); `users` is the
    demo identity list, or a function that reads it (default: the seeded token file)."""
    app = FastAPI(
        title="Motor Claims Copilot web UI", docs_url=None, redoc_url=None, openapi_url=None
    )
    api = ApiClient(api_http or httpx.Client(base_url=API_URL, timeout=TIMEOUT_SECONDS))
    ui = Ui(api, users if users is not None else (lambda: read_users(TOKENS_FILE)), TOKENS_FILE)
    app.state.api = api
    app.state.ui = ui
    app.state.sessions = ui.sessions

    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

    @app.middleware("http")
    async def session_and_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.session = ui.sessions.get_or_create(request.cookies.get(COOKIE))
        response = await call_next(request)
        sid = ui.session(request).sid
        if request.cookies.get(COOKIE) != sid:
            response.set_cookie(
                COOKIE, sid, httponly=True, samesite="strict", secure=cookie_secure, path="/"
            )
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if not request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/healthz")
    def healthz() -> JSONResponse:
        return JSONResponse({"status": "ok"})

    @app.post("/identity", response_model=None)
    async def switch_identity(request: Request) -> Response:
        if not await ui.csrf_ok(request):
            return ui.refused(request, "csrf", 403)
        username = await ui.field(request, "username", 64)
        entry = ui.users().get(username)
        if entry is None:
            return ui.refused(request, "no_identity", 400)
        request.state.session = ui.sessions.sign_in(
            ui.session(request), username, entry["role"], entry["token"]
        )
        return RedirectResponse("/", status_code=303)

    @app.get("/", response_class=HTMLResponse)
    def worklist(request: Request) -> HTMLResponse:
        if ui.token(request) is None:
            return ui.render(request, "worklist.html", rows=[], reply=None)
        listed, ids = ui.list_claims(request)
        status = {
            str(i.get("claim_id")): str(i.get("status", ""))
            for i in (listed.body if isinstance(listed.body, list) else [])
            if isinstance(i, dict)
        }
        rows = []
        for claim_id in ids:
            detail = ui.get(request, f"/claims/{claim_id}")
            pays = ui.get(request, f"/claims/{claim_id}/payments")
            payments = pays.body if pays.ok and isinstance(pays.body, list) else []
            body = detail.body if detail.ok and isinstance(detail.body, dict) else {}
            waits, next_actor = display.waiting_on(status.get(claim_id, ""), payments)
            rows.append(
                {
                    "claim_id": claim_id,
                    "status": status.get(claim_id, ""),
                    "incident_type": body.get("incident_type", "—"),
                    "incident_date": body.get("incident_date", "—"),
                    "estimate": body.get("estimate_amount"),
                    "reserve": body.get("reserve"),
                    "waits": waits,
                    "next": next_actor,
                    "my_turn": next_actor == ui.role(request),
                }
            )
        return ui.render(request, "worklist.html", rows=rows, reply=listed)

    claim_screens.register(app, ui)
    other_screens.register(app, ui)

    @app.exception_handler(404)
    async def not_found(request: Request, exc: Exception) -> HTMLResponse:
        return ui.refused(request, "page_not_found", 404)

    return app
