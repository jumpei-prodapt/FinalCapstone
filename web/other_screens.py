"""The approval queue of the web UI (ADR-151): payouts waiting, approve, execute by id.

The queue lists what the API returns for the signed-in user and sends each action as one
API call. Every role is offered the same controls; the API decides each one (authority by
role, no self-approval, the hold while an investigation is open, the approval bound to the
amount and the payee version). The payee-change queue, fraud cases, security events, AI
monitoring and the first notice stay in the Streamlit workbench (scope of five screens).
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse

from web.core import UUID, Ui

OPEN_PAYMENT = frozenset({"proposed", "held", "approved"})


def register(app: FastAPI, ui: Ui) -> None:
    def queue(request: Request) -> dict[str, Any]:
        listed, ids = ui.list_claims(request)
        rows: list[dict[str, Any]] = []
        unread: list[str] = []
        for claim_id in ids:
            pays = ui.get(request, f"/claims/{claim_id}/payments")
            if pays.ok and isinstance(pays.body, list):
                rows += [
                    {"claim_id": claim_id, **p}
                    for p in pays.body
                    if isinstance(p, dict)
                    and p.get("status") in OPEN_PAYMENT
                    and not p.get("executed")
                ]
            else:
                unread.append(f"{claim_id} payouts ({pays.code})")
        return {"listed": listed, "rows": rows, "unread": unread}

    @app.get("/approvals", response_class=HTMLResponse)
    def approvals(request: Request) -> HTMLResponse:
        if ui.token(request) is None:
            return ui.render(request, "approvals.html", listed=None, rows=[], unread=[])
        return ui.render(request, "approvals.html", **queue(request))

    @app.post("/payments/{payment_id}/approve", response_class=HTMLResponse)
    async def approve(request: Request, payment_id: str) -> HTMLResponse:
        if not await ui.csrf_ok(request):
            return ui.refused(request, "csrf", 403)
        if not UUID.match(payment_id):
            return ui.refused(request, "invalid_input", 400)
        note = await ui.field(request, "note", 500) or "checked in the web UI"
        done = ui.post(request, f"/payments/{payment_id}/approve", {"note": note})
        return ui.render(request, "partials/approve_result.html", done=done)

    @app.post("/payments/execute", response_class=HTMLResponse)
    async def execute_by_id(request: Request) -> HTMLResponse:
        """A role that lists no claims (the settlement service) executes by payment id."""
        if not await ui.csrf_ok(request):
            return ui.refused(request, "csrf", 403)
        payment_id = await ui.field(request, "payment_id", 40)
        if not UUID.match(payment_id):
            return ui.refused(request, "invalid_input", 400)
        done = ui.post(request, f"/payments/{payment_id}/execute")
        return ui.render(request, "partials/execute_result.html", done=done)
