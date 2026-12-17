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
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, Response

from web import display
from web.api import Reply
from web.core import CLAIM_ID, CLAUSE, HERE, UUID, Ui

TABS = (
    "assessment",
    "coverage",
    "documents",
    "photos",
    "payments",
    "payee",
    "investigation",
    "audit",
)
LABELS = {
    "assessment": "Recommendation & reserve",
    "coverage": "Coverage and evidence",
    "documents": "Intake documents",
    "photos": "Photos",
    "payments": "Payment status",
    "payee": "Payee change",
    "investigation": "Investigation and payment hold",
    "audit": "Audit & trace",
}
JP = {"documents": "受付書類", "coverage": "補償と根拠", "payments": "支払い状況"}
# The V3 mock's three tabs come first; the other tabs stay one click away, under "More".
PRIMARY = ("documents", "coverage", "payments")
SECONDARY = ("assessment", "photos", "payee", "investigation", "audit")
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
# Why an investigator dismisses a signal or closes a case as cleared: the API's codes
# (SignalDismissalReason, ADR-155), offered as they are; the API checks them.
CLEARANCES = (
    "known_relationship",
    "verified_with_claimant",
    "evidence_explained",
    "insufficient_evidence",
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


def scenario_payee() -> dict[str, str]:
    data: dict[str, str] = json.loads(SCENARIO_PAYEE.read_text("utf-8"))
    return data


def register(app: FastAPI, ui: Ui) -> None:
    def tab_context(request: Request, claim_id: str, tab: str) -> dict[str, Any]:
        get = ui.get
        if tab == "assessment":
            return {"rec": get(request, f"/claims/{claim_id}/recommendation")}
        if tab == "coverage":
            return {
                "facts": get(request, f"/claims/{claim_id}/facts"),
                "coverage": get(request, f"/claims/{claim_id}/coverage"),
                "rec": get(request, f"/claims/{claim_id}/recommendation"),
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
                "purposes": PURPOSES,
            }
        if tab == "payments":
            return {
                "pays": get(request, f"/claims/{claim_id}/payments"),
                "excess_reasons": EXCESS_REASONS,
            }
        if tab == "payee":
            return {
                "history": get(request, f"/claims/{claim_id}/payee-changes"),
                "channels": CHANNELS,
                "purposes": PURPOSES,
            }
        if tab == "investigation":
            return {
                "cases": get(request, f"/claims/{claim_id}/investigations"),
                "signals": get(request, f"/claims/{claim_id}/fraud-signals"),
                "reasons": INVESTIGATION_REASONS,
                "clearances": CLEARANCES,
            }
        trail = get(request, f"/claims/{claim_id}/audit")
        return {"trail": trail, "rows": display.audit_rows(trail.body)}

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

    def claim_context(
        request: Request, claim_id: str, claim: Reply | None = None
    ) -> dict[str, Any]:
        """What the header, the stage bar, the next-action card and the summary read: the
        claim, its payouts, its recommendation and its documents, as the API returns them."""
        if claim is None:
            claim = ui.get(request, f"/claims/{claim_id}")
        pays = ui.get(request, f"/claims/{claim_id}/payments")
        payments = pays.body if pays.ok and isinstance(pays.body, list) else []
        body = claim.body if claim.ok and isinstance(claim.body, dict) else {}
        rec = ui.get(request, f"/claims/{claim_id}/recommendation")
        listed = ui.get(request, f"/claims/{claim_id}/documents")
        photo = next(
            (
                d.get("document_id")
                for d in (listed.body if listed.ok and isinstance(listed.body, list) else [])
                if isinstance(d, dict) and d.get("kind") == "photo"
            ),
            None,
        )
        status = str(body.get("status", ""))
        waits, next_actor = display.waiting_on(status, payments)
        switch_to = next(
            (
                name
                for name, entry in ui.users().items()
                if entry.get("role") == next_actor and next_actor != ui.role(request)
            ),
            None,
        )
        return {
            "claim": claim,
            "c": body,
            "payments": payments,
            "pay": display.open_payment(payments),
            "summary_rec": rec,
            "photo_id": photo if isinstance(photo, str) and UUID.match(photo) else None,
            "waits": waits,
            "next_actor": next_actor,
            "switch_to": switch_to,
            "stage": display.stage(status, payments, rec.ok),
            "tag": display.status_tag(status),
            "rec_labels": display.REC_LABELS,
        }

    @app.get("/claims/{claim_id}", response_class=HTMLResponse)
    def claim_page(request: Request, claim_id: str, tab: str = "documents") -> HTMLResponse:
        if not CLAIM_ID.match(claim_id):
            return ui.refused(request, "claim_not_found", 404)
        if ui.token(request) is None:
            return ui.refused(request, "no_identity", 401)
        if tab not in TABS:
            tab = PRIMARY[0]
        claim = ui.get(request, f"/claims/{claim_id}")
        if not claim.ok:
            # The API refused or does not know the claim: its answer only, no tabs, no panel,
            # and nothing else asked (a role no screen names, such as ai_ops, lands here).
            return ui.render(request, "claim.html", claim_id=claim_id, claim=claim)
        ui.session(request).last_claim = claim_id
        return ui.render(
            request,
            "claim.html",
            claim_id=claim_id,
            tab=tab,
            tabs=TABS,
            primary=PRIMARY,
            secondary=SECONDARY,
            labels=LABELS,
            jp=JP,
            suggested=SUGGESTED,
            question="",
            **claim_context(request, claim_id, claim),
            **tab_context(request, claim_id, tab),
        )

    def claim_screen(request: Request, claim_id: str, template: str, **extra: Any) -> HTMLResponse:
        """The approval and history screens of one claim: the same frame as its details."""
        if not CLAIM_ID.match(claim_id):
            return ui.refused(request, "claim_not_found", 404)
        if ui.token(request) is None:
            return ui.refused(request, "no_identity", 401)
        claim = ui.get(request, f"/claims/{claim_id}")
        if not claim.ok:
            # The answer to an action just sent is still shown above the API's refusal.
            return ui.render(request, "claim.html", claim_id=claim_id, claim=claim, **extra)
        ui.session(request).last_claim = claim_id
        context = claim_context(request, claim_id, claim)
        pay = context["pay"]
        clause = str(pay.get("policy_clause") or "") if pay else ""
        context["clause"] = (
            ui.get(request, f"/claims/{claim_id}/clauses/{clause}")
            if CLAUSE.match(clause)
            else None
        )
        if template == "history.html":
            trail = ui.get(request, f"/claims/{claim_id}/audit")
            context.update(trail=trail, rows=display.audit_rows(trail.body))
        context.update(extra)
        return ui.render(
            request, template, claim_id=claim_id, suggested=SUGGESTED, question="", **context
        )

    @app.get("/claims/{claim_id}/approval", response_class=HTMLResponse)
    def approval_page(request: Request, claim_id: str) -> HTMLResponse:
        return claim_screen(request, claim_id, "approval.html")

    @app.get("/claims/{claim_id}/history", response_class=HTMLResponse)
    def history_page(request: Request, claim_id: str) -> HTMLResponse:
        return claim_screen(request, claim_id, "history.html")

    @app.post("/claims/{claim_id}/approval/{payment_id}/{step}", response_class=HTMLResponse)
    async def approval_step(
        request: Request, claim_id: str, payment_id: str, step: str
    ) -> HTMLResponse:
        """Approve (after the reader ticked that they checked the evidence, the amount and
        the payee version) or execute, from the approval screen. The API decides both."""
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        if not UUID.match(payment_id) or step not in ("approve", "execute"):
            return ui.refused(request, "invalid_input", 400)
        if step == "approve":
            if not await ui.checked(request, "checked"):
                done = Reply(400, {"detail": "confirm_required"})
            else:
                done = ui.post(
                    request, f"/payments/{payment_id}/approve", {"note": "checked in web UI"}
                )
            label = "Approve"
        else:
            done = ui.post(request, f"/payments/{payment_id}/execute")
            label = "Execute"
        return claim_screen(request, claim_id, "approval.html", action=done, done_label=label)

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
            primary=PRIMARY,
            secondary=SECONDARY,
            labels=LABELS,
            jp=JP,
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

    async def clearance(request: Request) -> str | None:
        reason = await ui.field(request, "reason_code", 40)
        return reason if reason in CLEARANCES else None

    @app.post("/claims/{claim_id}/fraud-signals/dismissal", response_class=HTMLResponse)
    async def dismiss_signal(request: Request, claim_id: str) -> HTMLResponse:
        """An investigator dismisses an open fraud signal with a reason code (ADR-155)."""
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        signal_id = await ui.field(request, "signal_id", 40)
        reason = await clearance(request)
        if not UUID.match(signal_id) or reason is None:
            return draw_tab(request, claim_id, "investigation", action=INVALID)
        done = ui.post(
            request,
            f"/claims/{claim_id}/fraud-signals/{signal_id}/dismissal",
            {"reason_code": reason},
        )
        return draw_tab(
            request, claim_id, "investigation", action=done, done_label="Dismiss signal"
        )

    @app.post("/claims/{claim_id}/investigations/closure", response_class=HTMLResponse)
    async def close_case(request: Request, claim_id: str) -> HTMLResponse:
        """An investigator closes an open case as cleared, with a reason code (ADR-155)."""
        if (stop := await guard(request, claim_id)) is not None:
            return stop
        case_id = await ui.field(request, "case_id", 40)
        reason = await clearance(request)
        if not UUID.match(case_id) or reason is None:
            return draw_tab(request, claim_id, "investigation", action=INVALID)
        done = ui.post(
            request,
            f"/claims/{claim_id}/investigations/{case_id}/closure",
            {"reason_code": reason},
        )
        return draw_tab(
            request, claim_id, "investigation", action=done, done_label="Close as cleared"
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
        return ui.render(
            request,
            "partials/copilot_answer.html",
            claim_id=claim_id,
            answer=done,
            asked=question,
        )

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
        return ui.render(request, "partials/cited.html", cited=cited, claim_id=claim_id)

    @app.get("/claims/{claim_id}/cited/close", response_class=HTMLResponse)
    def close_citation(request: Request, claim_id: str) -> HTMLResponse:
        """Empties the evidence card above the claim (a GET that changes nothing)."""
        return HTMLResponse("")
