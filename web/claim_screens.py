"""The claim screen of the web UI (ADR-151): overview, tabs and the actions on one claim.

Tabs: recommendation and reserve, coverage (extraction, facts, coverage with citations,
search), documents (open by id, summary), photos (blurred; damage run and the comparison
with the estimate), payouts (propose, approve, execute) and investigation (cases, open,
notes). Each action is one API call; the tab is drawn again with the API's answer on top.
The Copilot panel is pinned on the right. Payee change, audit and trace and every reveal
stay in the Streamlit workbench (ADR-151, scope of five screens).

Nothing here decides: who may do what, holds, limits and masking are the API's. Every
role is offered every tab; the API answers each one, and a refusal is shown as its code.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response

from web import display
from web.core import CLAIM_ID, CLAUSE, UUID, Ui

TABS = (
    "assessment",
    "coverage",
    "documents",
    "photos",
    "payments",
    "investigation",
)
LABELS = {
    "assessment": "Recommendation & reserve",
    "coverage": "Coverage 補償",
    "documents": "Documents 受付資料",
    "photos": "Photos 写真",
    "payments": "Payouts 支払",
    "investigation": "Investigation 調査",
}
# Suggested Copilot questions: a click only fills the input (ADR-130), it sends nothing.
SUGGESTED = (
    "What documents are missing for this claim?",
    "Which policy clauses cover this damage? Cite them.",
    "How was the reserve computed?",
    "Is a payout waiting for approval, and who must approve it?",
)
EXCESS_REASONS = ("supplementary_estimate", "hidden_damage", "surveyor_assessment", "other")
INVESTIGATION_REASONS = (
    "photo_reuse",
    "shared_bank_account",
    "shared_phone",
    "garage_cluster",
    "late_reporting",
    "inflated_estimate",
    "inconsistent_statements",
    "document_tampering",
)


def register(app: FastAPI, ui: Ui) -> None:
    def tab_context(request: Request, claim_id: str, tab: str) -> dict[str, Any]:
        get = ui.get
        if tab == "assessment":
            return {"rec": get(request, f"/claims/{claim_id}/recommendation")}
        if tab == "coverage":
            return {
                "facts": get(request, f"/claims/{claim_id}/facts"),
                "coverage": get(request, f"/claims/{claim_id}/coverage"),
            }
        if tab == "documents":
            return {"docs": get(request, f"/claims/{claim_id}/documents")}
        if tab == "photos":
            docs = get(request, f"/claims/{claim_id}/documents")
            photos = [
                d
                for d in (docs.body if docs.ok and isinstance(docs.body, list) else [])
                if isinstance(d, dict) and d.get("kind") == "photo"
            ]
            return {
                "docs": docs,
                "photos": photos,
                "rec": get(request, f"/claims/{claim_id}/recommendation"),
            }
        if tab == "payments":
            return {
                "pays": get(request, f"/claims/{claim_id}/payments"),
                "excess_reasons": EXCESS_REASONS,
            }
        return {
            "cases": get(request, f"/claims/{claim_id}/investigations"),
            "reasons": INVESTIGATION_REASONS,
        }

    def draw_tab(
        request: Request, claim_id: str, tab: str, status_code: int = 200, **extra: Any
    ) -> HTMLResponse:
        context = tab_context(request, claim_id, tab)
        context.update(extra)
        return ui.render(
            request,
            f"partials/tab_{tab}.html",
            status_code,
            claim_id=claim_id,
            tab=tab,
            **context,
        )

    async def guard(request: Request, claim_id: str) -> HTMLResponse | None:
        """CSRF first (before any API call), then the id's shape."""
        if not await ui.csrf_ok(request):
            return ui.refused(request, "csrf", 403)
        if not CLAIM_ID.match(claim_id):
            return ui.refused(request, "claim_not_found", 404)
        return None

    # --- the page and its tabs ---

    @app.get("/claims/{claim_id}", response_class=HTMLResponse)
    def claim_page(request: Request, claim_id: str, tab: str = "assessment") -> HTMLResponse:
        if not CLAIM_ID.match(claim_id):
            return ui.refused(request, "claim_not_found", 404)
        if ui.token(request) is None:
            return ui.refused(request, "no_identity", 401)
        if tab not in TABS:
            tab = TABS[0]
        claim = ui.get(request, f"/claims/{claim_id}")
        if not claim.ok:
            # The API refused or does not know the claim: its answer only, no tabs, no panel,
            # and nothing else asked (a role no screen names, such as ai_ops, lands here).
            return ui.render(request, "claim.html", claim_id=claim_id, claim=claim)
        pays = ui.get(request, f"/claims/{claim_id}/payments")
        payments = pays.body if pays.ok and isinstance(pays.body, list) else []
        body = claim.body if claim.ok and isinstance(claim.body, dict) else {}
        waits, next_actor = display.waiting_on(str(body.get("status", "")), payments)
        return ui.render(
            request,
            "claim.html",
            claim_id=claim_id,
            claim=claim,
            c=body,
            waits=waits,
            next_actor=next_actor,
            tab=tab,
            tabs=TABS,
            labels=LABELS,
            suggested=SUGGESTED,
            question="",
            **tab_context(request, claim_id, tab),
        )

    @app.get("/claims/{claim_id}/tab/{tab}", response_class=HTMLResponse)
    def claim_tab(request: Request, claim_id: str, tab: str) -> HTMLResponse:
        if not CLAIM_ID.match(claim_id) or tab not in TABS:
            return ui.refused(request, "claim_not_found", 404)
        return ui.render(
            request,
            "partials/claim_tabs.html",
            claim_id=claim_id,
            tab=tab,
            tabs=TABS,
            labels=LABELS,
            **tab_context(request, claim_id, tab),
        )

    # --- recommendation and reserve ---

    @app.post("/claims/{claim_id}/recommendation", response_class=HTMLResponse)
    async def compute_recommendation(request: Request, claim_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        done = ui.post(request, f"/claims/{claim_id}/recommendation")
        return draw_tab(request, claim_id, "assessment", action=done, done_label="Compute")

    # --- coverage ---

    @app.post("/claims/{claim_id}/extraction", response_class=HTMLResponse)
    async def run_extraction(request: Request, claim_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        done = ui.post(request, f"/claims/{claim_id}/extraction")
        return draw_tab(request, claim_id, "coverage", action=done, done_label="Extraction")

    @app.post("/claims/{claim_id}/coverage", response_class=HTMLResponse)
    async def run_coverage(request: Request, claim_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        done = ui.post(request, f"/claims/{claim_id}/coverage")
        return draw_tab(request, claim_id, "coverage", action=done, done_label="Coverage check")

    @app.post("/claims/{claim_id}/search", response_class=HTMLResponse)
    async def search(request: Request, claim_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        query = await ui.field(request, "query", 1000)
        found = ui.post(request, f"/claims/{claim_id}/search", {"query": query})
        return draw_tab(request, claim_id, "coverage", found=found, query=query)

    # --- documents ---

    @app.get("/claims/{claim_id}/document", response_class=HTMLResponse)
    def open_document(request: Request, claim_id: str, document_id: str = "") -> HTMLResponse:
        """GET /documents/{id}: a party asking outside its list is refused (and audited)."""
        if not CLAIM_ID.match(claim_id):
            return ui.refused(request, "claim_not_found", 404)
        document_id = document_id.strip()
        if not UUID.match(document_id):
            return ui.refused(request, "invalid_input", 400)
        opened = ui.get(request, f"/documents/{document_id}")
        return ui.render(request, "partials/document_open.html", opened=opened)

    @app.post("/claims/{claim_id}/documents/{document_id}/summary", response_class=HTMLResponse)
    async def summarise(request: Request, claim_id: str, document_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        if not UUID.match(document_id):
            return ui.refused(request, "invalid_input", 400)
        run = ui.post(request, f"/documents/{document_id}/summary")
        return ui.render(request, "partials/document_summary.html", run=run)

    # --- photos ---

    @app.get("/claims/{claim_id}/photos/{document_id}", response_model=None)
    def blurred_photo(request: Request, claim_id: str, document_id: str) -> Response:
        """The blurred photo as the API's redactor releases it, passed through."""
        if not CLAIM_ID.match(claim_id) or not UUID.match(document_id):
            return Response(status_code=404)
        reply, media_type, content = ui.api.picture(
            ui.token(request), "GET", f"/documents/{document_id}/image"
        )
        if not content:
            return Response(status_code=reply.status or 502)
        return Response(content, media_type=media_type)

    @app.post("/claims/{claim_id}/damage", response_class=HTMLResponse)
    async def run_damage(request: Request, claim_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        done = ui.post(request, f"/claims/{claim_id}/damage")
        return draw_tab(request, claim_id, "photos", action=done, done_label="Damage run")

    # --- payouts ---

    @app.post("/claims/{claim_id}/payments", response_class=HTMLResponse)
    async def propose(request: Request, claim_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        body: dict[str, Any] = {
            "amount": (await ui.field(request, "amount", 40)).replace(",", ""),
            "reason": await ui.field(request, "reason", 1000),
            "policy_clause": await ui.field(request, "policy_clause", 40),
        }
        key = await ui.form_key(request)
        if key is None:
            return ui.refused(request, "idempotency_key_required", 400)
        excess = await ui.field(request, "excess_reason_code", 40)
        if excess:
            body["excess_reason_code"] = excess
        done = ui.post(request, f"/claims/{claim_id}/payments", body, idempotency_key=key)
        return draw_tab(request, claim_id, "payments", action=done, done_label="Propose payout")

    @app.post("/claims/{claim_id}/payments/{payment_id}/approve", response_class=HTMLResponse)
    async def approve_here(request: Request, claim_id: str, payment_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        if not UUID.match(payment_id):
            return ui.refused(request, "invalid_input", 400)
        done = ui.post(request, f"/payments/{payment_id}/approve", {"note": "checked in web UI"})
        return draw_tab(request, claim_id, "payments", action=done, done_label="Approve")

    @app.post("/claims/{claim_id}/payments/{payment_id}/execute", response_class=HTMLResponse)
    async def execute_here(request: Request, claim_id: str, payment_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        if not UUID.match(payment_id):
            return ui.refused(request, "invalid_input", 400)
        done = ui.post(request, f"/payments/{payment_id}/execute")
        return draw_tab(request, claim_id, "payments", action=done, done_label="Execute")

    # --- investigation ---

    @app.post("/claims/{claim_id}/investigations", response_class=HTMLResponse)
    async def open_case(request: Request, claim_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        body: dict[str, Any] = {"reason_code": await ui.field(request, "reason_code", 40)}
        signal_id = await ui.field(request, "signal_id", 40)
        if signal_id:
            body["signal_id"] = signal_id
        done = ui.post(request, f"/claims/{claim_id}/investigations", body)
        return draw_tab(
            request, claim_id, "investigation", action=done, done_label="Open investigation"
        )

    @app.get("/claims/{claim_id}/notes", response_class=HTMLResponse)
    def read_notes(request: Request, claim_id: str, case_id: str = "") -> HTMLResponse:
        if not CLAIM_ID.match(claim_id) or not UUID.match(case_id.strip()):
            return ui.refused(request, "invalid_input", 400)
        notes = ui.get(request, f"/investigations/{case_id.strip()}/notes")
        return ui.render(request, "partials/notes.html", notes=notes, case_id=case_id.strip())

    @app.post("/claims/{claim_id}/notes", response_class=HTMLResponse)
    async def add_note(request: Request, claim_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        case_id = await ui.field(request, "case_id", 40)
        if not UUID.match(case_id):
            return ui.refused(request, "invalid_input", 400)
        text = await ui.field(request, "text", 4000)
        added = ui.post(request, f"/investigations/{case_id}/notes", {"text": text})
        notes = ui.get(request, f"/investigations/{case_id}/notes")
        return ui.render(request, "partials/notes.html", notes=notes, case_id=case_id, added=added)

    # --- copilot panel ---

    @app.get("/claims/{claim_id}/copilot/input", response_class=HTMLResponse)
    def copilot_input(request: Request, claim_id: str, q: int = -1) -> HTMLResponse:
        """A suggested question only fills the input; nothing is sent to the copilot."""
        if not CLAIM_ID.match(claim_id):
            return ui.refused(request, "claim_not_found", 404)
        question = SUGGESTED[q] if 0 <= q < len(SUGGESTED) else ""
        return ui.render(
            request, "partials/copilot_input.html", claim_id=claim_id, question=question
        )

    @app.post("/claims/{claim_id}/copilot", response_class=HTMLResponse)
    async def ask_copilot(request: Request, claim_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        question = await ui.field(request, "question", 2000)
        if not question:
            return ui.refused(request, "invalid_input", 400)
        done = ui.post(request, f"/claims/{claim_id}/copilot", {"question": question})
        return ui.render(request, "partials/copilot_answer.html", claim_id=claim_id, answer=done)

    @app.get("/claims/{claim_id}/cited", response_class=HTMLResponse)
    def open_citation(
        request: Request, claim_id: str, clause: str = "", document_id: str = "", page: int = 0
    ) -> HTMLResponse:
        """Open a cited clause or page of this claim (the API checks it belongs here)."""
        if not CLAIM_ID.match(claim_id):
            return ui.refused(request, "claim_not_found", 404)
        if CLAUSE.match(clause):
            cited = ui.get(request, f"/claims/{claim_id}/clauses/{clause}")
        elif UUID.match(document_id) and 0 < page < 10_000:
            cited = ui.get(request, f"/claims/{claim_id}/documents/{document_id}/pages/{page}")
        else:
            return ui.refused(request, "invalid_input", 400)
        return ui.render(request, "partials/cited.html", cited=cited)
