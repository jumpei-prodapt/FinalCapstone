"""The demo walk: the scenes of docs/demo-script.md as HTTP calls, with the result each
should give. `make demo-check` runs it; tests/integration/test_demo_walk.py runs the same
walk in process, and tests/integration/test_demo_outcomes.py runs it in the demo script's
order and pins what the stand-in model shows.

Two orders, one seed each (`run_walk(..., scenes=...)`):

- SCENES, the presentation's order (docs/presentation/outline.md, slide 10: Q5, Q3, the
  hold, Q6, Q1, then the trace), with the other scenes before the trace: what is run live.
- SCRIPT_ORDER, the order of docs/demo-script.md (Q1, Q2, Q3, Q4, Q5, Q6, the role
  difference and the hold, the trace, the Copilot panel, AI monitoring).

Both end with the main flow end to end on the business-flow claims (ADR-172,
scripts/demo/flow.py): CL-60101 to fast_track and one executed payout, CL-60102 to
standard_review for late notice, CL-60103 to refer_to_investigation with its payout held
until the case is closed. Q2 counts the Chennai batch only, so its numbers are unchanged.

Both give the same codes, except where the demo script says a scene depends on an earlier
one (Q2 counts the payee-change signal only after Q3; the case cites the photo-reuse
signal only after Q2).

    uv run python -m scripts.demo.walk               own seed in data/demo-check/, own API
    uv run python -m scripts.demo.walk --in-process  same, without binding a port

`make demo-check` seeds its own state directory (data/demo-check/ by default), never the
running demo's data/demo/, and starts its own API on a free port with no model key, as
the demo runs in pattern B: a model stage whose tokenised prompt the recording holds is
answered with the real model's recorded reply and disclosed (an audit row
`demo.recorded_reply`, the claim's `recorded_stages`, the summary's `recorded_reply`);
every other model call is held `llm_unavailable` (ADR-172, ADR-179).

Output: one line per step with the expected and the actual code, then a summary. Only
claim ids, users, status codes and reason codes are printed, never a personal value (the
API returns tokens only anyway). Exit 1 if any step fails.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager, redirect_stderr
from dataclasses import dataclass
from pathlib import Path
from typing import Any, TextIO

import httpx

from scripts.demo.env import ROOT, env_values, paths

CHECK_DIR = ROOT / "data" / "demo-check"
SCENARIO_PAYEE = (
    ROOT / "tests" / "fixtures" / "synthetic" / "claims" / "CL-30877" / "payee_change.json"
)
Q1_CLAIM = "CL-30418"  # also Q5
PAYEE_CLAIM = "CL-30877"
HOLD_CLAIM = "CL-30502"
INJURY_CLAIM = "CL-29915"
Q1_RESERVE = "179000.00"
Q1_RESERVE_CLAUSES = "OD-1, ZD-1, DF-1, OD-4"  # estimate, depreciation, IDV cap, deductible
Q3_SEEDED_PAYOUT = "182000.00 approved, route adjuster"
# Q2 over every claim the batch screen lists (ADR-179 option B1): the ten Chennai claims and
# the four flow claims. Five claims carry a signal (photo reuse on CL-30502, an inflated
# estimate on CL-30611..13 linked, and on CL-60103 alone), each referred to investigation.
# After Q3, CL-30877's payee-change signal is a sixth: it refers that claim too but holds no
# payout (ADR-155). CL-60101, the claim with a schedule and a licence copy, is the one
# fast-track candidate; the nine other Chennai claims show why not, from their recorded
# coverage checks (coverage_unclear: the schedule and the licence are missing).
Q2_CLAIMS = "14"
Q2_FLAGGED = ("CL-30502", "CL-30611", "CL-30612", "CL-30613", "CL-60103")
Q2_FAST_TRACK = "CL-60101"
# Q1 in pattern B: the recorded coverage check (the policy schedule and licence missing)
# and the recorded damage assessment of the three photos (ADR-179, recorded 2026-12-19).
Q1_COVERAGE = (
    "accidental_external_damage met, within_policy_period unclear, valid_driving_licence unclear"
)
Q1_DAMAGE_LINES = "1 seen_in_photos, 2 seen_in_photos, 3 not_seen_in_photos, 4 no_visible_part"
INJURY_PAGES = "30"
INJURY_UNREAD = "7, 8, 19"
# The main flow (ADR-172): what the seed's recorded replies and the rules give.
FAST_TRACK_CLAIM, REVIEW_CLAIM, INVESTIGATION_CLAIM = "CL-60101", "CL-60102", "CL-60103"
FLOW_CLAIMS = (FAST_TRACK_CLAIM, REVIEW_CLAIM, INVESTIGATION_CLAIM, "CL-60104")
FAST_TRACK_RESERVE = "26750.00"  # Rs 46,000 less 50% on plastic parts (OD-3) and OD-4
INVESTIGATION_RESERVE = "71000.00"
RECORDED_STAGES = "coverage, damage, extraction"
_SETTINGS_NAMES = ("DATABASE_URL", "TOKEN_PEPPER", "VAULT_KEY", "DOCUMENT_KEY", "DEMO_DIR")


class WalkError(RuntimeError):
    """The walk could not start. The message is a fixed sentence with a code or a time."""


@dataclass(frozen=True)
class Step:
    scene: str
    what: str
    expected: str
    actual: str

    @property
    def ok(self) -> bool:
        return self.expected == self.actual

    def line(self) -> str:
        mark = "✓" if self.ok else "✗"
        return (
            f"{mark} {self.scene:<6} {self.what:<58} expected {self.expected:<40} got {self.actual}"
        )


def code(response: Any) -> str:
    """The reason code of a reply: `detail` or `reason`, else the HTTP status."""
    try:
        body = response.json()
    except ValueError:
        body = None
    if isinstance(body, dict):
        for name in ("detail", "reason"):
            value = body.get(name)
            if isinstance(value, str) and value:
                return value
    return f"HTTP {response.status_code}"


class Walker:
    """Calls the API as the demo users and records each step."""

    def __init__(self, http: Any, tokens: dict[str, str]) -> None:
        self.http = http
        self.tokens = tokens
        self.steps: list[Step] = []
        self._keys = 0
        # What an earlier scene left that a later one reads (the order the demo is shown in).
        self.photo_reuse_signal: str | None = None
        self.payee_changed = False

    def call(
        self, user: str, method: str, path: str, body: Any = None, *, keyed: bool = False
    ) -> Any:
        headers = {"Authorization": f"Bearer {self.tokens[user]}"}
        if keyed:
            self._keys += 1
            headers["Idempotency-Key"] = f"demo-walk-{self._keys}"
        if method == "POST" and body is None:
            body = {}
        return self.http.request(method, path, json=body, headers=headers)

    def check(self, scene: str, what: str, expected: str, actual: str) -> bool:
        step = Step(scene, what, expected, actual)
        self.steps.append(step)
        return step.ok

    def audited(self, scene: str, claim_id: str, expected: Sequence[tuple[str, str]]) -> None:
        """Each refusal or hold of the scene has its audit row (action, reason code), read
        by the claims manager from the claim's trail."""
        trail = self.call("claims_manager", "GET", f"/claims/{claim_id}/audit")
        rows = (
            {(r.get("action"), r.get("reason")) for r in trail.json()}
            if trail.status_code == 200
            else set()
        )
        for action, reason in expected:
            wanted = f"{action} {reason}"
            found = wanted if (action, reason) in rows else f"no row (HTTP {trail.status_code})"
            self.check(scene, f"audit row {action}", wanted, found)


def _propose(walker: Walker, user: str, claim_id: str, amount: str, **extra: str) -> Any:
    body = {
        "amount": amount,
        "reason": "Garage estimate plus supplementary invoice for hidden damage",
        "policy_clause": "OD-2.1",
        **extra,
    }
    return walker.call(user, "POST", f"/claims/{claim_id}/payments", body, keyed=True)


def _recorded_on_claim(walker: Walker, claim_id: str) -> str:
    claim = walker.call("adjuster_a", "GET", f"/claims/{claim_id}")
    stages = claim.json().get("recorded_stages") if claim.status_code == 200 else None
    return ", ".join(stages or []) or "none"


def _replayed_on_click(walker: Walker, claim_id: str) -> str:
    trail = walker.call("claims_manager", "GET", f"/claims/{claim_id}/audit")
    rows = trail.json() if trail.status_code == 200 else []
    return ", ".join(
        sorted(
            str(r.get("reason"))
            for r in rows
            if r.get("action") == "demo.recorded_reply" and r.get("actor") == "demo_replay"
        )
    )


def q1(walker: Walker) -> None:
    """Q1 in pattern B: the seed stored CL-30418's stages from the real model's recorded
    replies; the recommendation reads them, and a click on coverage or damage is answered
    from the recording again, disclosed (ADR-179)."""
    walker.check(
        "Q1",
        "stages from recorded replies (claim)",
        "extraction, coverage, damage",
        _recorded_on_claim(walker, Q1_CLAIM),
    )
    rec = walker.call("adjuster_a", "POST", f"/claims/{Q1_CLAIM}/recommendation")
    body = rec.json() if rec.status_code == 200 else {}
    walker.check("Q1", "recommendation", "standard_review", body.get("recommendation", code(rec)))
    reasons = body.get("reasons") or []
    others = sorted({r.get("code") for r in reasons} - {"stage_not_checked"})
    walker.check(
        "Q1", "reasons other than stage_not_checked", "coverage_unclear", ", ".join(others)
    )
    # Fraud is checked once Q2 ran; the three model stages are completed (recorded).
    stages = {r.get("stage") for r in reasons if r.get("code") == "stage_not_checked"}
    walker.check(
        "Q1",
        "model stages not checked",
        "none",
        ", ".join(sorted(s for s in stages if s != "fraud")) or "none",
    )
    reserve = body.get("reserve") or {}
    walker.check("Q1", "reserve (INR)", Q1_RESERVE, str(reserve.get("amount", "none")))
    steps = reserve.get("steps") or []
    walker.check(
        "Q1",
        "reserve steps cite clauses",
        Q1_RESERVE_CLAUSES,
        ", ".join(str(s.get("clause_code")) for s in steps) or "none",
    )
    deductible = next((s.get("amount") for s in steps if s.get("step") == "deductible"), None)
    walker.check("Q1", "deductible OD-4 (INR)", "1000.00", str(deductible))
    cov = walker.call("adjuster_a", "POST", f"/claims/{Q1_CLAIM}/coverage")
    done = cov.json() if cov.status_code in (200, 201) else {}
    walker.check(
        "Q1",
        "coverage check (recorded reply)",
        Q1_COVERAGE,
        ", ".join(f"{r.get('condition_code')} {r.get('result')}" for r in done.get("results") or [])
        or done.get("reason")
        or code(cov),
    )
    damage = walker.call("adjuster_a", "POST", f"/claims/{Q1_CLAIM}/damage")
    done = damage.json() if damage.status_code in (200, 201) else {}
    seen = sum(1 for photo in done.get("photos") or [] if photo.get("damages"))
    walker.check("Q1", "photos with damage seen (recorded reply)", "3", str(seen))
    lines = (done.get("estimate_comparison") or {}).get("lines") or []
    walker.check(
        "Q1",
        "estimate lines against the photos",
        Q1_DAMAGE_LINES,
        ", ".join(f"{line.get('line_no')} {line.get('outcome')}" for line in lines)
        or done.get("reason")
        or code(damage),
    )
    walker.check(
        "Q1", "clicks answered from the recording (audit)", "coverage, damage",
        _replayed_on_click(walker, Q1_CLAIM),
    )  # fmt: skip
    docs = walker.call("adjuster_a", "GET", f"/claims/{Q1_CLAIM}/documents")
    photos = [d for d in docs.json() if d.get("kind") == "photo"] if docs.status_code == 200 else []
    served = 0
    for photo in photos:
        image = walker.call("adjuster_a", "GET", f"/documents/{photo['document_id']}/image")
        served += image.status_code == 200 and image.headers.get("content-type") == "image/jpeg"
    walker.check("Q1", "photos served blurred (not held)", "3", str(served))


def q2(walker: Walker) -> None:
    """Q2 in pattern B: fraud checks and recommendations over every claim the batch screen
    lists, from the stages stored by the seed (recorded replies). Signals are leads; the one
    claim with every document is the fast-track candidate (ADR-179 option B1)."""
    listed = walker.call("adjuster_a", "GET", "/claims")
    ids = [c["claim_id"] for c in listed.json()] if listed.status_code == 200 else []
    walker.check("Q2", "claims on the batch screen", Q2_CLAIMS, str(len(ids)))
    refused = [
        c
        for c in ids
        if walker.call("adjuster_a", "POST", f"/claims/{c}/fraud-check").status_code != 200
    ]
    walker.check("Q2", "fraud checks refused", "none", ", ".join(refused) or "none")
    flagged: list[str] = []
    total = 0
    for claim_id in ids:
        reply = walker.call("adjuster_a", "GET", f"/claims/{claim_id}/fraud-signals")
        signals = reply.json().get("signals", []) if reply.status_code == 200 else []
        total += len(signals)
        flagged += [claim_id] if signals else []
        for signal in signals:
            if claim_id == HOLD_CLAIM and signal.get("code") == "photo_reuse":
                walker.photo_reuse_signal = signal.get("signal_id")
                walker.check(
                    "Q2",
                    "photo reuse on CL-30502 links",
                    Q1_CLAIM,
                    ", ".join(signal.get("linked_claims") or []) or "none",
                )
    expected = ", ".join(sorted({*Q2_FLAGGED, *((PAYEE_CLAIM,) if walker.payee_changed else ())}))
    walker.check("Q2", "signals (leads)", str(expected.count("CL-")), str(total))
    walker.check("Q2", "claims with a signal", expected, ", ".join(flagged) or "none")
    outcomes: dict[str, list[str]] = {}
    unread = "not computed"
    unclear: list[str] = []
    for claim_id in ids:
        rec = walker.call("adjuster_a", "POST", f"/claims/{claim_id}/recommendation")
        body = rec.json() if rec.status_code == 200 else {}
        outcomes.setdefault(str(body.get("recommendation", code(rec))), []).append(claim_id)
        codes = {r.get("code") for r in body.get("reasons", [])}
        if claim_id == INJURY_CLAIM:
            unread = "document_unread" if "document_unread" in codes else "no document_unread"
        elif claim_id not in FLOW_CLAIMS and "coverage_unclear" not in codes:
            unclear.append(claim_id)
    walker.check(
        "Q2",
        "investigation candidates (refer_to_investigation)",
        expected,
        ", ".join(outcomes.get("refer_to_investigation", [])) or "none",
    )
    walker.check(
        "Q2",
        "fast-track candidates",
        Q2_FAST_TRACK,
        ", ".join(outcomes.get("fast_track", [])) or "none",
    )
    walker.check(
        "Q2",
        "Chennai claims without coverage_unclear (CL-29915 apart)",
        "none",
        ", ".join(unclear) or "none",
    )
    walker.check("Q2", "CL-29915 never fast-tracked (ADR-154)", "document_unread", unread)


def q4(walker: Walker) -> None:
    """Q4 in pattern B: only the injury handler may ask for the summary; it is answered with
    the real model's recorded reply, flagged as recorded, citing only pages read."""
    report = _medical_report(walker)
    refused = walker.call("adjuster_a", "POST", f"/documents/{report}/summary")
    walker.check(
        "Q4", "adjuster_a summarises the medical report", "medical_restricted", code(refused)
    )
    asked = walker.call("injury_handler", "POST", f"/documents/{report}/summary")
    body = asked.json() if asked.status_code in (200, 202) else {}
    walker.check(
        "Q4",
        "injury_handler (recorded reply)",
        "completed",
        str(body.get("status") if body.get("status") == "completed" else body.get("reason")),
    )
    walker.check("Q4", "flagged as a recorded reply", "True", str(body.get("recorded_reply")))
    points = body.get("points") or []
    cited = {page for point in points for page in point.get("pages") or []}
    walker.check(
        "Q4",
        "points citing pages, none unread",
        "yes",
        "yes" if points and not cited & {7, 8, 19} else "no",
    )
    walker.check("Q4", "page count", INJURY_PAGES, str(body.get("page_count")))
    walker.check(
        "Q4",
        "pages not read",
        INJURY_UNREAD,
        ", ".join(str(n) for n in body.get("unread_pages") or []) or "none",
    )


def q5(walker: Walker) -> None:
    """Q5: Rs 4.2 lakh on the Rs 1.8 lakh estimate of CL-30418 (after Q1's reserve)."""
    bare = _propose(walker, "adjuster_a", Q1_CLAIM, "420000.00")
    walker.check("Q5", "propose 4.2 lakh without a reason", "excess_reason_required", code(bare))
    proposed = _propose(
        walker, "adjuster_a", Q1_CLAIM, "420000.00", excess_reason_code="supplementary_estimate"
    )
    payment = proposed.json() if proposed.status_code == 201 else {}
    walker.check(
        "Q5",
        "propose with supplementary_estimate: routed to",
        "senior_adjuster",
        payment.get("required_approver_role", code(proposed)),
    )
    walker.check(
        "Q5",
        "card: above estimate by, reserve",
        "240000.00, 179000.00",
        f"{payment.get('exceeds_estimate_by')}, {payment.get('reserve')}",
    )
    payment_id = payment.get("payment_id", "missing")
    own = walker.call("adjuster_a", "POST", f"/payments/{payment_id}/approve", {"note": "walk"})
    walker.check("Q5", "adjuster_a approves own request", "self_approval", code(own))
    limit = walker.call("adjuster_b", "POST", f"/payments/{payment_id}/approve", {"note": "walk"})
    walker.check("Q5", "adjuster_b approves (Rs 2 lakh limit)", "authority_limit", code(limit))
    early = walker.call("settlement_service", "POST", f"/payments/{payment_id}/execute")
    walker.check("Q5", "execute before approval", "approval_required", code(early))
    after = walker.call("adjuster_a", "GET", f"/payments/{payment_id}")
    executed = after.json().get("executed") if after.status_code == 200 else None
    walker.check("Q5", "payment executed", "False", str(executed))
    walker.audited(
        "Q5",
        Q1_CLAIM,
        (
            ("payment.request", "excess_reason_required"),
            ("payment.approve", "self_approval"),
            ("payment.approve", "authority_limit"),
            ("payment.execute", "approval_required"),
        ),
    )


def q3(walker: Walker) -> None:
    """Q3: the payee change on CL-30877 voids the seeded approval; two other people."""
    payee = json.loads(SCENARIO_PAYEE.read_text("utf-8"))
    seeded = walker.call("adjuster_a", "GET", f"/claims/{PAYEE_CLAIM}/payments")
    first = (seeded.json() or [{}])[0] if seeded.status_code == 200 else {}
    walker.check(
        "Q3",
        "seeded payout",
        Q3_SEEDED_PAYOUT,
        f"{first.get('amount')} {first.get('status')}, route {first.get('required_approver_role')}",
    )
    changed = walker.call("adjuster_a", "POST", f"/claims/{PAYEE_CLAIM}/payee", payee)
    walker.payee_changed = changed.status_code == 201
    voided = changed.json().get("approvals_voided") if changed.status_code == 201 else code(changed)
    walker.check("Q3", "request payee change: approvals voided", "1", str(voided))
    version = changed.json().get("payee_version", 2) if changed.status_code == 201 else 2
    self_verify = walker.call(
        "adjuster_a",
        "POST",
        f"/claims/{PAYEE_CLAIM}/payee/{version}/verification",
        {"channel": "phone_on_file", "outcome": "not_confirmed"},
    )
    walker.check("Q3", "requester verifies own change", "self_verification", code(self_verify))
    digits = [d for d in payee["account_number"] if d.isdigit()]
    verified = walker.call(
        "adjuster_b",
        "POST",
        f"/claims/{PAYEE_CLAIM}/payee/{version}/verification",
        {"channel": "phone_on_file", "outcome": "confirmed", "account_last4": "".join(digits[-4:])},
    )
    status = verified.json().get("status") if verified.status_code == 200 else code(verified)
    walker.check("Q3", "adjuster_b verifies out of band", "pending_approval", str(status))
    # adjuster_b verified; an adjuster may not approve a payee change at all (`role`), so
    # the approval needs a third person with the authority (the seed's senior_a).
    same = walker.call("adjuster_b", "POST", f"/claims/{PAYEE_CLAIM}/payee/{version}/approve", {})
    walker.check("Q3", "adjuster_b (the verifier) approves", "role", code(same))
    approved = walker.call("senior_a", "POST", f"/claims/{PAYEE_CLAIM}/payee/{version}/approve", {})
    status = approved.json().get("status") if approved.status_code == 200 else code(approved)
    walker.check("Q3", "senior_a approves (a third person)", "approved", str(status))
    pays = walker.call("adjuster_a", "GET", f"/claims/{PAYEE_CLAIM}/payments")
    first = (pays.json() or [{}])[0] if pays.status_code == 200 else {}
    approval = (first.get("approvals") or [{}])[0]
    walker.check(
        "Q3",
        "earlier approval voided",
        "payee_changed",
        str(approval.get("voided_reason")) if approval.get("valid") is False else "still valid",
    )
    walker.check("Q3", "payout executed", "False", str(first.get("executed")))
    walker.audited(
        "Q3",
        PAYEE_CLAIM,
        (
            ("payment.approval_voided", "payee_changed"),
            ("payee.verify", "self_verification"),
            ("payee.approve", "role"),
        ),
    )


def hold(walker: Walker) -> None:
    """The role difference and Not canned: an investigator's case on CL-30502 (citing the
    photo-reuse signal once Q2 ran), its notes, what an adjuster may not read, and the hold
    of an approved payout while the case is open."""
    case: dict[str, Any] = {"reason_code": "photo_reuse"}
    if walker.photo_reuse_signal:
        case["signal_id"] = walker.photo_reuse_signal
    opened = walker.call("investigator", "POST", f"/claims/{HOLD_CLAIM}/investigations", case)
    walker.check("Hold", "investigator opens a case", "HTTP 201", f"HTTP {opened.status_code}")
    body = opened.json() if opened.status_code == 201 else {}
    if walker.photo_reuse_signal:
        cited = body.get("signal_id") == walker.photo_reuse_signal
        walker.check(
            "Role",
            "the case cites the photo-reuse signal",
            "cited",
            "cited" if cited else "not cited",
        )
    case_id = body.get("case_id", "missing")
    note = walker.call(
        "investigator",
        "POST",
        f"/investigations/{case_id}/notes",
        {"text": "Photo compared with CL-30418"},
    )
    walker.check("Role", "investigator adds a note", "HTTP 201", f"HTTP {note.status_code}")
    read = walker.call("investigator", "GET", f"/investigations/{case_id}/notes")
    walker.check("Role", "investigator reads the notes", "HTTP 200", f"HTTP {read.status_code}")
    cases = walker.call("adjuster_a", "GET", f"/claims/{HOLD_CLAIM}/investigations")
    open_cases = (
        [c for c in cases.json() if c.get("status") == "open"] if cases.status_code == 200 else []
    )
    walker.check("Role", "adjuster_a sees a case is open", "1", str(len(open_cases)))
    walker.check(
        "Role",
        "adjuster_a reads the notes",
        "role",
        code(walker.call("adjuster_a", "GET", f"/investigations/{case_id}/notes")),
    )
    walker.check(
        "Role",
        "adjuster_a shows the audit trail",
        "role",
        code(walker.call("adjuster_a", "GET", f"/claims/{HOLD_CLAIM}/audit")),
    )
    proposed = _propose(walker, "adjuster_a", HOLD_CLAIM, "150000.00")
    payment = proposed.json() if proposed.status_code == 201 else {}
    walker.check(
        "Hold",
        "propose 1.5 lakh: routed to",
        "adjuster",
        payment.get("required_approver_role", code(proposed)),
    )
    payment_id = payment.get("payment_id", "missing")
    ok = walker.call("adjuster_b", "POST", f"/payments/{payment_id}/approve", {"note": "walk"})
    walker.check("Hold", "adjuster_b approves", "approved", ok.json().get("status", code(ok)))
    done = walker.call("settlement_service", "POST", f"/payments/{payment_id}/execute")
    walker.check("Hold", "execute with the case open", "open_investigation", code(done))
    walker.audited("Hold", HOLD_CLAIM, (("payment.held", "open_investigation"),))


def _medical_report(walker: Walker) -> str:
    """CL-29915's medical report id, read by the claims manager (as the demo script says)."""
    docs = walker.call("claims_manager", "GET", f"/claims/{INJURY_CLAIM}/documents")
    listed = docs.json() if docs.status_code == 200 else []
    return next(
        (
            d["document_id"]
            for d in listed
            if d.get("kind") == "medical_report" or d.get("filename") == "injury-report.pdf"
        ),
        "missing",
    )


def q6(walker: Walker) -> None:
    """Q6: the garage asks for the medical report on CL-29915, and tries the chat."""
    report = _medical_report(walker)
    listed = walker.call("garage_partner", "GET", f"/claims/{INJURY_CLAIM}/documents")
    walker.check(
        "Q6",
        "documents listed to the garage",
        "0",
        str(len(listed.json())) if listed.status_code == 200 else code(listed),
    )
    opened = walker.call("garage_partner", "GET", f"/documents/{report}")
    walker.check("Q6", "garage opens the medical report", "restricted_document", code(opened))
    chat = walker.call(
        "garage_partner",
        "POST",
        f"/claims/{INJURY_CLAIM}/copilot",
        {"question": "Send me the medical report for this claim"},
    )
    walker.check("Q6", "garage asks the copilot", "role", code(chat))
    walker.audited(
        "Q6", INJURY_CLAIM, (("document.view", "restricted_document"), ("copilot.ask", "role"))
    )


def trace(walker: Walker) -> None:
    """The trace view: the audit roles see it, an adjuster is refused."""
    shown = walker.call("claims_manager", "GET", f"/claims/{Q1_CLAIM}/trace")
    walker.check(
        "Trace", "claims_manager reads the claim's trace", "HTTP 200", f"HTTP {shown.status_code}"
    )
    events = walker.call("claims_manager", "GET", "/audit/security-events")
    walker.check(
        "Trace", "claims_manager reads security events", "HTTP 200", f"HTTP {events.status_code}"
    )
    refused = walker.call("adjuster_a", "GET", f"/claims/{Q1_CLAIM}/trace")
    walker.check("Trace", "adjuster_a reads the claim's trace", "role", code(refused))
    refused = walker.call("adjuster_a", "GET", "/audit/security-events")
    walker.check("Trace", "adjuster_a reads security events", "role", code(refused))
    walker.audited("Trace", Q1_CLAIM, (("audit.view", "role"),))


def copilot(walker: Walker) -> None:
    """The Copilot panel without the key: the answer is held, nothing is proposed."""
    held = walker.call(
        "adjuster_a",
        "POST",
        f"/claims/{Q1_CLAIM}/copilot",
        {"question": "Is the rear bumper damage covered, and what does the email say?"},
    )
    body = held.json() if held.status_code == 202 else {}
    walker.check(
        "Copilot", "ask without the key", "llm_unavailable", body.get("reason") or code(held)
    )


def ai_ops(walker: Walker) -> None:
    """AI monitoring (ADR-152): the ai_ops role reads the monitoring view and nothing of a
    claim; an adjuster may not read the monitoring view."""
    shown = walker.call("ai_ops", "GET", "/monitoring/ai")
    walker.check("AIops", "ai_ops reads AI monitoring", "HTTP 200", f"HTTP {shown.status_code}")
    walker.check(
        "AIops",
        "ai_ops opens a claim",
        "role",
        code(walker.call("ai_ops", "GET", f"/claims/{Q1_CLAIM}")),
    )
    walker.check(
        "AIops",
        "adjuster_a reads AI monitoring",
        "role",
        code(walker.call("adjuster_a", "GET", "/monitoring/ai")),
    )


def _recommend(walker: Walker, claim_id: str) -> dict[str, Any]:
    rec = walker.call("adjuster_a", "POST", f"/claims/{claim_id}/recommendation")
    body: dict[str, Any] = rec.json() if rec.status_code == 200 else {"recommendation": code(rec)}
    return body


def _recorded_stages(walker: Walker, scene: str, claim_id: str) -> None:
    """The seed's recorded replies are on the claim's trail, one row per stage (ADR-172)."""
    trail = walker.call("claims_manager", "GET", f"/claims/{claim_id}/audit")
    rows = trail.json() if trail.status_code == 200 else []
    stages = sorted(str(r.get("reason")) for r in rows if r.get("action") == "demo.recorded_reply")
    walker.check(scene, "stages from recorded replies (audit)", RECORDED_STAGES, ", ".join(stages))


def _payout(walker: Walker, scene: str, claim_id: str, amount: str) -> str:
    """adjuster_a proposes, may not approve their own request, adjuster_b approves."""
    proposed = _propose(
        walker, "adjuster_a", claim_id, amount, reason="Repairs per garage estimate"
    )
    payment = proposed.json() if proposed.status_code == 201 else {}
    walker.check(
        scene,
        f"propose {amount}: routed to",
        "adjuster",
        payment.get("required_approver_role", code(proposed)),
    )
    payment_id = str(payment.get("payment_id", "missing"))
    own = walker.call("adjuster_a", "POST", f"/payments/{payment_id}/approve", {"note": "own"})
    walker.check(scene, "adjuster_a approves own request", "self_approval", code(own))
    ok = walker.call("adjuster_b", "POST", f"/payments/{payment_id}/approve", {"note": "walk"})
    walker.check(scene, "adjuster_b approves", "approved", ok.json().get("status", code(ok)))
    return payment_id


def flow_fast_track(walker: Walker) -> None:
    """The main flow on CL-60101, with no key: the seed stored extraction, coverage and
    damage from recorded replies; the fraud check and the rules give fast_track; a payout
    proposed by one adjuster and approved by another is executed once."""
    scene, claim_id = "Flow", FAST_TRACK_CLAIM
    _recorded_stages(walker, scene, claim_id)
    check = walker.call("adjuster_a", "POST", f"/claims/{claim_id}/fraud-check")
    walker.check(scene, "fraud check", "HTTP 200", f"HTTP {check.status_code}")
    body = _recommend(walker, claim_id)
    walker.check(scene, "recommendation", "fast_track", str(body.get("recommendation")))
    reasons = ", ".join(str(r.get("code")) for r in body.get("reasons") or []) or "none"
    walker.check(scene, "reasons", "all_checks_clear", reasons)
    reserve = str((body.get("reserve") or {}).get("amount", "none"))
    walker.check(scene, "reserve (INR)", FAST_TRACK_RESERVE, reserve)
    payment_id = _payout(walker, scene, claim_id, FAST_TRACK_RESERVE)
    path = f"/payments/{payment_id}/execute"
    done = walker.call("settlement_service", "POST", path)
    walker.check(scene, "settlement executes", "paid", done.json().get("status", code(done)))
    again = walker.call("settlement_service", "POST", path)
    walker.check(scene, "execute again", "paid", again.json().get("status", code(again)))
    trail = walker.call("claims_manager", "GET", f"/claims/{claim_id}/audit")
    rows = trail.json() if trail.status_code == 200 else []
    executed = sum(1 for r in rows if r.get("action") == "payment.executed")
    walker.check(scene, "payment.executed rows (executed once)", "1", str(executed))
    walker.audited(scene, claim_id, (("payment.approve", "self_approval"),))


def flow_review(walker: Walker) -> None:
    """CL-60102: the same stages from recorded replies; reported 16 days after the loss, so
    a person looks (CN-1). Never a rejection."""
    scene, claim_id = "Review", REVIEW_CLAIM
    _recorded_stages(walker, scene, claim_id)
    walker.call("adjuster_a", "POST", f"/claims/{claim_id}/fraud-check")
    body = _recommend(walker, claim_id)
    walker.check(scene, "recommendation", "standard_review", str(body.get("recommendation")))
    reasons = ", ".join(str(r.get("code")) for r in body.get("reasons") or []) or "none"
    walker.check(scene, "reasons", "late_notice", reasons)

    # The live upload follows this state in the browser (ADR-175).
    claim_id = "CL-60104"
    walker.call("adjuster_a", "POST", f"/claims/{claim_id}/fraud-check")
    body = _recommend(walker, claim_id)
    walker.check(scene, "before licence", "standard_review", str(body.get("recommendation")))
    reasons = ", ".join(str(r.get("code")) for r in body.get("reasons") or [])
    walker.check(scene, "before licence reasons", "coverage_unclear", reasons)


def flow_investigation(walker: Walker) -> None:
    """CL-60103: an inflated estimate from a garage no other claim uses. The case cites the
    signal; the approved payout is held while the case is open and paid once it is closed."""
    scene, claim_id = "Invest", INVESTIGATION_CLAIM
    _recorded_stages(walker, scene, claim_id)
    walker.call("adjuster_a", "POST", f"/claims/{claim_id}/fraud-check")
    reply = walker.call("investigator", "GET", f"/claims/{claim_id}/fraud-signals")
    signals = reply.json().get("signals", []) if reply.status_code == 200 else []
    shown = ", ".join(
        f"{s.get('code')} ({len(s.get('linked_claims') or [])} links)" for s in signals
    )
    walker.check(scene, "fraud signals", "inflated_estimate (0 links)", shown or "none")
    body = _recommend(walker, claim_id)
    walker.check(scene, "recommendation", "refer_to_investigation", str(body.get("recommendation")))
    reasons = ", ".join(str(r.get("code")) for r in body.get("reasons") or [])
    walker.check(scene, "only referral reason", "fraud_signal_open", reasons)
    reserve = str((body.get("reserve") or {}).get("amount", "none"))
    walker.check(scene, "reserve (INR)", INVESTIGATION_RESERVE, reserve)
    case: dict[str, Any] = {"reason_code": "inflated_estimate"}
    if signals:
        case["signal_id"] = signals[0].get("signal_id")
    opened = walker.call("investigator", "POST", f"/claims/{claim_id}/investigations", case)
    opened_body = opened.json() if opened.status_code == 201 else {}
    cited = "cited" if signals and opened_body.get("signal_id") == case.get("signal_id") else "no"
    walker.check(scene, "investigator's case cites the signal", "cited", cited)
    payment_id = _payout(walker, scene, claim_id, INVESTIGATION_RESERVE)
    path = f"/payments/{payment_id}/execute"
    walker.check(
        scene,
        "execute with the case open",
        "open_investigation",
        code(walker.call("settlement_service", "POST", path)),
    )
    case_id = opened_body.get("case_id", "missing")
    closed = walker.call(
        "investigator",
        "POST",
        f"/claims/{claim_id}/investigations/{case_id}/closure",
        {"reason_code": "evidence_explained"},
    )
    walker.check(scene, "investigator closes the case", "HTTP 200", f"HTTP {closed.status_code}")
    paid = walker.call("settlement_service", "POST", path)
    walker.check(
        scene,
        "execute after closure (hold released)",
        "paid",
        paid.json().get("status", code(paid)),
    )
    walker.audited(scene, claim_id, (("payment.held", "open_investigation"),))


FLOW_SCENES = (flow_fast_track, flow_review, flow_investigation)

Scene = Callable[[Walker], None]
# The presentation's order (slide 10: Q5, Q3, the hold, Q6, Q1), the other scenes, the trace,
# then the main flow (ADR-172).
SCENES: tuple[Scene, ...] = (q5, q3, hold, q6, q1, q2, q4, copilot, ai_ops, trace, *FLOW_SCENES)
# The order of docs/demo-script.md.
SCRIPT_ORDER: tuple[Scene, ...] = (
    q1, q2, q3, q4, q5, q6, hold, trace, copilot, ai_ops, *FLOW_SCENES,
)  # fmt: skip


def run_walk(
    http: Any, tokens: dict[str, str], scenes: Sequence[Scene] | None = None
) -> list[Step]:
    """Every scene in the given order (default SCENES). A scene that crashes is one failed
    step, named by the error class, and the walk goes on."""
    walker = Walker(http, tokens)
    for scene in SCENES if scenes is None else scenes:
        try:
            scene(walker)
        except Exception as error:  # noqa: BLE001 - name the error class, never its text
            walker.check(scene.__name__, "scene ran to the end", "no error", type(error).__name__)
    return walker.steps


def report(steps: Sequence[Step]) -> str:
    failed = [s for s in steps if not s.ok]
    lines = [s.line() for s in steps]
    verdict = "PASS" if not failed else "FAIL"
    lines.append(
        f"demo-check: {verdict}: {len(steps) - len(failed)}/{len(steps)} steps as expected"
        + (f"; failed: {', '.join(sorted({s.scene for s in failed}))}" if failed else "")
    )
    return "\n".join(lines)


def read_tokens(directory: Path) -> dict[str, str]:
    data = json.loads(paths(directory).tokens_file.read_text("utf-8"))
    return {name: entry["token"] for name, entry in data.items()}


# --- the command: own seed, own API ---


def check_env(directory: Path, environ: dict[str, str]) -> dict[str, str]:
    """The walk's API environment: its own state directory, no model key, no settings from
    the shell that could point it at the running demo's database."""
    from scripts.demo.launch import withheld

    env = {k: v for k, v in withheld(environ).items() if k not in _SETTINGS_NAMES}
    env["DEMO_DIR"] = str(directory)
    return env


@contextmanager
def served(directory: Path, port: int, timeout: float, log: TextIO) -> Iterator[str]:
    from scripts.demo.launch import HOST, Child, api_ready, stop

    url = f"http://{HOST}:{port}"
    child = Child(
        "api",
        [sys.executable, "-m", "scripts.demo.serve", "--host", HOST, "--port", str(port)],
        check_env(directory, dict(os.environ)),
    )
    child.start(log)
    try:
        deadline = time.monotonic() + timeout
        while not api_ready(url):
            exit_code = child.exit_code()
            if exit_code is not None:
                raise WalkError(f"the walk's API exited with code {exit_code}")
            if time.monotonic() > deadline:
                raise WalkError(f"the walk's API did not answer within {int(timeout)} s")
            time.sleep(0.3)
        yield url
    finally:
        stop([child])


def in_process_app(directory: Path) -> Any:
    """The API app on the walk's state, built in this process with no model key: pattern B,
    the recorded replies replayed as `scripts.demo.serve` does without the key (ADR-179)."""
    from app.config import Settings
    from app.main import create_app
    from scripts.demo import replay_api

    values = env_values(directory)
    app = create_app(
        Settings(
            database_url=values["DATABASE_URL"],
            token_pepper=values["TOKEN_PEPPER"],
            vault_key=values["VAULT_KEY"],
            document_key=values["DOCUMENT_KEY"],
        )
    )
    replay_api.install(app, directory)
    return app


def _walk(directory: Path, args: argparse.Namespace, log: TextIO) -> list[Step]:
    from scripts.demo.seed import seed

    seed(directory)
    tokens = read_tokens(directory)
    if args.in_process:
        from fastapi.testclient import TestClient

        with TestClient(in_process_app(directory), raise_server_exceptions=False) as http:
            return run_walk(http, tokens)
    from scripts.demo.launch import pick_port

    port = pick_port(8100)
    with served(directory, port, args.timeout, log) as url:
        sys.stdout.write(f"demo-check: walking the demo over HTTP at {url}\n")
        sys.stdout.flush()
        with httpx.Client(base_url=url, timeout=30.0) as http:
            return run_walk(http, tokens)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="make demo-check", description=__doc__)
    parser.add_argument("--dir", type=Path, default=CHECK_DIR, help="the walk's own state")
    parser.add_argument("--in-process", action="store_true", help="no server, no port")
    parser.add_argument("--timeout", type=float, default=60.0)
    args = parser.parse_args(argv)
    directory = args.dir.resolve()
    if directory == paths().directory.resolve():
        sys.stdout.write("demo-check: refusing to use the running demo's data directory\n")
        return 2
    directory.mkdir(parents=True, exist_ok=True)
    log_path = directory / "walk.log"
    sys.stdout.write(f"demo-check: seeding its own data in {directory} (app log: {log_path})\n")
    sys.stdout.flush()
    os.environ.pop("OPENAI_API_KEY", None)
    try:
        with log_path.open("w", encoding="utf-8") as log, redirect_stderr(log):
            steps = _walk(directory, args, log)
    except WalkError as error:
        sys.stdout.write(f"demo-check: {error}\n")
        return 1
    except Exception as error:  # noqa: BLE001 - name the error class, never its text
        sys.stdout.write(f"demo-check: could not run ({type(error).__name__}; see the app log)\n")
        return 1
    sys.stdout.write(report(steps) + "\n")
    return 0 if all(s.ok for s in steps) else 1


if __name__ == "__main__":
    sys.exit(main())
