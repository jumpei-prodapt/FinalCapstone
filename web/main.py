"""The HTMX + Jinja web UI (ADR-151): a FastAPI process that renders HTML and calls the API.

    uv run python -m web.serve --port 8700        (make demo starts it next to Streamlit)

Screens (ADR-151): the worklist, the claim (what it waits on and whose turn it is; tabs for
the recommendation and reserve, coverage, documents, photos, payouts, payee change,
investigation, audit and trace), the Copilot panel pinned on the right, the approval queue,
first notice, fraud cases, security events, AI monitoring, the reveals and the demo identity
switch. Routes: web/claim_screens.py and web/other_screens.py.

The web process decides nothing. Every page and every POST is one or more calls to the API
with the chosen user's bearer token; refusals, holds and conflicts are shown as the API's
code and a fixed sentence. Identifiers are shown as the API returns them (tokens).

Security (ADR-151 and its review): Jinja autoescape always on; a server-side session whose
id is the only thing in its own cookie (HttpOnly, SameSite=Strict), renewed on every
identity switch; a CSRF token (compared with secrets.compare_digest) and the Origin checked
on every POST before any API call; the Host checked on every request; an idempotency key
drawn into each form that creates something; fixed sentences for 404, 422, 500 and an
unreachable API; no GET changes anything; a strict Content-Security-Policy; htmx vendored
in web/static, its history cache off; no-store on every page and fragment.
"""

from __future__ import annotations

import os
import re
from collections.abc import Awaitable, Callable, Sequence
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware

from web import claim_screens, display, i18n, other_screens
from web.api import TIMEOUT_SECONDS, ApiClient
from web.core import HERE, Ui, Users, read_users
from web.sessions import COOKIE

ROOT = HERE.parent
API_URL = os.environ.get("WEB_API_URL", "http://127.0.0.1:8000")
TOKENS_FILE = Path(os.environ.get("WEB_TOKENS_FILE", str(ROOT / "data" / "demo" / "tokens.json")))

SUGGESTED = claim_screens.SUGGESTED
FILTERS = {"all": "All", "active": "In progress", "done": "Settled"}
SEARCHED = ("claim_id", "status", "tag", "next", "waits", "incident_type", "location")
# Where an identity switch may return to: the queue, the approval queue or a claim's pages.
RETURN_TO = re.compile(
    r"^/(approvals|intake|fraud|security|monitoring|guide|gaps"
    r"|claims/CL-[0-9]{5,8}(/approval|/history)?)?$"
)
# The names the demo serves on; a request for any other Host is refused (DNS rebinding).
HOSTS = ("127.0.0.1", "localhost", "[::1]")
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
    allowed_hosts: Sequence[str] = HOSTS,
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
        try:
            response = await call_next(request)
        except Exception:  # noqa: BLE001 - a fixed sentence; web/ writes no log (W264)
            response = ui.refused(request, "internal_error", 500)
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
        # Back to the page the switch was made from, if it is one of ours (never a URL).
        back = await ui.field(request, "next", 80)
        return RedirectResponse(back if RETURN_TO.match(back) else "/", status_code=303)

    @app.post("/lang", response_model=None)
    async def switch_language(request: Request) -> Response:
        """The screen language, a UI preference of this session (ADR-151, third revision)."""
        if not await ui.csrf_ok(request):
            return ui.refused(request, "csrf", 403)
        lang = await ui.field(request, "lang", 4)
        if lang in i18n.LANGS:
            ui.session(request).lang = lang
        back = await ui.field(request, "next", 80)
        return RedirectResponse(back if RETURN_TO.match(back) else "/", status_code=303)

    @app.get("/", response_class=HTMLResponse)
    def worklist(request: Request, filter: str = "all", q: str = "") -> HTMLResponse:
        """The work queue as in the V3 mock: filter, search, what to check, who acts next.
        Every value is read from the API; the filter and the search only pick rows."""
        if filter not in FILTERS:
            filter = "all"
        q = q.strip()[:60]
        if ui.token(request) is None:
            return ui.render(request, "worklist.html", rows=[], reply=None, filter=filter, q=q)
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
            pay = display.open_payment(payments)
            text, tone = display.status_tag(status.get(claim_id, ""))
            rows.append(
                {
                    "claim_id": claim_id,
                    "status": status.get(claim_id, ""),
                    "tag": text,
                    "tone": tone,
                    "settled": status.get(claim_id, "") in display.SETTLED,
                    "incident_type": body.get("incident_type", "—"),
                    "incident_date": body.get("incident_date", "—"),
                    "location": body.get("location", ""),
                    "estimate": body.get("estimate_amount"),
                    "reserve": body.get("reserve"),
                    "payment_id": pay.get("payment_id") if pay else None,
                    "waits": waits,
                    "next": next_actor,
                    # No "updated" time on the claim list (W309); the report date stands in.
                    "reported": body.get("reported_date", ""),
                    "my_turn": next_actor == ui.role(request),
                    "awaiting": any(
                        isinstance(p, dict) and p.get("status") == "proposed" for p in payments
                    ),
                }
            )
        counts = {
            "all": len(rows),
            "active": sum(1 for r in rows if not r["settled"]),
            "done": sum(1 for r in rows if r["settled"]),
            "queue": len(rows),
            "approvals": sum(1 for r in rows if r["awaiting"]),
        }
        shown = [
            r
            for r in rows
            if (filter == "all" or (filter == "done") == r["settled"])
            and (not q or q.lower() in " ".join(str(r[k]) for k in SEARCHED).lower())
        ]
        return ui.render(
            request,
            "worklist.html",
            rows=shown,
            reply=listed,
            filter=filter,
            q=q,
            counts=counts,
        )

    claim_screens.register(app, ui)
    other_screens.register(app, ui)

    # Fixed sentences only: FastAPI's default 422 echoes the input, and an HTTP error's
    # detail can name the path (as the API does in app/main.py, _install_error_handling).
    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError) -> HTMLResponse:
        return ui.refused(request, "invalid_input", 422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException) -> HTMLResponse:
        if exc.status_code == 404:
            return ui.refused(request, "page_not_found", 404)
        return ui.refused(request, "invalid_input", exc.status_code)

    # Outermost: a request for another Host is refused before anything else runs.
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(allowed_hosts))
    return app
