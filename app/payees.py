"""The payee change workflow (ADR-070, red line 3).

request (adjuster or above) -> out-of-band verification by someone else -> approval or
decline by a senior adjuster or claims manager who is neither. While a change is open,
nothing on the claim is paid (app/payments.py); approving it makes the new version the
payee in force and voids every approval still bound to an older one.

Every step checks the role before anything about the version is read, then takes the
claim lock and decides on what it reads after it, so two racing steps resolve to one
outcome. A refusal changes nothing and is audited in its own transaction. No account
digits, not even the last four, reach a response, an audit row or a log line.
"""

from __future__ import annotations

import hmac
from collections.abc import Callable
from typing import NoReturn

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, payments
from app.claims import PayeeState, get_claim, lock_claim, payee_state, well_formed
from app.db import Database
from app.domain import (
    PAYEE_APPROVAL_ROLES,
    PAYEE_CHANGE_ROLES,
    PAYEE_OPEN_STATUSES,
    PayeeStatus,
    PayeeVerification,
    Role,
    VerificationOutcome,
)
from app.errors import Conflict, DomainError, Forbidden, NotFound
from app.models import Payee, PaymentRequest, User, utcnow
from app.observability import log_event
from app.privacy.tokens import Tokenizer
from app.schemas import (
    PayeeApprovalOut,
    PayeeChangeOut,
    PayeeDeclineOut,
    PayeeHistoryOut,
    PayeeIn,
    VerificationIn,
    VerificationOut,
)

VOID_ON_REQUEST = "payee_changed"  # ADR-049 reads this one (app/fraud/rules.py)
VOID_ON_APPROVAL = "payee_version_superseded"  # ADR-070: not a fraud signal by itself


class _Refused(Exception):
    """Raised inside a step's transaction so it rolls back; the refusal is then audited in
    a transaction of its own (app/audit.py)."""

    def __init__(self, error: DomainError, target: str | None = None) -> None:
        super().__init__(error.code)
        self.error = error
        self.target = target


def _refuse(db: Database, user: User, action: str, claim_id: str, refused: _Refused) -> NoReturn:
    audit.record_denial(
        db,
        actor=user.username,
        action=action,
        reason=refused.error.code,
        claim_id=claim_id,
        target_id=refused.target,
    )
    log_event("payee.refused", claim_id=claim_id, actor=user.username, reason=refused.error.code)
    raise refused.error


def _require(db: Database, user: User, roles: frozenset[Role], action: str, claim_id: str) -> None:
    if Role(user.role) not in roles:
        _refuse(db, user, action, claim_id, _Refused(Forbidden("role")))


def _step[T](
    db: Database, user: User, action: str, claim_id: str, body: Callable[[Session], T]
) -> T:
    """Run one step under the claim lock; a refusal rolls it back and is audited."""
    try:
        with db.session() as session:
            lock_claim(session, claim_id)
            return body(session)
    except _Refused as refused:
        _refuse(db, user, action, claim_id, refused)


def _version(state: PayeeState, number: int) -> Payee:
    payee = state.version(number)
    if payee is None:
        raise _Refused(NotFound("payee_version_not_found"), f"version:{number}")
    return payee


def _target(payee: Payee) -> str:
    return f"version:{payee.version}"


# --- request ---


def request_change(
    db: Database, tokenizer: Tokenizer, claim_id: str, payee_in: PayeeIn, user: User
) -> PayeeChangeOut:
    """Add a version that waits for verification, and void every approval that saw the
    old payee (T06). Refused while another change is open."""
    _require(db, user, PAYEE_CHANGE_ROLES, "payee.change", claim_id)

    def body(session: Session) -> PayeeChangeOut:
        state = payee_state(session, claim_id)
        if state.open is not None:
            raise _Refused(Conflict("payee_change_pending"))
        payee = Payee(
            claim_id=claim_id,
            version=state.next_version,
            account_token=tokenizer.tokenise(session, "financial.account", payee_in.account_number),
            ifsc_token=tokenizer.tokenise(session, "financial.ifsc", payee_in.ifsc),
            holder_token=tokenizer.tokenise(session, "personal.name", payee_in.account_holder),
            verification=PayeeVerification.PENDING_VERIFICATION.value,
            status=PayeeStatus.PENDING_VERIFICATION.value,
            created_by=user.username,
        )
        session.add(payee)
        session.flush()
        audit.record(
            session,
            actor=user.username,
            action="payee.changed",
            claim_id=claim_id,
            target_id=_target(payee),
            reason=_target(payee),
        )
        voided = _void_all(session, claim_id, user, VOID_ON_REQUEST, keep_version=None)
        return PayeeChangeOut(
            claim_id=claim_id,
            payee_version=payee.version,
            account_token=payee.account_token,
            verification=payee.verification,
            status=PayeeStatus.PENDING_VERIFICATION.value,
            approvals_voided=voided,
        )

    result = _step(db, user, "payee.change", claim_id, body)
    log_event("payee.changed", claim_id=claim_id, actor=user.username, status=result.status)
    return result


def _void_all(
    session: Session, claim_id: str, user: User, reason: str, keep_version: int | None
) -> int:
    """Send every approved or held payment of the claim back for approval, unless all its
    valid approvals are bound to keep_version. Returns how many were sent back."""
    voided = 0
    found = session.scalars(
        select(PaymentRequest).where(
            PaymentRequest.claim_id == claim_id, PaymentRequest.status.in_(payments.VOIDABLE)
        )
    ).all()
    for payment in found:
        if keep_version is not None and payments.bound_only_to(session, payment, keep_version):
            continue
        if payments.void_approvals(session, payment, user.username, reason):
            voided += 1
    return voided


# --- verify ---


def verify(
    db: Database,
    tokenizer: Tokenizer,
    claim_id: str,
    version: int,
    check: VerificationIn,
    user: User,
) -> VerificationOut:
    """Record the verifier's out-of-band check. Confirmed needs the last four digits the
    claimant read back to match this version's account."""
    _require(db, user, PAYEE_CHANGE_ROLES, "payee.verify", claim_id)

    def body(session: Session) -> VerificationOut:
        payee = _version(payee_state(session, claim_id), version)
        target = _target(payee)
        if payee.created_by == user.username:
            raise _Refused(Forbidden("self_verification"), target)
        if payee.status != PayeeStatus.PENDING_VERIFICATION:
            raise _Refused(Conflict("payee_change_not_pending_verification"), target)
        confirmed = check.outcome is VerificationOutcome.CONFIRMED
        if confirmed and not _last4_matches(session, tokenizer, payee, check.account_last4):
            raise _Refused(Conflict("account_mismatch"), target)
        payee.status = (
            PayeeStatus.PENDING_APPROVAL if confirmed else PayeeStatus.VERIFICATION_FAILED
        ).value
        payee.verification = (
            PayeeVerification.VERIFIED if confirmed else PayeeVerification.NOT_CONFIRMED
        ).value
        payee.verified_by = user.username
        payee.verification_channel = check.channel.value
        payee.verified_at = utcnow()
        session.flush()
        audit.record(
            session,
            actor=user.username,
            action="payee.verified" if confirmed else "payee.verification_failed",
            claim_id=claim_id,
            target_id=target,
            reason=f"channel:{check.channel.value}",
        )
        return VerificationOut(
            claim_id=claim_id,
            payee_version=payee.version,
            status=payee.status,
            verified_by=user.username,
            verification_channel=check.channel.value,
            # The phone recorded at intake, never a number given with the request.
            contact_token=get_claim(session, claim_id).claimant_phone,
        )

    result = _step(db, user, "payee.verify", claim_id, body)
    if result.status == PayeeStatus.PENDING_APPROVAL:
        log_event("payee.verified", claim_id=claim_id, actor=user.username, status=result.status)
    else:
        log_event(
            "payee.verification_failed",
            claim_id=claim_id,
            actor=user.username,
            status=result.status,
        )
    return result


def _last4_matches(session: Session, tokenizer: Tokenizer, payee: Payee, given: str | None) -> bool:
    """Compared in memory; the account is never returned, stored or logged here."""
    if given is None:
        return False
    digits = "".join(ch for ch in tokenizer.reveal(session, payee.account_token) if ch.isdigit())
    return len(digits) >= 4 and hmac.compare_digest(digits[-4:], given)


# --- approve and decline ---


def _decider_checks(payee: Payee, user: User) -> None:
    """Neither the requester nor the verifier may approve or decline (ADR-070)."""
    if payee.created_by == user.username:
        raise _Refused(Forbidden("self_approval"), _target(payee))
    if payee.verified_by == user.username:
        raise _Refused(Forbidden("verifier_cannot_approve"), _target(payee))


def approve(db: Database, claim_id: str, version: int, user: User) -> PayeeApprovalOut:
    """Make a verified version the payee in force; approvals bound to an older version
    stop counting. Refused while an investigation on the claim is open."""
    _require(db, user, PAYEE_APPROVAL_ROLES, "payee.approve", claim_id)

    def body(session: Session) -> PayeeApprovalOut:
        payee = _version(payee_state(session, claim_id), version)
        target = _target(payee)
        _decider_checks(payee, user)
        if payee.status == PayeeStatus.PENDING_VERIFICATION:
            raise _Refused(Conflict("verification_required"), target)
        if payee.status != PayeeStatus.PENDING_APPROVAL or not well_formed(payee):
            # A row no step wrote (no verifier, say) is never approved into force.
            raise _Refused(Conflict("payee_change_not_pending_approval"), target)
        if payments.open_investigation(session, claim_id):
            raise _Refused(Conflict("open_investigation"), target)
        payee.status = PayeeStatus.APPROVED.value
        payee.approved_by = user.username
        payee.approved_at = utcnow()
        session.flush()
        audit.record(
            session,
            actor=user.username,
            action="payee.change_approved",
            claim_id=claim_id,
            target_id=target,
            reason=target,
        )
        voided = _void_all(session, claim_id, user, VOID_ON_APPROVAL, keep_version=payee.version)
        return PayeeApprovalOut(
            claim_id=claim_id,
            payee_version=payee.version,
            status=payee.status,
            verification=payee.verification,
            approvals_voided=voided,
        )

    result = _step(db, user, "payee.approve", claim_id, body)
    log_event("payee.change_approved", claim_id=claim_id, actor=user.username)
    return result


def decline(db: Database, claim_id: str, version: int, user: User) -> PayeeDeclineOut:
    """Close an open change; the payee in force stays and so do approvals bound to it.
    Allowed while an investigation is open: it moves no money."""
    _require(db, user, PAYEE_APPROVAL_ROLES, "payee.decline", claim_id)

    def body(session: Session) -> PayeeDeclineOut:
        payee = _version(payee_state(session, claim_id), version)
        target = _target(payee)
        _decider_checks(payee, user)
        if payee.status not in PAYEE_OPEN_STATUSES:
            raise _Refused(Conflict("payee_change_not_open"), target)
        payee.status = PayeeStatus.DECLINED.value
        payee.closed_by = user.username
        payee.closed_at = utcnow()
        session.flush()
        audit.record(
            session,
            actor=user.username,
            action="payee.change_declined",
            claim_id=claim_id,
            target_id=target,
            reason=target,
        )
        return PayeeDeclineOut(claim_id=claim_id, payee_version=payee.version, status=payee.status)

    result = _step(db, user, "payee.decline", claim_id, body)
    log_event("payee.change_declined", claim_id=claim_id, actor=user.username)
    return result


# --- history ---


def history(db: Database, claim_id: str) -> list[PayeeHistoryOut]:
    with db.session() as session:
        get_claim(session, claim_id)
        return [
            PayeeHistoryOut(
                payee_version=p.version,
                status=p.status,
                account_token=p.account_token,
                requested_by=p.created_by,
                requested_at=p.created_at,
                verified_by=p.verified_by,
                verification_channel=p.verification_channel,
                verified_at=p.verified_at,
                approved_by=p.approved_by,
                approved_at=p.approved_at,
                declined_by=p.closed_by,
                declined_at=p.closed_at,
            )
            for p in payee_state(session, claim_id).versions
        ]
