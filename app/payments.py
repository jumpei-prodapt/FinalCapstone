"""Payouts and payee changes through a controlled workflow (red line 3).

propose -> approve (authority limit, no self-approval; the approval carries a keyed MAC over
every payment term, the exact payee and the approver's identity) -> execute (re-reads state:
an open investigation holds; the approval must still match the terms and payee, and its
approver must still be active and hold the authority; an approval that no longer stands is
voided and the payment goes back for approval; then the fraud check runs and an open
signal holds, ADR-155).

A payout above the claim's reserve needs a reason code (ADR-063): the reserve and the code
are fixed on the payment when it is proposed and bound into every approval.

The authority limit, the routing and the reserve apply to the claim's committed total, not
to one payment (ADR-166): splitting a payout does not split the controls. The total is read
under the claim lock at proposal (reserve, routing) and at approval (authority).

Every change that can move money starts by locking the claim (app.claims.lock_claim), so
decisions are taken on the latest state and cannot interleave. Status changes are also
compare-and-set, and the ledger's unique payment_id makes execution idempotent. Every step
is audited. Roles are checked before anything about the payment is read, so excluded roles
learn nothing about which payments exist or what state they are in.
"""

from __future__ import annotations

import hmac
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy import ColumnElement, exists, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit, idempotency
from app.claims import get_claim, known_values, lock_claim, payee_in_force, payee_state
from app.db import Database
from app.domain import (
    APPROVER_ROLES,
    PAYEE_CLOSED_STATUSES,
    PAYMENT_REQUESTER_ROLES,
    InvestigationStatus,
    PaymentStatus,
    Role,
    can_approve,
    required_approver_role,
)
from app.errors import Conflict, Forbidden, NotFound
from app.fraud import lifecycle as fraud_lifecycle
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
from app.privacy.free_text import tokenise_free_text
from app.privacy.tokens import Tokenizer
from app.schemas import ApprovalOut, PaymentOut, PaymentProposalIn

VOIDABLE = (PaymentStatus.APPROVED, PaymentStatus.HELD)
# Who asked for a proposal: the payments route, or the copilot's propose_payment tool on
# a person's behalf (ADR-075). Set by our code, never by a request or a model.
PROPOSER_API = "api"
PROPOSER_COPILOT = "copilot"
_PROPOSERS = frozenset({PROPOSER_API, PROPOSER_COPILOT})
_EXECUTABLE = (PaymentStatus.APPROVED, PaymentStatus.HELD)
# ADR-166: a payment in any other status can still be paid, so it counts toward the claim's
# committed total. Nothing sets either status yet; a voided approval returns to proposed.
NOT_COMMITTED = (PaymentStatus.REJECTED, PaymentStatus.REVERSED)


class _ExcessReasonRequired(Exception):
    """Raised inside the proposal's transaction so that it rolls back before the refusal
    is audited in a transaction of its own (app/audit.py)."""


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


def _refuse_state(db: Database, user: User, claim_id: str, payment_id: str) -> Conflict:
    """A state refusal is audited like the others (ADR-143): the denial in its own
    transaction, after the refused one rolled back."""
    reason = "payment_not_awaiting_approval"
    audit.record_denial(
        db,
        actor=user.username,
        action="payment.approve",
        reason=reason,
        claim_id=claim_id,
        target_id=payment_id,
    )
    log_event(
        "payment.refused",
        claim_id=claim_id,
        payment_id=payment_id,
        actor=user.username,
        reason=reason,
    )
    return Conflict(reason)


def _replayed(event: str, claim_id: str, payment_id: str, user: User) -> None:
    """A replay changes nothing and returns the first result: logged, ids only, never
    audited (ADR-143: the audit log is every state change and every refusal)."""
    log_event(event, claim_id=claim_id, payment_id=payment_id, actor=user.username)


class _AuthorityLimit(Exception):
    """Raised under the claim lock in _approve: the approver's limit does not cover the
    claim's committed total (ADR-166). Rolled back, then audited like the first look."""


class _NotAwaitingApproval(Exception):
    """The compare-and-set in _approve lost: the payment left `proposed` since it was read."""


def _get_payment(session: Session, payment_id: str) -> PaymentRequest:
    payment = session.scalars(
        select(PaymentRequest).where(PaymentRequest.payment_id == payment_id)
    ).first()
    if payment is None:
        raise NotFound("payment_not_found")
    return payment


def committed_paise(session: Session, claim_id: str) -> int:
    """ADR-166: the sum of the claim's payments that can still be paid (every status but
    rejected and reversed). Read it after lock_claim, so no proposal lands in between."""
    total = session.scalar(
        select(func.coalesce(func.sum(PaymentRequest.amount_paise), 0)).where(
            PaymentRequest.claim_id == claim_id,
            PaymentRequest.status.not_in(list(NOT_COMMITTED)),
        )
    )
    return int(total or 0)


# --- what an approval binds to ---


def approval_mac(
    tokenizer: Tokenizer, payment: PaymentRequest, payee: Payee, approver: str, approver_role: str
) -> str:
    """Every term of the payment, the exact payee and who approved it, under a keyed MAC."""
    bound = {
        "payment_id": payment.payment_id,
        "claim_id": payment.claim_id,
        "amount_paise": payment.amount_paise,
        "currency": payment.currency,
        "policy_clause": payment.policy_clause,
        "reason": payment.reason,
        "requested_by": payment.requested_by,
        # ADR-063: what the payment was judged against when proposed.
        "reserve_paise": payment.reserve_paise,
        "excess_reason_code": (
            None if payment.excess_reason_code is None else payment.excess_reason_code.value
        ),
        "payee_claim_id": payee.claim_id,
        "payee_version": payee.version,
        "payee_account": payee.account_token,
        "payee_ifsc": payee.ifsc_token,
        "payee_holder": payee.holder_token,
        "approver": approver,
        "approver_role": approver_role,
    }
    return tokenizer.mac(idempotency.canonical(bound))


def approval_matches(
    approval: Approval,
    payment: PaymentRequest,
    *,
    payee_version: int,
    current_mac: str,
    approver: User | None,
) -> bool:
    """Re-checked at execution, independently of how the approval was granted: it must be
    valid, bound to the current terms, payee and approver (current_mac is the MAC of the
    current payment and payee with the approval's own approver fields), from someone other
    than the requester, and its approver must still be active and hold the authority."""
    return (
        approval.valid
        and approval.amount_paise == payment.amount_paise
        and approval.payee_version == payee_version
        and hmac.compare_digest(approval.terms_mac, current_mac)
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
    approvals = session.scalars(
        select(Approval).where(Approval.payment_id == payment.payment_id, Approval.valid.is_(True))
    ).all()
    for approval in approvals:
        # FOR SHARE on PostgreSQL: a revocation waits until this execution has finished.
        approver = session.scalars(
            select(User).where(User.username == approval.approver).with_for_update(read=True)
        ).first()
        current = approval_mac(tokenizer, payment, payee, approval.approver, approval.approver_role)
        if approval_matches(
            approval,
            payment,
            payee_version=payee.version,
            current_mac=current,
            approver=approver,
        ):
            return approval
    return None


# --- state changes ---


def _transition(
    session: Session,
    payment: PaymentRequest,
    allowed_from: Iterable[PaymentStatus],
    to: PaymentStatus,
    *,
    hold_reason: str | None = None,
    guards: Iterable[ColumnElement[bool]] = (),
) -> bool:
    """Compare-and-set: change the status only if it is still one of allowed_from in the
    database (and every guard still holds). Returns whether it changed; the object is
    refreshed either way."""
    changed = session.execute(
        update(PaymentRequest)
        .where(
            PaymentRequest.payment_id == payment.payment_id,
            PaymentRequest.status.in_(list(allowed_from)),
            *guards,
        )
        .values(status=to, hold_reason=hold_reason)
        .returning(PaymentRequest.payment_id)
        .execution_options(synchronize_session=False)
    ).first()
    session.refresh(payment)
    return changed is not None


# The columns approval_mac binds, besides payment_id and the approver fields (which the
# approval row carries). _bound_terms turns them into conditions on the paying update;
# tests/integration/test_payout_bound_terms.py checks that the two lists stay the same.
BOUND_PAYMENT_COLUMNS = (
    PaymentRequest.claim_id,
    PaymentRequest.amount_paise,
    PaymentRequest.currency,
    PaymentRequest.policy_clause,
    PaymentRequest.reason,
    PaymentRequest.requested_by,
    PaymentRequest.reserve_paise,
    PaymentRequest.excess_reason_code,
)
BOUND_PAYEE_COLUMNS = {
    "payee_claim_id": Payee.claim_id,
    "payee_version": Payee.version,
    "payee_account": Payee.account_token,
    "payee_ifsc": Payee.ifsc_token,
    "payee_holder": Payee.holder_token,
}


def _bound_terms(
    payment: PaymentRequest, payee: Payee, approval: Approval
) -> list[ColumnElement[bool]]:
    """What the approval MAC was checked against, as conditions on the paying update (W68):
    the payment's bound columns, the exact payee version with no newer one except a closed
    change (payee versions are only ever added, so an edited or a newer version is
    refused) and the approval
    itself, still valid with the approver, role and MAC that were checked. The update then
    pays only what was checked, even if a writer skipped the claim lock in between. On
    PostgreSQL the payee and approval conditions are read as of the statement's start
    (W70); the claim lock is what serialises those writers."""
    return [
        *(
            column.is_not_distinct_from(getattr(payment, column.key))
            for column in BOUND_PAYMENT_COLUMNS
        ),
        # No newer version that could be or become in force: only a closed change
        # (verification failed, declined) may follow the paid version (ADR-070).
        ~exists().where(
            Payee.claim_id == payee.claim_id,
            Payee.version > payee.version,
            or_(
                Payee.status.is_(None),
                Payee.status.not_in([status.value for status in PAYEE_CLOSED_STATUSES]),
            ),
        ),
        exists().where(
            *(column == getattr(payee, column.key) for column in BOUND_PAYEE_COLUMNS.values())
        ),
        exists().where(
            Approval.id == approval.id,
            Approval.payment_id == payment.payment_id,
            Approval.valid.is_(True),
            Approval.approver == approval.approver,
            Approval.approver_role == approval.approver_role,
            Approval.terms_mac == approval.terms_mac,
        ),
    ]


def void_approvals(session: Session, payment: PaymentRequest, actor: str, reason: str) -> bool:
    """Send an approved or held payment back for approval; its approvals stop counting."""
    if not _transition(session, payment, VOIDABLE, PaymentStatus.PROPOSED):
        return False  # paid (or already re-opened): nothing to void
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


def bound_only_to(session: Session, payment: PaymentRequest, payee_version: int) -> bool:
    """Whether every valid approval of the payment is bound to this payee version."""
    versions = set(
        session.scalars(
            select(Approval.payee_version).where(
                Approval.payment_id == payment.payment_id, Approval.valid.is_(True)
            )
        )
    )
    return versions == {payee_version}


def open_investigation(session: Session, claim_id: str) -> bool:
    found = session.scalars(
        select(InvestigationCase.case_id).where(
            InvestigationCase.claim_id == claim_id,
            InvestigationCase.status == InvestigationStatus.OPEN.value,
        )
    ).first()
    return found is not None


# --- workflow steps ---


def propose(
    db: Database,
    tokenizer: Tokenizer,
    claim_id: str,
    proposal: PaymentProposalIn,
    key: str,
    user: User,
    *,
    proposer: str = PROPOSER_API,
) -> tuple[str, bool]:
    """Propose a payout as `user`. A proposal made through the copilot also writes
    `copilot.payment_proposed` in the same transaction as `payment.requested`, so the
    payout and both audit rows are stored together or not at all."""
    if proposer not in _PROPOSERS:
        raise ValueError("unknown proposer")
    if Role(user.role) not in PAYMENT_REQUESTER_ROLES:
        raise _deny(db, user, "payment.request", "role", claim_id, None)
    request = idempotency.Request(
        tokenizer, f"payments:{claim_id}:{user.username}", key, proposal.model_dump(mode="json")
    )
    amount_paise = rupees_to_paise(proposal.amount)
    code = proposal.excess_reason_code
    try:
        with db.session() as session:
            # The claim lock first: the reserve read here is the one fixed on the payment,
            # and no recalculation can land between the check and the insert (ADR-063).
            claim = lock_claim(session, claim_id)
            existing = request.lookup(session)
            if existing is not None:
                _replayed("payment.request_replayed", claim_id, existing, user)
                return existing, False
            reserve_paise = claim.reserve_paise
            # ADR-166: the reserve and the route are judged on the committed total.
            total_paise = committed_paise(session, claim_id) + amount_paise
            if reserve_paise is not None and total_paise > reserve_paise and code is None:
                raise _ExcessReasonRequired
            payment_id = str(uuid.uuid4())
            required = required_approver_role(paise_to_rupees(total_paise))
            session.add(
                PaymentRequest(
                    payment_id=payment_id,
                    claim_id=claim_id,
                    amount_paise=amount_paise,
                    currency="INR",
                    # The claim's own values and every recognised value become tokens; if
                    # recognition fails, RecognitionFailed (422) stores nothing (ADR-031).
                    reason=tokenise_free_text(
                        session,
                        tokenizer,
                        proposal.reason,
                        known_values(session, tokenizer, claim_id),
                        stage="payment.reason",
                    ),
                    policy_clause=proposal.policy_clause,
                    status=PaymentStatus.PROPOSED,
                    requested_by=user.username,
                    required_role=required.value,
                    reserve_paise=reserve_paise,
                    excess_reason_code=code,
                )
            )
            session.flush()
            request.remember(session, payment_id)
            route = f"route:{required.value}"
            audit.record(
                session,
                actor=user.username,
                action="payment.requested",
                claim_id=claim_id,
                target_id=payment_id,
                reason=route if code is None else f"{route};excess:{code.value}",
            )
            if proposer == PROPOSER_COPILOT:
                audit.record(
                    session,
                    actor=user.username,
                    action="copilot.payment_proposed",
                    claim_id=claim_id,
                    target_id=payment_id,
                )
    except _ExcessReasonRequired:
        # Nothing was stored; the refusal is audited like the other payout controls.
        audit.record_denial(
            db,
            actor=user.username,
            action="payment.request",
            reason="excess_reason_required",
            claim_id=claim_id,
        )
        log_event(
            "payment.refused",
            claim_id=claim_id,
            actor=user.username,
            reason="excess_reason_required",
        )
        raise Conflict("excess_reason_required") from None
    except IntegrityError:
        with db.session() as session:
            existing = request.lookup(session)
        if existing is None:
            raise
        _replayed("payment.request_replayed", claim_id, existing, user)
        return existing, False
    log_event(
        "payment.requested",
        claim_id=claim_id,
        payment_id=payment_id,
        actor=user.username,
        required_role=required.value,
        reason=(
            "no_reserve"
            if reserve_paise is None
            else "above_reserve"
            if total_paise > reserve_paise
            else "within_reserve"
        ),
    )
    return payment_id, True


def approve(db: Database, tokenizer: Tokenizer, payment_id: str, user: User) -> None:
    if Role(user.role) not in APPROVER_ROLES:
        raise _deny(db, user, "payment.approve", "role", None, payment_id)
    with db.session() as session:
        payment = _get_payment(session, payment_id)
        claim_id = payment.claim_id
        amount = payment.amount
        requested_by = payment.requested_by
        status = payment.status
    # Who may approve before whether it can be (ADR-143, as the payee steps do): a stale
    # press by the requester or an approver under the limit is refused for that reason.
    # Requester and amount never change after a proposal; the status read here is only a
    # first look, and the locked compare-and-set in _approve decides.
    if user.username == requested_by:
        raise _deny(db, user, "payment.approve", "self_approval", claim_id, payment_id)
    if not can_approve(Role(user.role), amount):
        raise _deny(db, user, "payment.approve", "authority_limit", claim_id, payment_id)
    if status != PaymentStatus.PROPOSED:
        raise _refuse_state(db, user, claim_id, payment_id)
    try:
        _approve(db, tokenizer, claim_id, payment_id, user)
    except _AuthorityLimit:
        raise _deny(db, user, "payment.approve", "authority_limit", claim_id, payment_id) from None
    except _NotAwaitingApproval:
        raise _refuse_state(db, user, claim_id, payment_id) from None
    except _ExcessReasonRequired:
        # Terms that no longer hold together (above the stored reserve with no code, say
        # after the code was cleared and the approval voided) are never approved again.
        raise Conflict(
            _deny(db, user, "payment.approve", "excess_reason_required", claim_id, payment_id).code
        ) from None
    log_event("payment.approved", claim_id=claim_id, payment_id=payment_id, actor=user.username)


def _excess_code_missing(payment: PaymentRequest) -> bool:
    """ADR-063 on the stored terms: above the reserve fixed at proposal needs a code."""
    return (
        payment.reserve_paise is not None
        and payment.amount_paise > payment.reserve_paise
        and payment.excess_reason_code is None
    )


def _approve(
    db: Database, tokenizer: Tokenizer, claim_id: str, payment_id: str, user: User
) -> None:
    with db.session() as session:
        lock_claim(session, claim_id)
        payment = _get_payment(session, payment_id)
        if _excess_code_missing(payment):
            raise _ExcessReasonRequired
        # ADR-166: the limit covers the claim's committed total, this payment included,
        # read under the lock (who may approve, before whether it can be: ADR-143).
        if not can_approve(Role(user.role), paise_to_rupees(committed_paise(session, claim_id))):
            raise _AuthorityLimit
        if not _transition(session, payment, [PaymentStatus.PROPOSED], PaymentStatus.APPROVED):
            raise _NotAwaitingApproval
        # Bound to the payee in force (ADR-070): an open change is not, until approved.
        payee = payee_in_force(session, claim_id)
        session.add(
            Approval(
                payment_id=payment_id,
                approver=user.username,
                approver_role=user.role,
                amount_paise=payment.amount_paise,
                payee_version=payee.version,
                terms_mac=approval_mac(tokenizer, payment, payee, user.username, user.role),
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


def execute(db: Database, tokenizer: Tokenizer, payment_id: str, user: User) -> ExecutionResult:
    if Role(user.role) != Role.SETTLEMENT_SERVICE:
        raise _deny(db, user, "payment.execute", "role", None, payment_id)
    with db.session() as session:
        claim_id = _get_payment(session, payment_id).claim_id
    try:
        return _execute(db, tokenizer, claim_id, payment_id, user)
    except IntegrityError:
        # Only a ledger row for this payment means another execution won; anything else
        # is a real error and goes to the generic handler.
        with db.session() as session:
            paid = session.scalars(
                select(LedgerEntry.id).where(LedgerEntry.payment_id == payment_id)
            ).first()
        if paid is None:
            raise
        _replayed("payment.execute_replayed", claim_id, payment_id, user)
        return ExecutionResult(payment_id, PaymentStatus.PAID, None)


def _hold(session: Session, payment: PaymentRequest, user: User, reason: str) -> bool:
    """Hold an executable payment, audited. False when its state changed meanwhile."""
    if not _transition(session, payment, _EXECUTABLE, PaymentStatus.HELD, hold_reason=reason):
        return False
    audit.record(
        session,
        actor=user.username,
        action="payment.held",
        claim_id=payment.claim_id,
        target_id=payment.payment_id,
        reason=reason,
    )
    log_event(
        "payment.held", claim_id=payment.claim_id, payment_id=payment.payment_id, reason=reason
    )
    return True


def _execute(
    db: Database, tokenizer: Tokenizer, claim_id: str, payment_id: str, user: User
) -> ExecutionResult:
    with db.session() as session:
        lock_claim(session, claim_id)
        payment = _get_payment(session, payment_id)
        if payment.status == PaymentStatus.PAID:
            _replayed("payment.execute_replayed", claim_id, payment_id, user)
            return ExecutionResult(payment_id, PaymentStatus.PAID, None)
        reason = "approval_required"
        if payment.status in _EXECUTABLE:
            payees = payee_state(session, claim_id)
            if open_investigation(session, claim_id):
                if _hold(session, payment, user, "open_investigation"):
                    return ExecutionResult(payment_id, PaymentStatus.HELD, "open_investigation")
                reason = "state_changed"
            elif payees.open is not None:
                # A payee change is open (ADR-070): nothing on the claim is paid until it
                # is approved or closed. The payment and its approvals stay as they are.
                reason = "payee_change_pending"
            elif (
                payees.consistent
                and (payee := payees.in_force) is not None
                and (approval := _valid_approval(session, tokenizer, payment, payee)) is not None
            ):
                # ADR-155: the fraud check runs on the state about to be paid, after the
                # approval was read (its audit rows come last), and an open signal holds.
                hold = fraud_lifecycle.payout_hold(session, tokenizer, claim_id, user.username)
                if hold is not None:
                    if _hold(session, payment, user, hold):
                        return ExecutionResult(payment_id, PaymentStatus.HELD, hold)
                    reason = "state_changed"
                elif _transition(
                    session,
                    payment,
                    _EXECUTABLE,
                    PaymentStatus.PAID,
                    guards=_bound_terms(payment, payee, approval),
                ):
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
                else:
                    reason = "state_changed"
            else:
                # The approval no longer stands (approver revoked or demoted, terms or payee
                # changed, payee rows no step wrote): void it so the payment can be
                # approved again.
                void_approvals(session, payment, user.username, "approval_no_longer_valid")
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


# --- views ---


def with_execution(session: Session, *criteria: Any) -> list[tuple[PaymentRequest, bool]]:
    """Payments and whether each has a ledger entry, read in one statement so status and
    execution always come from the same moment."""
    executed = exists().where(LedgerEntry.payment_id == PaymentRequest.payment_id)
    rows = session.execute(
        select(PaymentRequest, executed.label("executed"))
        .where(*criteria)
        .order_by(PaymentRequest.created_at)
    ).all()
    return [(row[0], bool(row[1])) for row in rows]


def view(db: Database, payment_id: str) -> PaymentOut:
    with db.session() as session:
        rows = with_execution(session, PaymentRequest.payment_id == payment_id)
        if not rows:
            raise NotFound("payment_not_found")
        payment, executed = rows[0]
        return _view(session, payment, executed)


def list_for_claim(db: Database, claim_id: str) -> list[PaymentOut]:
    with db.session() as session:
        get_claim(session, claim_id)
        rows = with_execution(session, PaymentRequest.claim_id == claim_id)
        return [_view(session, payment, executed) for payment, executed in rows]


def _view(session: Session, payment: PaymentRequest, executed: bool) -> PaymentOut:
    claim = get_claim(session, payment.claim_id)
    approvals = session.scalars(
        select(Approval).where(Approval.payment_id == payment.payment_id).order_by(Approval.id)
    )
    excess = max(payment.amount_paise - claim.estimate_paise, 0)
    # ADR-063: against the reserve fixed on the payment, not the claim's current one.
    reserve = payment.reserve_paise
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
        reserve=None if reserve is None else str(paise_to_rupees(reserve)),
        exceeds_reserve_by=(
            None
            if reserve is None
            else str(paise_to_rupees(max(payment.amount_paise - reserve, 0)))
        ),
        excess_reason_code=(
            None if payment.excess_reason_code is None else payment.excess_reason_code.value
        ),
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
        executed=executed,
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
