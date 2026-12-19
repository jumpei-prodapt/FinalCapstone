"""The web UI's screens beyond one claim (ADR-151): the approval queue (payouts and payee
changes), fraud cases, security events, AI monitoring and the first notice by phone.

Each screen lists what the API returns for the signed-in user and sends each action as one
API call. Every role is offered the same controls; the API decides each one (authority by
role, no self-approval, the hold while an investigation is open, the approval bound to the
amount and the payee version). Counts are of the data loaded now; a fraud signal is a lead
for a person, never a finding, and nothing here labels or closes a claim.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from typing import Any
from urllib.parse import urlencode

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse

from web import display
from web import monitoring as ops
from web.core import UUID, Ui

OPEN_PAYMENT = frozenset({"proposed", "held", "approved"})
OPEN_PAYEE = frozenset({"pending_verification", "pending_approval"})
WINDOWS = {"24": "Last 24 hours", "168": "Last 7 days", "720": "Last 30 days"}
INCIDENT_TYPES = ("collision", "theft", "flood", "fire", "vandalism", "other")


def reasons_text(rec: dict[str, Any]) -> str:
    """Each reason code once, with the stages it came from."""
    stages: dict[str, list[str]] = {}
    for reason in rec.get("reasons", []):
        found = stages.setdefault(str(reason.get("code")), [])
        if reason.get("stage") and reason["stage"] not in found:
            found.append(str(reason["stage"]))
    return "; ".join(f"{c} ({', '.join(w)})" if w else c for c, w in stages.items()) or "—"


def register(app: FastAPI, ui: Ui) -> None:
    def queue(request: Request) -> dict[str, Any]:
        listed, ids = ui.list_claims(request)
        rows: list[dict[str, Any]] = []
        payee_rows: list[dict[str, Any]] = []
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
            changes = ui.get(request, f"/claims/{claim_id}/payee-changes")
            if changes.ok and isinstance(changes.body, list):
                payee_rows += [
                    {"claim_id": claim_id, **c}
                    for c in changes.body
                    if isinstance(c, dict) and c.get("status") in OPEN_PAYEE
                ]
            elif changes.status not in (401, 403):
                unread.append(f"{claim_id} payee changes ({changes.code})")
        return {"listed": listed, "rows": rows, "payee_rows": payee_rows, "unread": unread}

    @app.get("/approvals", response_class=HTMLResponse)
    def approvals(request: Request, p: str = "") -> HTMLResponse:
        """Approvals as list and detail: payouts routed to this user's role first (compared
        with the API's required_approver_role), then the rest; the selected payout shows its
        basis and the checks beside the one action. The API decides the approval."""
        if ui.token(request) is None:
            return ui.render(
                request,
                "approvals.html",
                listed=None,
                rows=[],
                payee_rows=[],
                unread=[],
                chosen=None,
                claim=None,
            )
        found = queue(request)
        role = ui.role(request)
        changing = {change["claim_id"] for change in found["payee_rows"]}
        under_review = {
            c["claim_id"]
            for c in (found["listed"].body if found["listed"].ok else [])
            if isinstance(c, dict) and c.get("status") == "investigation"
        }
        for row in found["rows"]:
            row["changing"] = row["claim_id"] in changing
            row["for_me"] = (
                row.get("required_approver_role") == role
                and row.get("status") == "proposed"
                and row.get("requested_by") != ui.session(request).username
                and not row["changing"]
                and row["claim_id"] not in under_review
                and not row.get("hold_reason")
            )
        found["rows"].sort(key=lambda row: not row["for_me"])
        chosen = next((r for r in found["rows"] if r.get("payment_id") == p), None)
        if chosen is None and found["rows"]:
            chosen = found["rows"][0]
        claim: dict[str, Any] | None = None
        if chosen is not None:
            got = ui.get(request, f"/claims/{chosen['claim_id']}")
            claim = got.body if got.ok and isinstance(got.body, dict) else {}
            chosen = {**chosen, "estimate": claim.get("estimate_amount")}
        return ui.render(request, "approvals.html", chosen=chosen, claim=claim, **found)

    @app.post("/payments/{payment_id}/approve", response_class=HTMLResponse)
    async def approve(request: Request, payment_id: str) -> HTMLResponse:
        if not await ui.csrf_ok(request):
            return ui.refused(request, "csrf", 403)
        if not UUID.match(payment_id):
            return ui.refused(request, "invalid_input", 400)
        note = await ui.field(request, "note", 500) or "checked in the web UI"
        done = ui.post(request, f"/payments/{payment_id}/approve", {"note": note})
        response = ui.render(request, "partials/approve_result.html", done=done)
        if done.ok and request.headers.get("HX-Request"):
            # Re-read both queue and decision after the handoff, keeping the same payment.
            response.headers["HX-Redirect"] = f"/approvals?p={payment_id}"
        return response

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

    # --- fraud cases ---

    def fraud_view(request: Request) -> dict[str, Any]:
        listed, ids = ui.list_claims(request)
        signals: list[dict[str, Any]] = []
        recs: dict[str, dict[str, Any]] = {}
        unread: Counter[str] = Counter()
        checked = 0
        for claim_id in ids:
            got = ui.get(request, f"/claims/{claim_id}/fraud-signals")
            if got.ok and isinstance(got.body, dict):
                checked += 1
                signals += [{"claim": claim_id, **s} for s in got.body.get("signals", [])]
            elif got.code != "fraud_check_not_found":
                unread[f"fraud signals: {got.code}"] += 1
            rec = ui.get(request, f"/claims/{claim_id}/recommendation")
            if rec.ok and isinstance(rec.body, dict):
                recs[claim_id] = rec.body
            elif rec.code != "recommendation_not_found":
                unread[f"recommendations: {rec.code}"] += 1
        flagged = sorted({s["claim"] for s in signals})
        candidates = []
        for claim_id in ids:
            codes = sorted({s["code"] for s in signals if s["claim"] == claim_id})
            known = recs.get(claim_id)
            refer = known is not None and known.get("recommendation") == "refer_to_investigation"
            if codes or refer:
                candidates.append(
                    {
                        "claim": claim_id,
                        "signals": ", ".join(codes) or "—",
                        "recommendation": known["recommendation"] if known else "not computed",
                        "reasons": reasons_text(known) if known else "—",
                    }
                )
        fast = [
            {
                "claim": c,
                "reserve": (r.get("reserve") or {}).get("amount"),
                "reasons": reasons_text(r),
            }
            for c, r in recs.items()
            if r.get("recommendation") == "fast_track"
        ]
        standard = [
            {"claim": c, "reasons": reasons_text(r)}
            for c, r in recs.items()
            if r.get("recommendation") == "standard_review" and c not in flagged
        ]
        return {
            "listed": listed,
            "ids": ids,
            "checked": checked,
            "signals": signals,
            "flagged": flagged,
            "by_code": sorted(Counter(s["code"] for s in signals).items()),
            "candidates": candidates,
            "fast": fast,
            "standard": standard,
            "unread": sorted(unread.items()),
        }

    @app.get("/fraud", response_class=HTMLResponse)
    def fraud(request: Request) -> HTMLResponse:
        if ui.token(request) is None:
            return ui.render(request, "fraud.html", listed=None)
        return ui.render(request, "fraud.html", **fraud_view(request))

    @app.post("/fraud/batch", response_class=HTMLResponse)
    async def fraud_batch(request: Request) -> HTMLResponse:
        if not await ui.csrf_ok(request):
            return ui.refused(request, "csrf", 403)
        what = await ui.field(request, "what", 20)
        if what not in ("fraud-check", "recommendation"):
            return ui.refused(request, "invalid_input", 400)
        _, ids = ui.list_claims(request)
        refused: Counter[tuple[int, str]] = Counter()
        for claim_id in ids:
            done = ui.post(request, f"/claims/{claim_id}/{what}")
            if not done.ok:
                refused[(done.status, done.code)] += 1
        batch = {"what": what, "count": len(ids), "refused": sorted(refused.items())}
        return ui.render(request, "fraud.html", batch=batch, **fraud_view(request))

    # --- security events ---

    @app.get("/security", response_class=HTMLResponse)
    def security(request: Request) -> HTMLResponse:
        if ui.token(request) is None:
            return ui.render(request, "security.html", events=None)
        events = ui.get(request, "/audit/security-events")
        return ui.render(
            request, "security.html", events=events, rows=display.audit_rows(events.body)
        )

    # --- AI monitoring ---

    @app.get("/monitoring", response_class=HTMLResponse)
    def monitoring(request: Request, hours: str = "24") -> HTMLResponse:
        if ui.token(request) is None:
            return ui.render(request, "monitoring.html", report=None, windows=WINDOWS, hours=hours)
        if hours not in WINDOWS:
            hours = "24"
        report = ui.get(request, f"/monitoring/ai?{urlencode({'hours': hours})}")
        review = ops.triage(report.body) if report.ok else {}
        return ui.render(
            request, "monitoring.html", report=report, windows=WINDOWS, hours=hours, **review
        )

    # --- claims operations (ADR-180) ---

    @app.get("/monitoring/claims", response_class=HTMLResponse)
    def claims_monitoring(request: Request, hours: str = "168") -> HTMLResponse:
        if hours not in WINDOWS:
            hours = "168"
        if ui.token(request) is None:
            return ui.render(
                request, "monitoring_claims.html", report=None, windows=WINDOWS, hours=hours
            )
        report = ui.get(request, f"/monitoring/claims?{urlencode({'hours': hours})}")
        review = ops.claims_triage(report.body) if report.ok else {}
        return ui.render(
            request,
            "monitoring_claims.html",
            report=report,
            windows=WINDOWS,
            hours=hours,
            **review,
        )

    # --- first notice by phone ---

    @app.get("/intake", response_class=HTMLResponse)
    def intake_form(request: Request) -> HTMLResponse:
        return ui.render(
            request,
            "intake.html",
            done=None,
            types=INCIDENT_TYPES,
            today=date.today().isoformat(),
        )

    @app.post("/intake", response_class=HTMLResponse)
    async def intake(request: Request) -> HTMLResponse:
        """POST /claims with the form the intake agent filled in while on the phone. The
        values go to the API only (tokenised there); the reply shows tokens."""
        if not await ui.csrf_ok(request):
            return ui.refused(request, "csrf", 403)
        f = ui.field
        form = {
            "claim_id": await f(request, "claim_id", 20),
            "policy_number": await f(request, "policy_number", 40),
            "incident_date": await f(request, "incident_date", 10),
            "reported_date": await f(request, "reported_date", 10),
            "incident_type": await f(request, "incident_type", 20),
            "location": await f(request, "location", 200),
            "description": await f(request, "description", 5000),
            "vehicle_reg": await f(request, "vehicle_reg", 20),
            "vin": await f(request, "vin", 17),
            "estimate_amount": (await f(request, "estimate_amount", 20)).replace(",", ""),
            "claimant": {
                "name": await f(request, "claimant_name", 120),
                "phone": await f(request, "claimant_phone", 20),
                "email": await f(request, "claimant_email", 120),
                "address": await f(request, "claimant_address", 300),
                "licence_number": await f(request, "claimant_licence", 30),
            },
            "payee": {
                "account_holder": await f(request, "payee_holder", 120),
                "account_number": await f(request, "payee_account", 30),
                "ifsc": await f(request, "payee_ifsc", 20),
            },
        }
        key = await ui.form_key(request)
        if key is None:
            return ui.refused(request, "idempotency_key_required", 400)
        done = ui.post(request, "/claims", form, idempotency_key=key)
        return ui.render(request, "partials/intake_result.html", done=done)
