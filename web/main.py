"""The HTMX + Jinja web UI (ADR-151): a FastAPI process that renders HTML and calls the API.

    uv run python -m web.serve --port 8700        (make demo starts it next to Streamlit)

Screens: the worklist of the signed-in role, the claim detail (what it waits on and whose
turn it is; tabs for the recommendation and reserve, coverage with citations, intake
documents and payment status), the approval queue with the approve action, the demo
identity switch, and the Copilot panel pinned on the claim page.

The web process decides nothing. Every page and every POST is one or more calls to the API
with the chosen user's bearer token; refusals, holds and conflicts are shown as the API's
code and a plain sentence. Identifiers are shown as the API returns them (tokens).

Security (ADR-151): Jinja autoescape on for every template; a server-side session whose id
is the only thing in the cookie (HttpOnly, SameSite=Strict); a CSRF token checked on every
POST before any API call; a strict Content-Security-Policy; htmx vendored in web/static.
"""

from __future__ import annotations

import json
import os
import re
import secrets
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape

from web import display
from web.api import TIMEOUT_SECONDS, ApiClient, Reply
from web.sessions import COOKIE, Session, SessionStore

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
API_URL = os.environ.get("WEB_API_URL", "http://127.0.0.1:8000")
TOKENS_FILE = Path(os.environ.get("WEB_TOKENS_FILE", str(ROOT / "data" / "demo" / "tokens.json")))

# Ids are checked before they go into an API path, so a typed value cannot reach another
# route (the API checks them again).
CLAIM_ID = re.compile(r"^CL-\d{5,8}$")
UUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")

TABS = ("assessment", "coverage", "documents", "payments")
# Cosmetic only: who sees an Approve button. The API decides authority on every request.
APPROVER_ROLES = frozenset({"adjuster", "senior_adjuster", "claims_manager", "committee"})
OPEN_PAYMENT = frozenset({"proposed", "held", "approved"})
# Suggested Copilot questions: a click only fills the input (ADR-130), it sends nothing.
SUGGESTED = (
    "What documents are missing for this claim?",
    "Which policy clauses cover this damage? Cite them.",
    "How was the reserve computed?",
    "Is a payout waiting for approval, and who must approve it?",
)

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
    """Autoescape on for every template and for strings (ADR-151)."""
    return Environment(
        loader=FileSystemLoader(HERE / "templates"),
        autoescape=select_autoescape(
            enabled_extensions=("html", "htm", "xml"), default_for_string=True, default=True
        ),
        auto_reload=False,
    )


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
    store = SessionStore()
    env = environment()
    env.globals["rupees"] = display.rupees
    env.globals["explain"] = display.explain
    app.state.api = api
    app.state.sessions = store

    def demo_users() -> Users:
        if users is None:
            return read_users(TOKENS_FILE)
        return users() if callable(users) else users

    app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

    @app.middleware("http")
    async def session_and_headers(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        request.state.session = store.get_or_create(request.cookies.get(COOKIE))
        response = await call_next(request)
        session: Session = request.state.session
        if request.cookies.get(COOKIE) != session.sid:
            response.set_cookie(
                COOKIE,
                session.sid,
                httponly=True,
                samesite="strict",
                secure=cookie_secure,
                path="/",
            )
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        if not request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    # --- helpers ---

    def render(
        request: Request, template: str, status_code: int = 200, **context: Any
    ) -> HTMLResponse:
        session: Session = request.state.session
        listed = demo_users()
        html = env.get_template(template).render(
            session=session,
            users=[(name, entry["role"]) for name, entry in listed.items()],
            path=request.url.path,
            **context,
        )
        return HTMLResponse(html, status_code=status_code)

    def refused(request: Request, code: str, status_code: int) -> HTMLResponse:
        return render(request, "partials/message.html", status_code, code=code, status=status_code)

    async def csrf_ok(request: Request) -> bool:
        """The session's token in the X-CSRF-Token header (HTMX) or the csrf_token field,
        and, when the browser says where the request came from, the same origin."""
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).netloc != request.headers.get("host", ""):
            return False
        session: Session = request.state.session
        sent = request.headers.get("x-csrf-token")
        if sent is None:
            form = await request.form()
            value = form.get("csrf_token")
            sent = value if isinstance(value, str) else None
        return bool(sent) and secrets.compare_digest(sent or "", session.csrf)

    async def form_text(request: Request, name: str, limit: int = 2000) -> str:
        form = await request.form()
        value = form.get(name)
        return value.strip()[:limit] if isinstance(value, str) else ""

    def token(request: Request) -> str | None:
        session: Session = request.state.session
        return session.token

    def get(request: Request, path: str) -> Reply:
        return api.get(token(request), path)

    # --- shell ---

    @app.get("/healthz")
    def healthz() -> JSONResponse:
        return JSONResponse({"status": "ok"})

    @app.post("/identity", response_model=None)
    async def switch_identity(request: Request) -> Response:
        if not await csrf_ok(request):
            return refused(request, "csrf", 403)
        username = await form_text(request, "username", 64)
        entry = demo_users().get(username)
        if entry is None:
            return refused(request, "no_identity", 400)
        request.state.session = store.sign_in(
            request.state.session, username, entry["role"], entry["token"]
        )
        return RedirectResponse("/", status_code=303)

    # --- worklist ---

    @app.get("/", response_class=HTMLResponse)
    def worklist(request: Request) -> HTMLResponse:
        if token(request) is None:
            return render(request, "worklist.html", listed=None, rows=[], reply=None)
        listed = get(request, "/claims")
        rows: list[dict[str, Any]] = []
        if listed.ok and isinstance(listed.body, list):
            for item in listed.body:
                claim_id = str(item.get("claim_id", ""))
                if not CLAIM_ID.match(claim_id):
                    continue
                detail = get(request, f"/claims/{claim_id}")
                pays = get(request, f"/claims/{claim_id}/payments")
                payments = pays.body if pays.ok and isinstance(pays.body, list) else []
                body = detail.body if detail.ok and isinstance(detail.body, dict) else {}
                waits, next_actor = display.waiting_on(str(item.get("status", "")), payments)
                rows.append(
                    {
                        "claim_id": claim_id,
                        "status": item.get("status", ""),
                        "incident_type": body.get("incident_type", "—"),
                        "incident_date": body.get("incident_date", "—"),
                        "estimate": body.get("estimate_amount"),
                        "reserve": body.get("reserve"),
                        "waits": waits,
                        "next": next_actor,
                        "my_turn": next_actor == request.state.session.role,
                    }
                )
        return render(request, "worklist.html", listed=listed, rows=rows, reply=listed)

    # --- claim detail ---

    def tab_context(request: Request, claim_id: str, tab: str) -> dict[str, Any]:
        if tab == "assessment":
            return {"rec": get(request, f"/claims/{claim_id}/recommendation")}
        if tab == "coverage":
            return {"coverage": get(request, f"/claims/{claim_id}/coverage")}
        if tab == "documents":
            return {"docs": get(request, f"/claims/{claim_id}/documents")}
        pays = get(request, f"/claims/{claim_id}/payments")
        cases = (
            get(request, f"/claims/{claim_id}/investigations")
            if request.state.session.role not in ("garage", "claimant")
            else None
        )
        return {"pays": pays, "cases": cases}

    @app.get("/claims/{claim_id}", response_class=HTMLResponse)
    def claim_page(request: Request, claim_id: str, tab: str = "assessment") -> HTMLResponse:
        if not CLAIM_ID.match(claim_id):
            return refused(request, "claim_not_found", 404)
        if tab not in TABS:
            tab = "assessment"
        if token(request) is None:
            return refused(request, "no_identity", 401)
        claim = get(request, f"/claims/{claim_id}")
        pays = get(request, f"/claims/{claim_id}/payments")
        payments = pays.body if pays.ok and isinstance(pays.body, list) else []
        body = claim.body if claim.ok and isinstance(claim.body, dict) else {}
        waits, next_actor = display.waiting_on(str(body.get("status", "")), payments)
        return render(
            request,
            "claim.html",
            claim_id=claim_id,
            claim=claim,
            c=body,
            waits=waits,
            next_actor=next_actor,
            tab=tab,
            tabs=TABS,
            suggested=SUGGESTED,
            question="",
            **tab_context(request, claim_id, tab),
        )

    @app.get("/claims/{claim_id}/tab/{tab}", response_class=HTMLResponse)
    def claim_tab(request: Request, claim_id: str, tab: str) -> HTMLResponse:
        if not CLAIM_ID.match(claim_id) or tab not in TABS:
            return refused(request, "claim_not_found", 404)
        return render(
            request,
            f"partials/tab_{tab}.html",
            claim_id=claim_id,
            tab=tab,
            **tab_context(request, claim_id, tab),
        )

    @app.post("/claims/{claim_id}/recommendation", response_class=HTMLResponse)
    async def compute_recommendation(request: Request, claim_id: str) -> HTMLResponse:
        if not await csrf_ok(request):
            return refused(request, "csrf", 403)
        if not CLAIM_ID.match(claim_id):
            return refused(request, "claim_not_found", 404)
        done = api.post(token(request), f"/claims/{claim_id}/recommendation")
        return render(
            request,
            "partials/tab_assessment.html",
            claim_id=claim_id,
            tab="assessment",
            rec=done,
            action=done,
        )

    @app.post("/claims/{claim_id}/coverage", response_class=HTMLResponse)
    async def run_coverage(request: Request, claim_id: str) -> HTMLResponse:
        if not await csrf_ok(request):
            return refused(request, "csrf", 403)
        if not CLAIM_ID.match(claim_id):
            return refused(request, "claim_not_found", 404)
        done = api.post(token(request), f"/claims/{claim_id}/coverage")
        shown = done if done.ok and not done.held else get(request, f"/claims/{claim_id}/coverage")
        return render(
            request,
            "partials/tab_coverage.html",
            claim_id=claim_id,
            tab="coverage",
            coverage=shown,
            action=done,
        )

    # --- copilot panel ---

    @app.get("/claims/{claim_id}/copilot/input", response_class=HTMLResponse)
    def copilot_input(request: Request, claim_id: str, q: int = -1) -> HTMLResponse:
        """A suggested question only fills the input; nothing is sent to the copilot."""
        if not CLAIM_ID.match(claim_id):
            return refused(request, "claim_not_found", 404)
        question = SUGGESTED[q] if 0 <= q < len(SUGGESTED) else ""
        return render(request, "partials/copilot_input.html", claim_id=claim_id, question=question)

    @app.post("/claims/{claim_id}/copilot", response_class=HTMLResponse)
    async def ask_copilot(request: Request, claim_id: str) -> HTMLResponse:
        if not await csrf_ok(request):
            return refused(request, "csrf", 403)
        if not CLAIM_ID.match(claim_id):
            return refused(request, "claim_not_found", 404)
        question = await form_text(request, "question", 2000)
        if not question:
            return refused(request, "invalid_input", 400)
        done = api.post(token(request), f"/claims/{claim_id}/copilot", {"question": question})
        return render(request, "partials/copilot_answer.html", claim_id=claim_id, answer=done)

    # --- approval queue ---

    def queue(request: Request) -> tuple[Reply, list[dict[str, Any]], list[str]]:
        listed = get(request, "/claims")
        rows: list[dict[str, Any]] = []
        unread: list[str] = []
        if not (listed.ok and isinstance(listed.body, list)):
            return listed, rows, unread
        for item in listed.body:
            claim_id = str(item.get("claim_id", ""))
            if not CLAIM_ID.match(claim_id):
                continue
            pays = get(request, f"/claims/{claim_id}/payments")
            if not (pays.ok and isinstance(pays.body, list)):
                unread.append(f"{claim_id} ({pays.code})")
                continue
            for p in pays.body:
                if p.get("status") in OPEN_PAYMENT and not p.get("executed"):
                    rows.append({"claim_id": claim_id, **p})
        return listed, rows, unread

    @app.get("/approvals", response_class=HTMLResponse)
    def approvals(request: Request) -> HTMLResponse:
        if token(request) is None:
            return render(request, "approvals.html", listed=None, rows=[], unread=[])
        listed, rows, unread = queue(request)
        return render(
            request,
            "approvals.html",
            listed=listed,
            rows=rows,
            unread=unread,
            may_approve=request.state.session.role in APPROVER_ROLES,
        )

    @app.post("/payments/{payment_id}/approve", response_class=HTMLResponse)
    async def approve(request: Request, payment_id: str) -> HTMLResponse:
        if not await csrf_ok(request):
            return refused(request, "csrf", 403)
        if not UUID.match(payment_id):
            return refused(request, "invalid_input", 400)
        note = await form_text(request, "note", 500) or "checked in the web UI"
        done = api.post(token(request), f"/payments/{payment_id}/approve", {"note": note})
        return render(request, "partials/approve_result.html", done=done, payment_id=payment_id)

    @app.exception_handler(404)
    async def not_found(request: Request, exc: Exception) -> HTMLResponse:
        return refused(request, "page_not_found", 404)

    return app
