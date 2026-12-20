"""The claim recommendation (ADR-060): a fixed rule over the stored stage outcomes.

The answer is always one of fast_track | standard_review | refer_to_investigation; the
system never rejects a claim and the claim's status never moves here (red line 2). A stage
that did not run, was held or is out of date never counts as "no problem": it gives
standard_review with a reason naming it. Every reason that applies is listed, each citing
the evidence it rests on.

Stage state comes from audit rows: the latest `*.completed` or `*.held` row of
extraction, coverage and damage, and the latest `fraud.checked`. A completed stage is stale
when an input it reads arrived after the run read the claim: extraction and coverage keep
that point on their completion row (audit.READ_MARK, ADR-066), and so does damage; the
fraud check, which reads and writes under the claim lock, is judged from its own row.
Coverage is stale too when its assessment was made on another wording than the one the
claim uses now (a schedule record loaded or changed since, ADR-104).

An attached document whose pages were not all read keeps the claim off fast_track too
(ADR-154): the stages run over the pages that have text, so their state alone cannot show
it. So does a claimant whose intake phone or account differs from the policyholder's on the
policy schedule, or who cannot be compared with it (ADR-154; tokens only). So does an
attached medical report, declared or detected (ADR-183): the adjuster may not read it
(ADR-072), so the claim is not clear for the person who would settle it alone.

Nothing here imports a stage runner, the gateway, search or a model SDK
(RECOMMEND-DETERMINISTIC-NO-LLM); it reads stored results and audit rows.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app import audit, reserve
from app.claim_wording import wording_for
from app.claims import get_claim, lock_claim
from app.db import Database
from app.domain import (
    RECOMMEND_RUN_ROLES,
    RECOMMEND_VIEW_ROLES,
    CoverageOutcome,
    DocumentKind,
    DocumentLink,
    InvestigationStatus,
    OcrStatus,
    Recommendation,
    ReviewStatus,
    Role,
    SourceFormat,
    authority_limit,
)
from app.errors import Forbidden, NotFound
from app.fraud import lifecycle as fraud_lifecycle
from app.fraud.models import FraudCheck
from app.models import (
    AuditEvent,
    Claim,
    CoverageAssessment,
    CoverageMissingDocument,
    CoverageResult,
    Document,
    ExtractedFact,
    InvestigationCase,
    Payee,
    PolicyClause,
    PolicySchedule,
    RecommendationRun,
    User,
    rupees_to_paise,
)
from app.observability import log_event
from app.privacy.tokens import Tokenizer
from app.recommendation_schemas import RecommendationOut
from app.withheld import withheld

# v2: an unread document keeps a claim off fast_track; v3: so does a claimant whose
# intake phone or account is not the policyholder's on the schedule (ADR-154); v4: a signal
# an investigator dismissed no longer refers to investigation (ADR-155); v5: a document
# whose text intake withheld (review F06) counts as unread (ADR-167); v6: an attached
# medical report, declared or detected, keeps a claim off fast_track (ADR-183).
RULES_VERSION = "recommendation-v6"
# CN-1: notice more than this many days after the loss goes to a person.
NOTICE_DAYS = 7
NOTICE_CLAUSE = "CN-1"
# fast_track only when the reserve is within what an adjuster settles alone (ADR-060).
_ADJUSTER_LIMIT = authority_limit(Role.ADJUSTER)
if _ADJUSTER_LIMIT is None:  # pragma: no cover - the ladder is fixed in app/domain.py
    raise RuntimeError("the adjuster must have an authority limit")
FAST_TRACK_LIMIT_PAISE = rupees_to_paise(_ADJUSTER_LIMIT)

COMPLETED, HELD, NOT_RUN, STALE = "completed", "held", "not_run", "stale"
STAGES = ("coverage", "extraction", "damage", "fraud")
# The audit rows that end a run of each stage: (completed, held).
STAGE_ROWS: dict[str, tuple[str, str | None]] = {
    "extraction": ("extraction.completed", "extraction.held"),
    "coverage": ("coverage.completed", "coverage.held"),
    "damage": ("damage.completed", "damage.held"),
    "fraud": ("fraud.checked", None),
}
# Inputs that arrive after a run, by kind, and the stages each makes stale (ADR-060).
TEXT_DOCUMENT, PHOTO, ESTIMATE, PAYEE = "text_document", "photo", "estimate", "payee"
# A medical report is never read by extraction (ADR-072), so it does not make extraction
# stale; the other stages treat it as any text document.
MEDICAL_DOCUMENT = "medical_document"
STALE_BY: dict[str, frozenset[str]] = {
    "extraction": frozenset({TEXT_DOCUMENT}),
    "coverage": frozenset({TEXT_DOCUMENT, MEDICAL_DOCUMENT, PHOTO}),
    "damage": frozenset({PHOTO}),
    "fraud": frozenset({TEXT_DOCUMENT, MEDICAL_DOCUMENT, PHOTO, ESTIMATE, PAYEE}),
}
INPUT_ACTIONS = ("document.received", "document.reread", "estimate.received", "payee.changed")
# A document counts as read when its text was read in full or never needed OCR (ADR-154).
READ_OCR = frozenset({OcrStatus.DONE, OcrStatus.NOT_REQUIRED})
# The evidence type that cites a completed stage's latest completion row.
STAGE_EVIDENCE = {"extraction": "extraction_run", "damage": "damage_run", "fraud": "fraud_check"}


@dataclass(frozen=True)
class Stage:
    state: str
    completed: AuditEvent | None  # the latest completion row, whatever the state


def _authorise(
    db: Database, user: User, allowed: frozenset[Role], action: str, claim_id: str
) -> None:
    if Role(user.role) not in allowed:
        audit.record_denial(
            db, actor=user.username, action=action, reason="role", claim_id=claim_id
        )
        log_event(
            "access.denied", actor=user.username, reason="role", stage=action, claim_id=claim_id
        )
        raise Forbidden("role")


# --- stage state ---


def _read_point(event: AuditEvent, kept: int | None = None) -> int:
    """Up to which audit row the run read its inputs: the point the run kept (the fraud
    check, on its own row), the mark on its completion row, or the row itself."""
    if kept is not None:
        return kept
    reason = event.reason or ""
    if reason.startswith(audit.READ_MARK):
        mark = reason[len(audit.READ_MARK) :]
        if mark.isdigit():
            return int(mark)
    return int(event.id)


def stage_states(session: Session, claim_id: str) -> dict[str, Stage]:
    actions = [row for pair in STAGE_ROWS.values() for row in pair if row] + list(INPUT_ACTIONS)
    events = session.scalars(
        select(AuditEvent)
        .where(
            AuditEvent.claim_id == claim_id,
            AuditEvent.outcome == audit.ALLOWED,
            AuditEvent.action.in_(actions),
        )
        .order_by(AuditEvent.id)
    ).all()
    inputs = _input_kinds(session, [e for e in events if e.action in INPUT_ACTIONS])
    check_ids = [e.target_id for e in events if e.action == "fraud.checked" and e.target_id]
    kept = {
        str(check_id): read_seq
        for check_id, read_seq in session.execute(
            select(FraudCheck.check_id, FraudCheck.read_seq).where(
                FraudCheck.check_id.in_(check_ids)
            )
        )
    }
    stages: dict[str, Stage] = {}
    for stage in STAGES:
        completed_action, held_action = STAGE_ROWS[stage]
        latest: AuditEvent | None = None
        completed: AuditEvent | None = None
        for event in events:
            if event.action == completed_action:
                latest = completed = event
            elif held_action is not None and event.action == held_action:
                latest = event
        if latest is None:
            state = NOT_RUN
        elif latest is not completed:
            state = HELD  # the latest run decides, even after an earlier completed one
        else:
            read = _read_point(latest, kept.get(str(latest.target_id)))
            arrived = any(seq > read and kind in STALE_BY[stage] for seq, kind in inputs)
            if stage == "coverage" and not arrived:
                arrived = _coverage_wording_moved(session, claim_id, latest.target_id)
            state = STALE if arrived else COMPLETED
        stages[stage] = Stage(state, completed)
    return stages


def _coverage_wording_moved(session: Session, claim_id: str, assessment_id: str | None) -> bool:
    """The coverage assessment was made on another wording than the claim uses now: a
    schedule record or a wording was loaded or replaced since (ADR-104)."""
    assessment = session.get(CoverageAssessment, assessment_id) if assessment_id else None
    if assessment is None:
        return True
    wording, _ = wording_for(session, get_claim(session, claim_id))
    return wording is None or wording.id != assessment.wording_id


def _input_kinds(session: Session, events: list[AuditEvent]) -> list[tuple[int, str]]:
    """Each input row's sequence number and kind; a document's kind from its format (a
    declared medical report apart)."""
    document_ids = [e.target_id for e in events if e.action.startswith("document.") and e.target_id]
    formats = {
        str(document_id): (source_format, kind)
        for document_id, source_format, kind in session.execute(
            select(Document.document_id, Document.source_format, Document.kind).where(
                Document.document_id.in_(document_ids)
            )
        )
    }
    kinds: list[tuple[int, str]] = []
    for event in events:
        if event.action == "estimate.received":
            kinds.append((event.id, ESTIMATE))
        elif event.action == "payee.changed":
            kinds.append((event.id, PAYEE))
        elif event.target_id in formats:
            source_format, kind = formats[event.target_id]
            if source_format == SourceFormat.PHOTO:
                kinds.append((event.id, PHOTO))
            elif kind == DocumentKind.MEDICAL_REPORT:
                kinds.append((event.id, MEDICAL_DOCUMENT))
            else:
                kinds.append((event.id, TEXT_DOCUMENT))
    return kinds


# --- the rule ---


def _reason(code: str, stage: str, evidence: Iterable[dict[str, Any]]) -> dict[str, Any]:
    return {"code": code, "stage": stage, "evidence": list(evidence)}


def _fraud_reasons(session: Session, claim_id: str) -> list[dict[str, Any]]:
    reasons = []
    cases = session.scalars(
        select(InvestigationCase.case_id)
        .where(
            InvestigationCase.claim_id == claim_id,
            InvestigationCase.status == InvestigationStatus.OPEN.value,
        )
        .order_by(InvestigationCase.opened_at, InvestigationCase.case_id)
    ).all()
    if cases:
        reasons.append(
            _reason(
                "investigation_open",
                "fraud",
                ({"type": "investigation_case", "id": case} for case in cases),
            )
        )
    # A signal stays open until a case cites it or an investigator dismisses it, even when a
    # later check no longer raises it (owner, 2026-12-13; ADR-155): one definition of open.
    signals = fraud_lifecycle.open_signal_ids(session, claim_id)
    if signals:
        reasons.append(
            _reason(
                "fraud_signal_open",
                "fraud",
                ({"type": "fraud_signal", "id": signal} for signal in signals),
            )
        )
    return reasons


def _coverage_reasons(session: Session, assessment_id: str | None) -> list[dict[str, Any]]:
    """Findings of the latest completed assessment: a not_met condition is a finding on one
    condition, never a decision on the claim (red line 2)."""
    if assessment_id is None:
        return []
    rows = session.execute(
        select(CoverageResult.id, CoverageResult.condition_code, CoverageResult.result)
        .add_columns(PolicyClause.clause_code)
        .join(PolicyClause, PolicyClause.id == CoverageResult.clause_id)
        .where(CoverageResult.assessment_id == assessment_id)
        .order_by(CoverageResult.id)
    ).all()
    not_met: list[dict[str, Any]] = []
    unclear: list[dict[str, Any]] = []
    for row in rows:
        cited = {
            "type": "coverage_result",
            "id": assessment_id,
            "condition_code": row.condition_code,
            "clause_code": row.clause_code,
        }
        if row.result == CoverageOutcome.NOT_MET:
            not_met.append(cited)
        elif row.result == CoverageOutcome.UNCLEAR:
            unclear.append(cited)
            missing = session.scalars(
                select(CoverageMissingDocument.document_kind)
                .where(CoverageMissingDocument.result_id == row.id)
                .order_by(CoverageMissingDocument.document_kind)
            ).all()
            for kind in missing:
                item = {"type": "missing_document", "id": kind.value}
                if item not in unclear:
                    unclear.append(item)
    reasons = []
    if not_met:
        reasons.append(_reason("coverage_not_met", "coverage", not_met))
    if unclear:
        reasons.append(_reason("coverage_unclear", "coverage", unclear))
    return reasons


def _unread_documents(session: Session, claim_id: str) -> list[dict[str, Any]]:
    """Every attached document whose pages were not all read (OCR pending, partial or
    failed), or whose text intake withheld because a page could not be tokenised (review
    F06; its evidence adds text: withheld): an input nobody has checked, never "no
    problem" (ADR-154, W112; ADR-167, W327). The stages run over the pages that have text,
    so their outcome alone cannot show this."""
    is_withheld = withheld()
    rows = session.execute(
        select(Document.document_id, Document.ocr_status, is_withheld)
        .where(
            Document.claim_id == claim_id,
            Document.link == DocumentLink.ATTACHED,
            or_(Document.ocr_status.not_in(READ_OCR), is_withheld),
        )
        .order_by(Document.received_at, Document.document_id)
    ).all()
    if not rows:
        return []
    items = []
    for document_id, status, text_withheld in rows:
        item = {"type": "document", "id": document_id, "ocr_status": OcrStatus(status).value}
        if text_withheld:
            item["text"] = "withheld"
        items.append(item)
    return [_reason("document_unread", "documents", items)]


def _identity_reasons(session: Session, claim: Claim) -> list[dict[str, Any]]:
    """The claimant as filed against the policyholder on the schedule, by token only
    (ADR-154, W211): the phone given at intake and the account of payee version 1 (the one
    given at first notice; a later change has its own check, ADR-070). A difference, or
    nothing to compare with, asks a person to look; it is not a finding of fraud and never
    a rejection."""
    schedule = session.scalars(
        select(PolicySchedule).where(PolicySchedule.policy_number == claim.policy_number)
    ).first()
    if schedule is None:
        checks = [{"type": "identity_check", "id": "schedule", "result": "no_schedule"}]
        return [_reason("claimant_identity_unverified", "identity", checks)]
    account = session.scalars(
        select(Payee.account_token).where(Payee.claim_id == claim.claim_id, Payee.version == 1)
    ).first()
    checks = []
    for name, on_schedule, given in (
        ("phone", schedule.holder_phone, claim.claimant_phone),
        ("account", schedule.holder_account, account),
    ):
        if on_schedule is None:
            checks.append({"type": "identity_check", "id": name, "result": "not_on_schedule"})
        elif given is None:
            checks.append({"type": "identity_check", "id": name, "result": "not_given"})
        elif given != on_schedule:
            checks.append({"type": "identity_check", "id": name, "result": "mismatch"})
    if not checks:
        return []
    return [_reason("claimant_identity_unverified", "identity", checks)]


def _pending_facts(session: Session, claim_id: str) -> list[dict[str, Any]]:
    facts = session.scalars(
        select(ExtractedFact.id)
        .where(
            ExtractedFact.claim_id == claim_id,
            ExtractedFact.review_status == ReviewStatus.PENDING,
        )
        .order_by(ExtractedFact.id)
    ).all()
    if not facts:
        return []
    return [
        _reason(
            "facts_pending_review",
            "extraction",
            ({"type": "fact", "id": str(fact)} for fact in facts),
        )
    ]


def _reserve_reasons(
    outcome: reserve.Reserve | list[str], recommendation_id: str, estimate_id: str | None
) -> list[dict[str, Any]]:
    if not isinstance(outcome, reserve.Reserve):
        return [
            _reason(
                "reserve_not_computed",
                "reserve",
                ({"type": "missing_input", "id": name} for name in outcome),
            )
        ]
    reasons = []
    if outcome.unresolved_lines:
        reasons.append(
            _reason(
                "reserve_provisional",
                "reserve",
                (
                    {"type": "estimate_line", "id": f"{estimate_id}:{line_no}"}
                    for line_no in outcome.unresolved_lines
                ),
            )
        )
    if outcome.amount_paise > FAST_TRACK_LIMIT_PAISE:
        reasons.append(
            _reason(
                "reserve_above_fast_track_limit",
                "reserve",
                [{"type": "reserve", "id": recommendation_id}],
            )
        )
    return reasons


def _medical_documents(session: Session, claim_id: str) -> list[dict[str, Any]]:
    """Every attached medical report, declared or detected by intake (ADR-181): the
    adjuster may not read it (ADR-072), so it keeps the claim off fast_track (ADR-183,
    W401). Decided here on every evaluation, never by a flag set at upload. The evidence
    is ids and codes only: a detected report adds the detection code of its latest
    `document.medical_detected` audit row, so the reviewer sees that the machine made the
    call (W402)."""
    document_ids = session.scalars(
        select(Document.document_id)
        .where(
            Document.claim_id == claim_id,
            Document.link == DocumentLink.ATTACHED,
            Document.kind == DocumentKind.MEDICAL_REPORT,
        )
        .order_by(Document.received_at, Document.document_id)
    ).all()
    if not document_ids:
        return []
    detected: dict[str, str] = {}
    for target_id, code in session.execute(
        select(AuditEvent.target_id, AuditEvent.reason)
        .where(
            AuditEvent.action == "document.medical_detected",
            AuditEvent.target_id.in_(document_ids),
        )
        .order_by(AuditEvent.id)
    ):
        if target_id and code:
            detected[target_id] = code
    items = []
    for document_id in document_ids:
        item = {"type": "document", "id": document_id, "kind": DocumentKind.MEDICAL_REPORT.value}
        if document_id in detected:
            item["detected"] = detected[document_id]
        items.append(item)
    return [_reason("medical_document_attached", "documents", items)]


def evaluate(
    session: Session, tokenizer: Tokenizer, claim: Claim, recommendation_id: str
) -> tuple[dict[str, Any], reserve.Reserve | None]:
    """The recommendation body (ADR-060) and the reserve, from what is stored now."""
    stages = stage_states(session, claim.claim_id)
    coverage_row = stages["coverage"].completed
    assessment_id = coverage_row.target_id if coverage_row is not None else None
    outcome = reserve.assess(session, tokenizer, claim)
    computed = outcome if isinstance(outcome, reserve.Reserve) else None

    refer = _fraud_reasons(session, claim.claim_id)
    review = [
        _reason("stage_not_checked", name, [{"type": "stage_state", "id": name, "state": s}])
        for name in STAGES
        if (s := stages[name].state) != COMPLETED
    ]
    review += _coverage_reasons(session, assessment_id)
    review += _unread_documents(session, claim.claim_id)
    review += _medical_documents(session, claim.claim_id)
    review += _pending_facts(session, claim.claim_id)
    review += _identity_reasons(session, claim)
    if (claim.reported_date - claim.incident_date).days > NOTICE_DAYS:
        review.append(
            _reason("late_notice", "notice", [{"type": "policy_clause", "id": NOTICE_CLAUSE}])
        )
    estimate_id = None if computed is None else str(computed.basis["estimate_id"])
    review += _reserve_reasons(outcome, recommendation_id, estimate_id)

    if refer:
        value, reasons = Recommendation.REFER_TO_INVESTIGATION, refer + review
    elif review:
        value, reasons = Recommendation.STANDARD_REVIEW, review
    else:
        # Every stage is completed here, so each has its completion row (and coverage its
        # assessment): anything else is a bug, not a fast-track.
        if assessment_id is None:
            raise RuntimeError("fast_track without a coverage assessment")
        evidence = [{"type": "coverage_assessment", "id": assessment_id}]
        for name in ("extraction", "damage", "fraud"):
            row = stages[name].completed
            if row is None:
                raise RuntimeError("fast_track without a completed stage")
            evidence.append({"type": STAGE_EVIDENCE[name], "id": str(row.id)})
        evidence.append({"type": "reserve", "id": recommendation_id})
        value, reasons = Recommendation.FAST_TRACK, [_reason("all_checks_clear", "all", evidence)]

    body = {
        "recommendation_id": recommendation_id,
        "claim_id": claim.claim_id,
        "recommendation": value.value,
        "reasons": reasons,
        "stages": {name: stages[name].state for name in STAGES},
        "reserve": None if computed is None else computed.basis,
        "rules_version": RULES_VERSION,
    }
    return body, computed


# --- the API's service ---


def run(db: Database, tokenizer: Tokenizer, claim_id: str, user: User) -> RecommendationOut:
    """Compute and store the recommendation and the reserve under the claim lock, and set
    the claim's reserve. Missing inputs are reasons, never an error. Moves no status."""
    _authorise(db, user, RECOMMEND_RUN_ROLES, "recommendation.run", claim_id)
    recommendation_id = str(uuid.uuid4())
    with db.session() as session:
        claim = lock_claim(session, claim_id)
        body, computed = evaluate(session, tokenizer, claim, recommendation_id)
        session.add(
            RecommendationRun(
                recommendation_id=recommendation_id,
                claim_id=claim_id,
                recommendation=Recommendation(body["recommendation"]),
                rules_version=RULES_VERSION,
                reserve_paise=None if computed is None else computed.amount_paise,
                reserve_status=None if computed is None else computed.status,
                result=json.dumps(body, separators=(",", ":")),
                created_by=user.username,
            )
        )
        audit.record(
            session,
            actor=user.username,
            action="recommendation.completed",
            claim_id=claim_id,
            target_id=recommendation_id,
            reason=body["recommendation"],
        )
        if computed is not None:
            # A reserve that cannot be computed leaves the claim's last reserve as it was
            # (ADR-065), so a payout above it is still asked for grounds.
            claim.reserve_paise = computed.amount_paise
            audit.record(
                session,
                actor=user.username,
                action="reserve.set",
                claim_id=claim_id,
                target_id=recommendation_id,
                reason=computed.status,
            )
    log_event(
        "recommendation.completed",
        claim_id=claim_id,
        recommendation_id=recommendation_id,
        actor=user.username,
        outcome=body["recommendation"],
        status="not_computed" if computed is None else computed.status,
    )
    return RecommendationOut.model_validate(body)


def latest(db: Database, claim_id: str, user: User) -> RecommendationOut:
    """The latest stored result, equal to what its POST returned; 404 before the first."""
    _authorise(db, user, RECOMMEND_VIEW_ROLES, "recommendation.view", claim_id)
    with db.session() as session:
        get_claim(session, claim_id)
        result = session.scalars(
            select(RecommendationRun.result)
            .where(RecommendationRun.claim_id == claim_id)
            .order_by(RecommendationRun.id.desc())
            .limit(1)
        ).first()
    if result is None:
        raise NotFound("recommendation_not_found")
    return RecommendationOut.model_validate(json.loads(result))
