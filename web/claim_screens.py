"""The claim screen of the web UI (ADR-151): overview, tabs and the actions on one claim.

Tabs: recommendation and reserve, coverage (extraction, facts, coverage with citations,
search), documents (open by id, summary), photos (blurred; damage run and the comparison
with the estimate; reveal an original), payouts (propose, approve, execute), payee change
(request, out-of-band verification, approve or send back, reveal), investigation (cases,
open, notes), audit and trace. Each action is one API call; the tab is drawn again with the
API's answer on top. The Copilot panel is pinned on the right.

Nothing here decides: who may do what, holds, limits and masking are the API's. Every
role is offered every tab; the API answers each one, and a refusal is shown as its code.
"""

from __future__ import annotations

import json
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response
from python_multipart.exceptions import MultipartParseError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from web import display, workflow
from web.api import Reply
from web.core import CLAIM_ID, CLAUSE, FORM_KEY, HERE, UUID, Ui

# The claim's tabs follow the work (ADR-151, third revision): each tab holds the sections
# one step needs, and each section is drawn again on its own after an action. A section's
# name still opens the tab that holds it (?tab=documents opens Evidence).
TABS = ("assessment", "coverage", "payments", "investigation", "audit")
LABELS = {
    "assessment": "Assessment",
    "coverage": "Evidence",
    "payments": "Payout",
    "investigation": "Investigation",
    "audit": "History",
}
SECTIONS = {
    "assessment": ("assessment",),
    "coverage": ("documents", "coverage", "photos"),
    "payments": ("payments", "payee"),
    "investigation": ("investigation",),
    "audit": ("audit",),
}
TAB_OF = {section: tab for tab, names in SECTIONS.items() for section in names}
# Tabs whose first section's main button is the next step's action: when the next step
# is the user's and its tab is open, that button is the page's one filled button.
LEAD_TABS = ("assessment", "coverage")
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
CHANNELS = {
    "phone_on_file": "Phone given at intake (phone_on_file)",
    "branch_in_person": "Branch, in person (branch_in_person)",
}
PURPOSES = ("payment_dispute", "fraud_investigation", "regulatory_request")
# The approver's two answers to a payee change, and the API route each one calls. The page
# says "send back" for the second (ADR-151: no rejection words on screen).
PAYEE_DECISIONS = {"approve": "approve", "send_back": "decline"}
# Demo convenience (as the workbench): the scenario's new account for CL-30877, sent to the
# API without being drawn on screen.
SCENARIO_PAYEE = HERE.parent / "tests/fixtures/synthetic/claims/CL-30877/payee_change.json"
INVALID = Reply(400, {"detail": "invalid_input"})
NEXT_BY_STATUS = workflow.NEXT_BY_STATUS
NEXT_BY_STEP = workflow.NEXT_BY_STEP


def scenario_payee() -> dict[str, str]:
    data: dict[str, str] = json.loads(SCENARIO_PAYEE.read_text("utf-8"))
    return data


def register(app: FastAPI, ui: Ui) -> None:
    def claim_work(request: Request, claim_id: str, claim: Reply) -> dict[str, Any]:
        work = workflow.read_work(ui, request, claim_id, claim)
        if work and work["c"].get("can_view_fraud_signals") is True:
            signals = ui.get(request, f"/claims/{claim_id}/fraud-signals?review=true")
            work["signals"] = signals
            if signals.ok and isinstance(signals.body, dict):
                work["fraud_review"] = signals.body.get("review")
        return work

    def tab_context(
        request: Request, claim_id: str, tab: str, work: dict[str, Any]
    ) -> dict[str, Any]:
        """What every section of the tab needs, each asked of the API once."""
        context = {**work, "sections": SECTIONS[tab]}
        for section in SECTIONS[tab]:
            context.update(section_context(request, claim_id, section, context))
        return context

    def evidence_files(request: Request, claim_id: str) -> dict[str, Any]:
        docs = ui.get(request, f"/claims/{claim_id}/documents")
        files = docs.body if docs.ok and isinstance(docs.body, list) else []
        rows = [item for item in files if isinstance(item, dict)]
        return {
            "docs": docs,
            "photos": [item for item in rows if item.get("kind") == "photo"],
            "papers": [item for item in rows if item.get("kind") != "photo"],
        }

    def section_context(
        request: Request, claim_id: str, tab: str, known: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        known = known or {}
        get = ui.get
        if tab == "assessment":
            return {"rec": known.get("rec") or get(request, f"/claims/{claim_id}/recommendation")}
        if tab == "coverage":
            return {
                "facts": get(request, f"/claims/{claim_id}/facts"),
                "coverage": get(request, f"/claims/{claim_id}/coverage"),
            }
        if tab == "documents":
            return evidence_files(request, claim_id)
        if tab == "photos":
            return {
                **({} if "docs" in known else evidence_files(request, claim_id)),
                "rec": known.get("rec") or get(request, f"/claims/{claim_id}/recommendation"),
                "purposes": PURPOSES,
            }
        if tab == "payments":
            return {
                "pays": known.get("pays") or get(request, f"/claims/{claim_id}/payments"),
                "excess_reasons": EXCESS_REASONS,
            }
        if tab == "payee":
            return {
                "history": known.get("history")
                or get(request, f"/claims/{claim_id}/payee-changes"),
                "excess_reasons": EXCESS_REASONS,
                "channels": CHANNELS,
                "purposes": PURPOSES,
            }
        if tab == "investigation":
            return {
                "cases": get(request, f"/claims/{claim_id}/investigations"),
                "signals": known.get("signals")
                or get(request, f"/claims/{claim_id}/fraud-signals"),
                "reasons": INVESTIGATION_REASONS,
            }
        trail = get(request, f"/claims/{claim_id}/audit")
        return {"trail": trail, "rows": display.audit_rows(trail.body)}

    def draw_tab(
        request: Request, claim_id: str, tab: str, status_code: int = 200, **extra: Any
    ) -> HTMLResponse:
        work = claim_work(request, claim_id, ui.get(request, f"/claims/{claim_id}"))
        context = section_context(request, claim_id, tab, work)
        return ui.render(
            request,
            "partials/claim_section.html",
            status_code,
            claim_id=claim_id,
            section=tab,
            tab=TAB_OF[tab],
            refresh=bool(work and request.headers.get("HX-Request")),
            **{**work, **context, **extra},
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
    def claim_page(request: Request, claim_id: str, tab: str = "") -> HTMLResponse:
        if not CLAIM_ID.match(claim_id):
            return ui.refused(request, "claim_not_found", 404)
        if ui.token(request) is None:
            return ui.refused(request, "no_identity", 401)
        claim = ui.get(request, f"/claims/{claim_id}")
        if not claim.ok:
            # The API refused or does not know the claim: its answer only, no tabs, no panel,
            # and nothing else asked (a role no screen names, such as ai_ops, lands here).
            return ui.render(request, "claim.html", claim_id=claim_id, claim=claim)
        return render_claim(request, claim_id, claim, tab, partial=False)

    def render_claim(
        request: Request, claim_id: str, claim: Reply, tab: str, *, partial: bool
    ) -> HTMLResponse:
        work = claim_work(request, claim_id, claim)
        selected = TAB_OF.get(tab, work["next_tab"] if not tab else TABS[0])
        return ui.render(
            request,
            "partials/claim_tabs.html" if partial else "claim.html",
            claim_id=claim_id,
            claim=claim,
            lead=work["mine"] and selected == work["next_tab"] and selected in LEAD_TABS,
            refresh=partial and bool(request.headers.get("HX-Request")),
            payee_view=tab == "payee",
            photo_view=tab == "photos",
            tab=selected,
            tabs=TABS,
            labels=LABELS,
            suggested=SUGGESTED,
            question="",
            **tab_context(request, claim_id, selected, work),
        )

    @app.get("/claims/{claim_id}/tab/{tab}", response_class=HTMLResponse)
    def claim_tab(request: Request, claim_id: str, tab: str) -> HTMLResponse:
        """Re-read the task when switching tabs so emphasis follows the open section."""
        if not CLAIM_ID.match(claim_id) or tab not in TAB_OF:
            return ui.refused(request, "claim_not_found", 404)
        claim = ui.get(request, f"/claims/{claim_id}")
        if not claim.ok:
            return ui.refused(request, claim.code, claim.status or 502)
        return render_claim(request, claim_id, claim, tab, partial=True)

    @app.post("/claims/{claim_id}/fraud-check", response_class=HTMLResponse)
    async def check_signals(request: Request, claim_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        done = ui.post(request, f"/claims/{claim_id}/fraud-check")
        return draw_tab(request, claim_id, "investigation", action=done, done_label="Fraud check")

    # --- recommendation and reserve ---

    @app.post("/claims/{claim_id}/recommendation", response_class=HTMLResponse)
    async def compute_recommendation(request: Request, claim_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        done = ui.post(request, f"/claims/{claim_id}/recommendation")
        if request.headers.get("HX-Target") == "sec-investigation":
            if done.ok and not done.held:
                anchor = (
                    "claim-progress"
                    if done.body.get("recommendation") == "refer_to_investigation"
                    else "basis"
                )
                return HTMLResponse(
                    headers={"HX-Redirect": f"/claims/{claim_id}?tab=assessment#{anchor}"}
                )
            return draw_tab(request, claim_id, "investigation", action=done, done_label="Compute")
        return draw_tab(request, claim_id, "assessment", action=done, done_label="Compute")

    @app.post("/claims/{claim_id}/supplement", response_class=HTMLResponse)
    async def supplement(request: Request, claim_id: str) -> HTMLResponse:
        # Require HTMX's header before parsing. Never let a file roll over to disk.
        if not request.headers.get("x-csrf-token"):
            return ui.refused(request, "csrf", 403)
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        if not ui.token(request):
            return ui.refused(request, "no_identity", 401)
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MultiPartParser.spool_max_size:
                return ui.refused(request, "payload_too_large", 413)
            body.extend(chunk)

        async def stream() -> AsyncGenerator[bytes]:
            yield bytes(body)
            yield b""

        try:
            form = await MultiPartParser(
                request.headers, stream(), max_files=1, max_fields=1
            ).parse()
        except (MultiPartException, MultipartParseError, ValueError):
            return ui.refused(request, "invalid_input", 400)
        try:
            key, pdf = form.get("idempotency_key"), form.get("file")
            if (
                not isinstance(key, str)
                or not FORM_KEY.fullmatch(key)
                or not isinstance(pdf, UploadFile)
            ):
                return ui.refused(request, "invalid_input", 400)
            content = await pdf.read()
        finally:
            await form.close()
        if not content.startswith(b"%PDF-"):
            return ui.refused(request, "unsupported_file", 415)
        done = await run_in_threadpool(
            ui.api.call,
            ui.token(request),
            "POST",
            "/intake/documents",
            document=(claim_id, content),
            idempotency_key=key,
        )
        if not done.ok or done.held:
            return draw_tab(request, claim_id, "documents", action=done)
        # Document changes leave the photo assessment current (ADR-060).
        stopped = None
        for stage in ("extraction", "coverage", "fraud-check"):
            result = await run_in_threadpool(ui.post, request, f"/claims/{claim_id}/{stage}")
            if not result.ok or result.held:
                stopped = result
                break
        # Recalculate even on hold so the last recommendation reflects incomplete checks.
        rec = await run_in_threadpool(ui.post, request, f"/claims/{claim_id}/recommendation")
        if stopped is None and rec.ok and not rec.held:
            return HTMLResponse(headers={"HX-Redirect": f"/claims/{claim_id}?tab=assessment"})
        return draw_tab(
            request,
            claim_id,
            "documents",
            action=stopped or rec,
            done_label="Reassessment",
            uploaded=True,
            recalculated=rec,
        )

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

    @app.get("/claims/{claim_id}/photo-view/{document_id}", response_class=HTMLResponse)
    def photo_view(request: Request, claim_id: str, document_id: str) -> HTMLResponse:
        """The enlarged viewer only links to masked photos on this claim's visible list."""
        if not CLAIM_ID.match(claim_id) or not UUID.match(document_id):
            return ui.refused(request, "invalid_input", 400)
        files = evidence_files(request, claim_id)
        docs = files["docs"]
        if not docs.ok:
            return ui.refused(request, docs.code, docs.status or 502)
        ids = [photo["document_id"] for photo in files["photos"]]
        if document_id not in ids:
            return ui.refused(request, "document_not_found", 404)
        return ui.render(
            request,
            "partials/photo_detail.html",
            claim_id=claim_id,
            ids=ids,
            index=ids.index(document_id),
        )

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

    @app.post("/claims/{claim_id}/photos/original", response_class=HTMLResponse)
    async def reveal_photo(request: Request, claim_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        document_id = await ui.field(request, "document_id", 40)
        if not UUID.match(document_id):
            return ui.refused(request, "invalid_input", 400)
        purpose = await ui.field(request, "purpose", 40)
        reply, media_type, content = ui.api.picture(
            ui.token(request),
            "POST",
            f"/documents/{document_id}/original",
            {"purpose": purpose},
        )
        key = ui.blobs.put(ui.session(request).sid, media_type, content) if content else None
        return ui.render(request, "partials/photo_reveal.html", reply=reply, key=key)

    @app.get("/reveal/{key}", response_model=None)
    def revealed(request: Request, key: str) -> Response:
        blob = ui.blobs.get(ui.session(request).sid, key)
        if blob is None:
            return Response(status_code=404)
        return Response(blob.content, media_type=blob.media_type)

    @app.post("/claims/{claim_id}/damage", response_class=HTMLResponse)
    async def run_damage(request: Request, claim_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        done = ui.post(request, f"/claims/{claim_id}/damage")
        # A display preference only. Only photos returned by the fresh document list render.
        selected_photo = await ui.field(request, "selected_photo", 40)
        results = {}
        if done.ok and not done.held and isinstance(done.body, dict):
            results = {item["document_id"]: item for item in done.body.get("photos", [])}
        return draw_tab(
            request, claim_id, "photos", action=done, selected_photo=selected_photo, results=results
        )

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
        if request.headers.get("HX-Request") and done.code in (
            "excess_reason_required",
            "invalid_input",
        ):
            # Leave the original fields in the browser. No submitted text in the error.
            feedback = ui.render(request, "partials/reply.html", r=done, prefix="Propose payout")
            feedback.headers["HX-Retarget"] = "#proposal-feedback"
            feedback.headers["HX-Reswap"] = "innerHTML"
            return feedback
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

    # --- payee change ---

    async def version_of(request: Request) -> int | None:
        text = await ui.field(request, "version", 6)
        return int(text) if text.isdigit() and 0 < int(text) < 100_000 else None

    @app.post("/claims/{claim_id}/payee", response_class=HTMLResponse)
    async def request_payee(request: Request, claim_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        if await ui.checked(request, "use_scenario"):
            payee = scenario_payee()
        else:
            payee = {
                "account_holder": await ui.field(request, "account_holder", 120),
                "account_number": await ui.field(request, "account_number", 30),
                "ifsc": await ui.field(request, "ifsc", 20),
            }
        done = ui.post(request, f"/claims/{claim_id}/payee", payee)
        return draw_tab(request, claim_id, "payee", action=done, done_label="Request change")

    @app.post("/claims/{claim_id}/payee/verification", response_class=HTMLResponse)
    async def verify_payee(request: Request, claim_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        version = await version_of(request)
        if version is None:
            return draw_tab(request, claim_id, "payee", action=INVALID)
        outcome = await ui.field(request, "outcome", 20)
        channel = await ui.field(request, "channel", 40)
        body: dict[str, Any] = {"channel": channel, "outcome": outcome}
        if outcome == "confirmed":
            if await ui.checked(request, "use_scenario_digits"):
                digits = [d for d in scenario_payee()["account_number"] if d.isdigit()]
                body["account_last4"] = "".join(digits[-4:])
            else:
                body["account_last4"] = await ui.field(request, "account_last4", 4)
        done = ui.post(request, f"/claims/{claim_id}/payee/{version}/verification", body)
        return draw_tab(request, claim_id, "payee", action=done, done_label="Verification")

    @app.post("/claims/{claim_id}/payee/decide", response_class=HTMLResponse)
    async def decide_payee(request: Request, claim_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        version = await version_of(request)
        decision = PAYEE_DECISIONS.get(await ui.field(request, "decision", 10))
        if version is None or decision is None:
            return draw_tab(request, claim_id, "payee", action=INVALID)
        done = ui.post(request, f"/claims/{claim_id}/payee/{version}/{decision}", {})
        label = "Approve payee change" if decision == "approve" else "Send back payee change"
        return draw_tab(request, claim_id, "payee", action=done, done_label=label)

    @app.post("/claims/{claim_id}/payee/unmask", response_class=HTMLResponse)
    async def unmask_payee(request: Request, claim_id: str) -> HTMLResponse:
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        version = await version_of(request)
        if version is None:
            return ui.refused(request, "invalid_input", 400)
        purpose = await ui.field(request, "purpose", 40)
        shown = ui.post(request, f"/claims/{claim_id}/payee/{version}/unmask", {"purpose": purpose})
        return ui.render(request, "partials/payee_reveal.html", shown=shown)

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

    # --- audit and trace ---

    @app.get("/claims/{claim_id}/trace", response_class=HTMLResponse)
    def claim_trace(request: Request, claim_id: str, reads: str = "") -> HTMLResponse:
        if not CLAIM_ID.match(claim_id):
            return ui.refused(request, "claim_not_found", 404)
        reply = ui.get(request, f"/claims/{claim_id}/trace")
        rows: list[dict[str, Any]] = []
        if reply.ok and isinstance(reply.body, dict):
            spans = list(reply.body.get("spans", []))
            if reads != "1":
                hidden = {
                    s["trace_id"] for s in spans if s.get("attributes", {}).get("method") == "GET"
                }
                spans = [s for s in spans if s["trace_id"] not in hidden]
            for s in spans:
                attrs = s.get("attributes", {})
                detail = " ".join(
                    str(attrs[k]) for k in ("status_code", "outcome", "reason") if k in attrs
                )
                rows.append(
                    {
                        "at": s["started_at"],
                        "what": ("↳ " if s.get("parent_span_id") else "") + s["name"],
                        "actor": "—",
                        "result": f"{s['status']} {detail}".strip(),
                        "ms": s["duration_ms"],
                    }
                )
            for e in reply.body.get("events", []):
                rows.append(
                    {
                        "at": e["ts"],
                        "what": f"audit · {e['action']}",
                        "actor": e["actor"],
                        "result": " ".join(
                            (display.outcome_label(e["outcome"]), e.get("reason") or "")
                        ).strip(),
                        "ms": "—",
                    }
                )
            rows.sort(key=lambda row: str(row["at"]))
        return ui.render(request, "partials/trace.html", reply=reply, rows=rows)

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
