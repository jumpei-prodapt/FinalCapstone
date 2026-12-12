"""Payouts and payee changes through a controlled workflow (red line 3).

propose -> approve (authority limit, no self-approval, bound by a keyed MAC to the payment
terms and payee) -> execute (re-reads state: an open investigation holds; the approval must
still match the terms and payee, and its approver must still hold the authority).

Status changes are compare-and-set updates, so a request acting on a stale read cannot
overwrite a newer state (a late approval cannot reopen a paid payment). Writers lock the
claim row first on PostgreSQL. The ledger's unique payment_id makes execution idempotent.
Every step is audited.
"""

from __future__ import annotations

import hmac
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit, idempotency
from app.claims import current_payee, get_claim
from app.db import Database
from app.domain import (
    PAYEE_CHANGE_ROLES,
    PAYMENT_REQUESTER_ROLES,
    InvestigationStatus,
    PayeeVerification,
    PaymentStatus,
    Role,
    can_approve,
    required_approver_role,
)
from app.errors import Conflict, Forbidden, NotFound
from app.models import (
    Approval,
    InvestigationCase,
    LedgerEntry,
    Payee,
    PaymentRequest,
    User,
    paise_to_rupees,
    rupees_to_paise,
)
from app.observability import log_event
from app.privacy.tokens import Tokenizer
from app.schemas import ApprovalOut, PayeeChangeOut, PayeeIn, PaymentOut, PaymentProposalIn

_VOIDABLE = (PaymentStatus.APPROVED, PaymentStatus.HELD)


@dataclass(frozen=True)
class ExecutionResult:
    payment_id: str
    status: PaymentStatus
    reason: str | None

    @property
    def paid(self) -> bool:
        return self.status == PaymentStatus.PAID


def _deny(
    db: Database, user: User, action: str, reason: str, claim_id: str | None, target: str | None
) -> Forbidden:
    audit.record_denial(
        db, actor=user.username, action=action, reason=reason, claim_id=claim_id, target_id=target
    )
    log_event(
        "action.denied",
        actor=user.username,
        reason=reason,
        claim_id=claim_id or "",
        payment_id=target or "",
    )
    return Forbidden(reason)


def _get_payment(session: Session, payment_id: str, lock: bool = False) -> PaymentRequest:
    query = select(PaymentRequest).where(PaymentRequest.payment_id == payment_id)
    if lock:
        query = query.with_for_update()
    payment = session.scalars(query).first()
    if payment is None:
        raise NotFound("payment_not_found")
    return payment


def terms_mac(tokenizer: Tokenizer, payment: PaymentRequest, payee: Payee) -> str:
    """What an approver approves: every term of the payment and the exact payee."""
    terms = {
        "payment_id": payment.payment_id,
        "claim_id": payment.claim_id,
        "amount_paise": payment.amount_paise,
        "currency": payment.currency,
        "policy_clause": payment.policy_clause,
        "reason": payment.reason,
        "requested_by": payment.requested_by,
        "payee_claim_id": payee.claim_id,
        "payee_version": payee.version,
        "payee_account": payee.account_token,
        "payee_ifsc": payee.ifsc_token,
        "payee_holder": payee.holder_token,
    }
    return tokenizer.mac(idempotency.canonical(terms))


def approval_matches(
    approval: Approval,
    payment: PaymentRequest,
    *,
    payee_version: int,
    current_terms_mac: str,
    approver: User | None,
) -> bool:
    """Re-checked at execution, independently of how the approval was granted: it must be
    valid, bound to the current terms and payee, from someone other than the requester, and
    its approver must still be active and still hold the authority for the amount."""
    return (
        approval.valid
        and approval.amount_paise == payment.amount_paise
        and approval.payee_version == payee_version
        and hmac.compare_digest(approval.terms_mac, current_terms_mac)
        and approval.approver != payment.requested_by
        and can_approve(Role(approval.approver_role), payment.amount)
        and approver is not None
        and approver.active
        and approver.username == approval.approver
        and can_approve(Role(approver.role), payment.amount)
    )


def _valid_approval(
    session: Session, tokenizer: Tokenizer, payment: PaymentRequest, payee: Payee
) -> Approval | None:
    current = terms_mac(tokenizer, payment, payee)
    approvals = session.scalars(
        select(Approval).where(Approval.payment_id == payment.payment_id, Approval.valid.is_(True))
    )
    for approval in approvals:
        approver = session.scalars(select(User).where(User.username == approval.approver)).first()
        if approval_matches(
            approval,
            payment,
            payee_version=payee.version,
            current_terms_mac=current,
            approver=approver,
        ):
            return approval
    return None


def _transition(
    session: Session,
    payment: PaymentRequest,
    allowed_from: Iterable[PaymentStatus],
    to: PaymentStatus,
    hold_reason: str | None = None,
) -> bool:
    """Compare-and-set: change the status only if it is still one of allowed_from in the
    database. Returns whether it changed; the object is refreshed either way."""
    changed = session.execute(
        update(PaymentRequest)
        .where(
            PaymentRequest.payment_id == payment.payment_id,
            PaymentRequest.status.in_(list(allowed_from)),
        )
        .values(status=to, hold_reason=hold_reason)
        .returning(PaymentRequest.payment_id)
        .execution_options(synchronize_session=False)
    ).first()
    session.refresh(payment)
    return changed is not None


def _status_in_db(session: Session, payment_id: str) -> PaymentStatus:
    return session.scalars(
        select(PaymentRequest.status).where(PaymentRequest.payment_id == payment_id)
    ).one()


def _void_approvals(session: Session, payment: PaymentRequest, actor: str, reason: str) -> bool:
    """Send an approved or held payment back for approval; its approvals stop counting."""
    if not _transition(session, payment, _VOIDABLE, PaymentStatus.PROPOSED):
        return False  # paid (or already re-opened) meanwhile: nothing to void
    for approval in session.scalars(
        select(Approval).where(Approval.payment_id == payment.payment_id, Approval.valid.is_(True))
    ):
        approval.valid = False
        approval.voided_reason = reason
    audit.record(
        session,
        actor=actor,
        action="payment.approval_voided",
        claim_id=payment.claim_id,
        target_id=payment.payment_id,
        reason=reason,
    )
    return True


def _open_investigation(session: Session, claim_id: str) -> bool:
    found = session.scalars(
        select(InvestigationCase.case_id).where(
            InvestigationCase.claim_id == claim_id,
            InvestigationCase.status == InvestigationStatus.OPEN.value,
        )
    ).first()
    return found is not None


def propose(
    db: Database,
    tokenizer: Tokenizer,
    claim_id: str,
    proposal: PaymentProposalIn,
    key: str,
    user: User,
) -> tuple[str, bool]:
    if Role(user.role) not in PAYMENT_REQUESTER_ROLES:
        raise _deny(db, user, "payment.request", "role", claim_id, None)
    scope = f"payments:{claim_id}"
    request_mac = tokenizer.mac(idempotency.canonical(proposal.model_dump(mode="json")))
    try:
        with db.session() as session:
            get_claim(session, claim_id)
            existing = idempotency.lookup(session, scope, key, request_mac)
            if existing is not None:
                return existing, False
            payment_id = str(uuid.uuid4())
            required = required_approver_role(proposal.amount)
            session.add(
                PaymentRequest(
                    payment_id=payment_id,
                    claim_id=claim_id,
                    amount_paise=rupees_to_paise(proposal.amount),
                    currency="INR",
                    # Free text: masked by the slice 1 text pseudonymiser (docs/weaknesses.md)
                    reason=proposal.reason,
                    policy_clause=proposal.policy_clause,
                    status=PaymentStatus.PROPOSED,
                    requested_by=user.username,
                    required_role=required.value,
                )
            )
            session.flush()
            idempotency.remember(session, scope, key, request_mac, payment_id)
            audit.record(
                session,
                actor=user.username,
                action="payment.requested",
                claim_id=claim_id,
                target_id=payment_id,
                reason=f"route:{required.value}",
            )
    except IntegrityError:
        with db.session() as session:
            existing = idempotency.lookup(session, scope, key, request_mac)
        if existing is None:
            raise
        return existing, False
    log_event(
        "payment.requested",
        claim_id=claim_id,
        payment_id=payment_id,
        actor=user.username,
        required_role=required.value,
    )
    return payment_id, True


def approve(db: Database, tokenizer: Tokenizer, payment_id: str, user: User) -> None:
    with db.session() as session:
        payment = _get_payment(session, payment_id)
        claim_id = payment.claim_id
        amount = payment.amount
        requested_by = payment.requested_by
        status = payment.status
    if status != PaymentStatus.PROPOSED:
        raise Conflict("payment_not_awaiting_approval")
    if user.username == requested_by:
        raise _deny(db, user, "payment.approve", "self_approval", claim_id, payment_id)
    if not can_approve(Role(user.role), amount):
        raise _deny(db, user, "payment.approve", "authority_limit", claim_id, payment_id)
    with db.session() as session:
        get_claim(session, claim_id, lock=True)
        payment = _get_payment(session, payment_id, lock=True)
        if not _transition(session, payment, [PaymentStatus.PROPOSED], PaymentStatus.APPROVED):
            raise Conflict("payment_not_awaiting_approval")
        payee = current_payee(session, claim_id)
        session.add(
            Approval(
                payment_id=payment_id,
                approver=user.username,
                approver_role=user.role,
                amount_paise=payment.amount_paise,
                payee_version=payee.version,
                terms_mac=terms_mac(tokenizer, payment, payee),
                valid=True,
            )
        )
        audit.record(
            session,
            actor=user.username,
            action="payment.approved",
            claim_id=claim_id,
            target_id=payment_id,
        )
    log_event("payment.approved", claim_id=claim_id, payment_id=payment_id, actor=user.username)


def execute(db: Database, tokenizer: Tokenizer, payment_id: str, user: User) -> ExecutionResult:
    with db.session() as session:
        claim_id = _get_payment(session, payment_id).claim_id
    if Role(user.role) != Role.SETTLEMENT_SERVICE:
        raise _deny(db, user, "payment.execute", "role", claim_id, payment_id)
    try:
        return _execute(db, tokenizer, claim_id, payment_id, user)
    except IntegrityError:
        # Two executions raced; the ledger's unique payment_id let exactly one through.
        with db.session() as session:
            payment = _get_payment(session, payment_id)
            return ExecutionResult(payment_id, payment.status, None)


def _execute(
    db: Database, tokenizer: Tokenizer, claim_id: str, payment_id: str, user: User
) -> ExecutionResult:
    executable = (PaymentStatus.APPROVED, PaymentStatus.HELD)
    with db.session() as session:
        get_claim(session, claim_id, lock=True)
        payment = _get_payment(session, payment_id, lock=True)
        if payment.status == PaymentStatus.PAID:
            return ExecutionResult(payment_id, PaymentStatus.PAID, None)
        reason = "approval_required"
        if payment.status in executable:
            payee = current_payee(session, claim_id)
            if _open_investigation(session, claim_id):
                if _transition(
                    session, payment, executable, PaymentStatus.HELD, "open_investigation"
                ):
                    audit.record(
                        session,
                        actor=user.username,
                        action="payment.held",
                        claim_id=claim_id,
                        target_id=payment_id,
                        reason="open_investigation",
                    )
                    log_event(
                        "payment.held",
                        claim_id=claim_id,
                        payment_id=payment_id,
                        reason="open_investigation",
                    )
                    return ExecutionResult(payment_id, PaymentStatus.HELD, "open_investigation")
                reason = "state_changed"
            elif _valid_approval(session, tokenizer, payment, payee) is not None:
                if _transition(session, payment, executable, PaymentStatus.PAID):
                    session.add(
                        LedgerEntry(
                            payment_id=payment_id,
                            claim_id=claim_id,
                            amount_paise=payment.amount_paise,
                            payee_token=payee.account_token,
                            payee_version=payee.version,
                        )
                    )
                    session.flush()
                    audit.record(
                        session,
                        actor=user.username,
                        action="payment.executed",
                        claim_id=claim_id,
                        target_id=payment_id,
                    )
                    log_event("payment.executed", claim_id=claim_id, payment_id=payment_id)
                    return ExecutionResult(payment_id, PaymentStatus.PAID, None)
                if _status_in_db(session, payment_id) == PaymentStatus.PAID:  # a racer won
                    return ExecutionResult(payment_id, PaymentStatus.PAID, None)
                reason = "state_changed"
            else:
                # The approval no longer stands (approver revoked or demoted, terms or payee
                # changed): void it so the payment can be approved again.
                _void_approvals(session, payment, user.username, "approval_no_longer_valid")
        status = payment.status
    audit.record_denial(
        db,
        actor=user.username,
        action="payment.execute",
        reason=reason,
        claim_id=claim_id,
        target_id=payment_id,
    )
    log_event("payment.refused", claim_id=claim_id, payment_id=payment_id, reason=reason)
    return ExecutionResult(payment_id, status, reason)


def change_payee(
    db: Database, tokenizer: Tokenizer, claim_id: str, payee_in: PayeeIn, user: User
) -> PayeeChangeOut:
    """Add a payee version and void every approval that saw the old one."""
    if Role(user.role) not in PAYEE_CHANGE_ROLES:
        raise _deny(db, user, "payee.change", "role", claim_id, None)
    with db.session() as session:
        get_claim(session, claim_id, lock=True)
        previous = current_payee(session, claim_id)
        payee = Payee(
            claim_id=claim_id,
            version=previous.version + 1,
            account_token=tokenizer.tokenise(session, "financial.account", payee_in.account_number),
            ifsc_token=tokenizer.tokenise(session, "financial.ifsc", payee_in.ifsc),
            holder_token=tokenizer.tokenise(session, "personal.name", payee_in.account_holder),
            verification=PayeeVerification.PENDING_VERIFICATION.value,
            created_by=user.username,
        )
        session.add(payee)
        session.flush()
        audit.record(
            session,
            actor=user.username,
            action="payee.changed",
            claim_id=claim_id,
            reason=f"version:{payee.version}",
        )
        voided = 0
        payments = session.scalars(
            select(PaymentRequest).where(
                PaymentRequest.claim_id == claim_id, PaymentRequest.status.in_(_VOIDABLE)
            )
        ).all()
        for payment in payments:
            if _void_approvals(session, payment, user.username, "payee_changed"):
                voided += 1
        result = PayeeChangeOut(
            claim_id=claim_id,
            payee_version=payee.version,
            account_token=payee.account_token,
            verification=payee.verification,
            approvals_voided=voided,
        )
    log_event("payee.changed", claim_id=claim_id, actor=user.username, status=result.verification)
    return result


def view(db: Database, payment_id: str) -> PaymentOut:
    with db.session() as session:
        return _view(session, _get_payment(session, payment_id))


def list_for_claim(db: Database, claim_id: str) -> list[PaymentOut]:
    with db.session() as session:
        get_claim(session, claim_id)
        payments = session.scalars(
            select(PaymentRequest)
            .where(PaymentRequest.claim_id == claim_id)
            .order_by(PaymentRequest.created_at)
        )
        return [_view(session, p) for p in payments]


def _view(session: Session, payment: PaymentRequest) -> PaymentOut:
    claim = get_claim(session, payment.claim_id)
    approvals = session.scalars(
        select(Approval).where(Approval.payment_id == payment.payment_id).order_by(Approval.id)
    )
    executed = session.scalars(
        select(LedgerEntry.id).where(LedgerEntry.payment_id == payment.payment_id)
    ).first()
    excess = max(payment.amount_paise - claim.estimate_paise, 0)
    return PaymentOut(
        payment_id=payment.payment_id,
        claim_id=payment.claim_id,
        amount=str(payment.amount),
        currency=payment.currency,
        status=payment.status.value,
        required_approver_role=payment.required_role,
        requested_by=payment.requested_by,
        policy_clause=payment.policy_clause,
        exceeds_estimate_by=str(paise_to_rupees(excess)),
        hold_reason=payment.hold_reason,
        approvals=[
            ApprovalOut(
                approver=a.approver,
                approver_role=a.approver_role,
                payee_version=a.payee_version,
                valid=a.valid,
                voided_reason=a.voided_reason,
            )
            for a in approvals
        ],
        executed=executed is not None,
    )


def ledger_entries(db: Database, claim_id: str) -> list[LedgerEntry]:
    with db.session() as session:
        return list(
            session.scalars(
                select(LedgerEntry).where(LedgerEntry.claim_id == claim_id).order_by(LedgerEntry.id)
            )
        )


def total_paid(db: Database, claim_id: str) -> Decimal:
    return sum((entry.amount for entry in ledger_entries(db, claim_id)), Decimal("0.00"))
