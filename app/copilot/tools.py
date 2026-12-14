"""The copilot's six tools (ADR-075). Each runs as the calling user, through the same
service function and role check as the matching route, and returns tokenised data from
the store (never a vault value). None returns an investigation note (ADR-078) or the text
of a medical report (ADR-072, ADR-076).

A tool raises ToolForbidden after writing the route's own denial row, ToolRefused when the
service refuses for a business reason (a 409 such as excess_reason_required), and returns
the data otherwise. A refusal carries a reason code from REFUSAL_REASONS only, never a
message. Arguments are validated by the caller with the tool's schema. What a tool returns
is built field by field for the model: an API response model is never passed whole, so a
field added to a route does not reach the model unseen.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, cast

from pydantic import BaseModel, ConfigDict, Field, StrictStr, ValidationError
from sqlalchemy import select

from app import audit, payments, search
from app.claims import get_claim
from app.coverage import PRODUCT_CODE
from app.db import Database
from app.domain import (
    ANALYSIS_ROLES,
    STAFF_ROLES,
    DocumentKind,
    InvestigationStatus,
    Role,
)
from app.errors import DomainError, Forbidden
from app.fraud.models import Estimate, EstimateItem
from app.fraud.service import CHECK_ROLES, latest_estimate_ids
from app.llm.gateway import LLMGateway
from app.models import (
    AuditEvent,
    Document,
    InvestigationCase,
    User,
    paise_to_rupees,
)
from app.observability import log_event
from app.privacy.free_text import RecognitionFailed
from app.privacy.tokens import Tokenizer
from app.schemas import POLICY_CLAUSE_PATTERN, PaymentProposalIn
from app.wordings import clauses_by_code, in_force

PROPOSE_PAYMENT = "propose_payment"


class ToolForbidden(Exception):  # noqa: N818 - an outcome, not an error of ours
    """The calling user may not use this tool; the denial row is already written."""


# The codes a refused tool may report to the model; anything else is "refused".
REFUSAL_REASONS = frozenset(
    {
        "excess_reason_required",
        "one_proposal_per_run",
        "too_many_tool_calls",
        "search_held",
        "recognition_failed",
        "claim_not_found",
    }
)


class ToolRefused(Exception):  # noqa: N818
    """The service refused for a business reason; nothing was stored. `reason` is an
    allow-listed code."""

    def __init__(self, reason: str = "refused") -> None:
        super().__init__(reason)
        self.reason = reason if reason in REFUSAL_REASONS else "refused"


def _refusal(error: DomainError) -> ToolRefused:
    if isinstance(error, RecognitionFailed):
        return ToolRefused("recognition_failed")
    return ToolRefused(error.code)


@dataclass
class ToolContext:
    db: Database
    tokenizer: Tokenizer
    gateway: LLMGateway
    claim_id: str
    run_key: str  # the run's own idempotency key for its one proposal, never the model's
    proposals: list[tuple[str, str]] = field(default_factory=list)  # (payment_id, status)
    # Set before the payment service is called: a refused or forbidden proposal still
    # uses the run's one proposal (ADR-075).
    proposal_attempted: bool = False


# --- argument schemas: a call whose args do not fit is not run (invalid_args) ---


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class _NoArgs(_Args):
    pass


class _PolicyLookupArgs(_Args):
    clause_code: StrictStr | None = Field(default=None, pattern=POLICY_CLAUSE_PATTERN)


class _SearchArgs(_Args):
    # Stripped before the length check, as the search route's SearchIn does.
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)

    query: StrictStr = Field(min_length=1, max_length=1000)


def parse_args(schema: type[BaseModel], args: object) -> BaseModel | None:
    """The tool's arguments, or None when they do not fit its schema (no error text kept)."""
    if not isinstance(args, dict):
        return None
    parsed: BaseModel | None = None
    try:
        parsed = schema.model_validate(args)
    except (ValidationError, ValueError, TypeError):
        parsed = None
    return parsed


def _require(ctx: ToolContext, user: User, allowed: frozenset[Role], action: str) -> None:
    """The matching route's role check and denial row."""
    if Role(user.role) not in allowed:
        audit.record_denial(
            ctx.db, actor=user.username, action=action, reason="role", claim_id=ctx.claim_id
        )
        log_event("access.denied", actor=user.username, reason="role", stage=action)
        raise ToolForbidden


# --- the tools ---


def policy_lookup(ctx: ToolContext, user: User, args: BaseModel) -> dict[str, Any]:
    """The wording in force on the incident date: one clause, or every clause."""
    _require(ctx, user, STAFF_ROLES, "policy_wording.view")
    clause_code = cast(_PolicyLookupArgs, args).clause_code
    with ctx.db.session() as session:
        claim = get_claim(session, ctx.claim_id)
        wording = in_force(session, PRODUCT_CODE, claim.incident_date)
        if wording is None:
            return {"wording": None, "clauses": []}
        clauses = clauses_by_code(session, wording.id)
        wanted = [clause_code] if clause_code else sorted(clauses)
        return {
            "wording": f"{wording.product_code} {wording.version}",
            "clauses": [
                {
                    "clause_code": clauses[code].clause_code,
                    "kind": clauses[code].kind.value,
                    "title": clauses[code].title,
                    "text": clauses[code].text,
                }
                for code in wanted
                if code in clauses
            ],
        }


# Audit actions a claim's history shows. Investigation notes, the copilot's own rows and
# denials are not part of it (ADR-078).
_HISTORY_EXCLUDED_PREFIXES = (audit.INVESTIGATION_NOTE_PREFIX, "copilot.", "access.")


def claim_history(ctx: ToolContext, user: User, args: BaseModel) -> dict[str, Any]:
    """The claim's record (tokenised), its documents' metadata and what happened to it, in
    order. Days only: a full timestamp reads like a phone or account number to the
    gateway's check, which would hold the whole prompt."""
    _require(ctx, user, STAFF_ROLES, "claim.view")
    with ctx.db.session() as session:
        claim = get_claim(session, ctx.claim_id)
        documents = session.execute(
            select(Document.document_id, Document.kind, Document.page_count, Document.received_at)
            .where(Document.claim_id == ctx.claim_id)
            .order_by(Document.received_at, Document.document_id)
        ).all()
        open_case = session.scalars(
            select(InvestigationCase.case_id).where(
                InvestigationCase.claim_id == ctx.claim_id,
                InvestigationCase.status == InvestigationStatus.OPEN.value,
            )
        ).first()
        events = session.execute(
            select(AuditEvent.ts, AuditEvent.action)
            .where(AuditEvent.claim_id == ctx.claim_id, AuditEvent.outcome == audit.ALLOWED)
            .order_by(AuditEvent.id)
        ).all()
        return {
            "claim": {
                "claim_id": claim.claim_id,
                "status": claim.status.value,
                "incident_type": claim.incident_type,
                "incident_date": claim.incident_date.isoformat(),
                "reported_date": claim.reported_date.isoformat(),
                "location": claim.location,
                "description": claim.description,
                "estimate_amount": str(claim.estimate_amount),
                "reserve": None
                if claim.reserve_paise is None
                else str(paise_to_rupees(claim.reserve_paise)),
                "investigation_open": open_case is not None,
            },
            "documents": [
                {
                    "document_id": row.document_id,
                    "kind": row.kind.value,
                    "page_count": row.page_count,
                    "received_on": row.received_at.date().isoformat(),
                }
                for row in documents
            ],
            "history": [
                {"on": row.ts[:10], "event": row.action}
                for row in events
                if not row.action.startswith(_HISTORY_EXCLUDED_PREFIXES)
            ],
        }


def garage_info(ctx: ToolContext, user: User, args: BaseModel) -> dict[str, Any]:
    """The garage of the claim's latest estimate and its items (tokenised)."""
    _require(ctx, user, CHECK_ROLES, "estimate.view")
    with ctx.db.session() as session:
        get_claim(session, ctx.claim_id)
        estimate = session.scalars(
            select(Estimate).where(Estimate.claim_id == ctx.claim_id).order_by(Estimate.id.desc())
        ).first()
        if estimate is None:
            return {"estimate": None}
        items = session.scalars(
            select(EstimateItem)
            .where(EstimateItem.estimate_id == estimate.id)
            .order_by(EstimateItem.line_no)
        ).all()
        # Counted as the fraud check counts (ADR-051): each other claim by its latest
        # estimate only.
        same_garage = session.scalars(
            select(Estimate.claim_id).where(
                Estimate.id.in_(latest_estimate_ids()),
                Estimate.garage_id == estimate.garage_id,
                Estimate.claim_id != ctx.claim_id,
            )
        ).all()
        return {
            "estimate": {
                "garage_id": estimate.garage_id,
                "garage_name": estimate.garage_name_tokenised,
                "currency": estimate.currency,
                "total": str(paise_to_rupees(estimate.total_paise)),
                "items": [
                    {"item": item.item_tokenised, "amount": str(paise_to_rupees(item.amount_paise))}
                    for item in items
                ],
            },
            "other_claims_at_this_garage": len(set(same_garage)),
        }


def payment_status(ctx: ToolContext, user: User, args: BaseModel) -> dict[str, Any]:
    """The claim's payouts: amounts, status and the route to approval. No requester,
    approver or payee: the model is told only what a status question needs."""
    _require(ctx, user, STAFF_ROLES, "payment.view")
    return {
        "payments": [
            {
                "payment_id": payment.payment_id,
                "amount": payment.amount,
                "currency": payment.currency,
                "status": payment.status,
                "executed": payment.executed,
                "policy_clause": payment.policy_clause,
                "required_approver_role": payment.required_approver_role,
                "approvals": len(payment.approvals),
                "exceeds_estimate_by": payment.exceeds_estimate_by,
                "reserve": payment.reserve,
                "exceeds_reserve_by": payment.exceeds_reserve_by,
                "excess_reason_code": payment.excess_reason_code,
                "hold_reason": payment.hold_reason,
            }
            for payment in payments.list_for_claim(ctx.db, ctx.claim_id)
        ]
    }


def document_search(ctx: ToolContext, user: User, args: BaseModel) -> dict[str, Any]:
    """The search route's service, which ranks no medical report (ADR-072). A hit on one
    is dropped here as well (ADR-085), so the copilot never returns it. A held search is
    `refused`: it found nothing because it could not look, not because nothing matched."""
    _require(ctx, user, ANALYSIS_ROLES, "search.run")
    query = cast(_SearchArgs, args).query
    try:
        found = search.search(ctx.db, ctx.tokenizer, ctx.gateway, ctx.claim_id, query, user)
    except DomainError as error:
        raise _refusal(error) from None
    if found.status != "completed":
        raise ToolRefused("search_held")
    hit_ids = {hit.document_id for hit in found.results}
    if not hit_ids:
        return {"status": "completed", "results": []}
    with ctx.db.session() as session:
        medical = set(
            session.scalars(
                select(Document.document_id).where(
                    Document.document_id.in_(hit_ids),
                    Document.kind == DocumentKind.MEDICAL_REPORT,
                )
            )
        )
    return {
        "status": "completed",
        "results": [
            {"document_id": hit.document_id, "page": hit.page, "text": hit.text}
            for hit in found.results
            if hit.document_id not in medical
        ],
    }


def propose_payment(ctx: ToolContext, user: User, args: BaseModel) -> dict[str, Any]:
    """A proposed payout through the payment service, as the calling user: its role
    check, authority route, reserve reason code and audit. At most one per run; it never
    approves or executes (ADR-075)."""
    proposal = cast(PaymentProposalIn, args)
    if ctx.proposal_attempted:
        raise ToolRefused("one_proposal_per_run")
    ctx.proposal_attempted = True
    try:
        # The payment service writes payment.requested and copilot.payment_proposed in
        # the proposal's own transaction: both rows or neither, with the payout.
        payment_id, _created = payments.propose(
            ctx.db,
            ctx.tokenizer,
            ctx.claim_id,
            proposal,
            ctx.run_key,
            user,
            proposer=payments.PROPOSER_COPILOT,
        )
    except Forbidden:
        raise ToolForbidden from None  # payments.propose wrote the payment.request denial
    except DomainError as error:
        raise _refusal(error) from None  # 409 excess_reason_required, 422 recognition, ...
    # Listed at once, so a later failure in this run still reports the stored row.
    ctx.proposals.append((payment_id, "proposed"))
    payment = payments.view(ctx.db, payment_id)
    log_event(
        "copilot.payment_proposed",
        claim_id=ctx.claim_id,
        payment_id=payment_id,
        actor=user.username,
    )
    return {
        "payment_id": payment_id,
        "status": payment.status,
        "amount": payment.amount,
        "required_approver_role": payment.required_approver_role,
        "note": "Proposed only. A different person with the authority must approve it.",
    }


@dataclass(frozen=True)
class Tool:
    name: str
    args: type[BaseModel]
    run: Callable[[ToolContext, User, BaseModel], dict[str, Any]]


TOOLS: dict[str, Tool] = {
    tool.name: tool
    for tool in (
        Tool("policy_lookup", _PolicyLookupArgs, policy_lookup),
        Tool("claim_history", _NoArgs, claim_history),
        Tool("garage_info", _NoArgs, garage_info),
        Tool("payment_status", _NoArgs, payment_status),
        Tool("document_search", _SearchArgs, document_search),
        Tool(PROPOSE_PAYMENT, PaymentProposalIn, propose_payment),
    )
}
