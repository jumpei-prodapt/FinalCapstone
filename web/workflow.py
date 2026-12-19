"""Read-only navigation for My work and the claim (ADR-172). No action runs on a GET."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from fastapi import Request

from web import display, i18n
from web.api import Reply
from web.core import Ui

NEXT_BY_STATUS = {
    "pending_docs": ("Check documents", "coverage"),
    "investigation": ("Review investigation", "investigation"),
}
NEXT_BY_STEP = (
    ("Open claim to run assessment", "assessment"),
    ("Open claim to run assessment", "assessment"),
    ("Review payout", "payments"),
    ("Open payment", "payments"),
    ("See payment", "payments"),
)
# Fixed destinations only. The API supplies the states, never a link or an action.
CHECKS = (
    ("extraction", "Extract document facts", "Go to extraction", "coverage#extraction"),
    ("coverage", "Check policy coverage", "Go to coverage", "coverage#coverage-check"),
    ("damage", "Assess photo damage", "Go to photos", "coverage#sec-photos"),
    ("fraud", "Check fraud signals", "Go to fraud checks", "investigation#fraud-check"),
)
STATES = {
    "not_run": "Not run",
    "completed": "Completed",
    "stale": "Check again",
    "held": "On hold",
}


@dataclass(frozen=True)
class Check:
    name: str
    link: str
    destination: str
    state: str
    key: str

    @property
    def label(self) -> str:
        return STATES.get(self.state, "No result")


def checklist(rec: Reply | None) -> list[Check]:
    """Do not infer current results from a reserve, a document count or a successful POST."""
    stages = rec.body.get("stages", {}) if rec and rec.ok and isinstance(rec.body, dict) else {}
    return [Check(name, link, path, stages.get(key, ""), key) for key, name, link, path in CHECKS]


def read_work(ui: Ui, request: Request, claim_id: str, claim: Reply) -> dict[str, Any]:
    """One consistent view per request. Reuse its reads when rendering a tab."""
    if not claim.ok or not isinstance(claim.body, dict):
        return {}
    body = claim.body
    status = str(body.get("status", ""))
    party = "policy_number" not in body
    path = f"/claims/{claim_id}"
    pays = ui.get(request, path + "/payments")
    payments = pays.body if pays.ok and isinstance(pays.body, list) else []
    payout = display.open_payment(payments)
    history = None if party else ui.get(request, path + "/payee-changes")
    payee = display.open_payee_change(history.body) if history and history.ok else None
    rec = None if party else ui.get(request, path + "/recommendation")
    checks = checklist(rec)
    outstanding = [check for check in checks if check.state != "completed"]
    step = display.step(status, payments)
    tag, tone = display.status_tag(status)
    language = i18n.JA if ui.session(request).lang == "ja" else {}
    waits, actor = display.waiting_on(status, [payout] if payout else [], payee, language)
    words, tab = NEXT_BY_STATUS.get(status, NEXT_BY_STEP[step])
    mine = actor == ui.role(request) and not party
    username = ui.session(request).username
    anchor = ""
    approval_id = None
    if party:
        words, tab = "View shared documents", "coverage"
    elif not pays.ok or not history or not history.ok:
        waits, words, tab, mine = "Work status unavailable", "View claim", "assessment", False
        actor = "—"
    elif payee:
        words, tab = display.PAYEE_NEXT[str(payee["status"])], "payments"
        anchor = "#sec-payee"
        tag, tone = "Payee change", "warn"
        mine = mine and username not in (payee.get("requested_by"), payee.get("verified_by"))
    elif status == "investigation" or (payout and payout.get("status") == "held"):
        words, tab = NEXT_BY_STATUS["investigation"]
        if status == "investigation":
            waits, actor = display.waiting_on(status)
            mine = actor == ui.role(request)
        else:
            waits = "Review the payout hold"
            if payout and payout.get("hold_reason") == "open_fraud_signal":
                anchor = "#fraud-check"
        tag, tone = "Payout held", "warn"
    elif payout:
        if payout.get("status") == "proposed":
            words, tab = NEXT_BY_STEP[2]
            tag, tone = "Awaiting approval", "info"
            approval_id = payout.get("payment_id")
            mine = mine and username != payout.get("requested_by")
        else:
            words, tab = NEXT_BY_STEP[3]
            tag, tone = "Payout approved", "ok"
    elif step == 4:
        waits, actor, mine = "Payment complete" if status != "closed" else "Closed", "—", False
        tag, tone = display.status_tag(status if status in display.SETTLED else "paid")
    elif status in ("received", "in_review") and rec and rec.ok:
        # A calculation does not change claim.status. The stepper describes the work.
        step, tag = 1, "In assessment"
        words = "Review assessment"
        if rec.body.get("recommendation") == "refer_to_investigation":
            waits, words, tab = "Review the referral", "Review investigation", "investigation"
            anchor = "#fraud-check"
        elif outstanding:
            waits, words = "Review outstanding checks", "Open claim to run assessment"
        elif not rec.body.get("reserve"):
            waits = "Review the missing reserve"
        elif rec.body.get("recommendation") == "fast_track":
            waits, words, tab = "Review the payout amount", "Prepare payout", "payments"
        else:
            waits = "Review the reasons before proposing a payout"
    elif status in ("received", "in_review"):
        if rec and rec.code == "recommendation_not_found":
            waits = "Review documents and run the checks"
        else:
            waits, words, mine = "Work status unavailable", "View claim", False

    href = f"/approvals?p={approval_id}" if approval_id else f"{path}?tab={tab}{anchor}"
    return {
        "c": body,
        "party": party,
        "pays": pays,
        "history": history,
        "rec": rec,
        "checks": checks,
        "outstanding": outstanding,
        "payout": payout,
        "show_proposal": (
            not payout
            and not payee
            and status in ("received", "in_review", "pending_docs")
            and step != 4
            and pays.ok
            and history is not None
            and history.ok
        ),
        "payee_open": payee,
        "step": step,
        "tag": tag,
        "tone": tone,
        "waits": waits,
        "next_actor": actor,
        "mine": mine,
        "next_words": words,
        "next_tab": tab,
        "next_href": href,
        "direct": bool(approval_id or anchor),
    }
