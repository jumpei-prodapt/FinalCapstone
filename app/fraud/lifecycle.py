"""What happens to a fraud signal after the check raised it (ADR-155).

- The check runs on its own inside payout execution, every time, under the claim lock and
  after the approval was read; an open signal holds the execution (`open_fraud_signal`),
  as an open case does, except a payee-change signal (its control is the payee workflow).
- An investigator dismisses a signal with a reason code. Separation of duties: nobody who
  proposed or approved a payout on the claim, or requested, verified or approved a payee
  change on it. The dismissal covers later copies of the
  signal (each check stores its candidates again) as long as nothing new backs them.

A signal is open when no case cites it and no dismissal covers it. Nothing here rejects a
claim or changes its status (red line 2); nothing here reads or writes free text.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import NoReturn

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app import audit
from app.claims import lock_claim
from app.db import Database
from app.domain import InvestigationReason, Role, SignalDismissalReason
from app.errors import Conflict, DomainError, Forbidden, NotFound
from app.fraud import service
from app.fraud.models import (
    FraudCheck,
    FraudSignal,
    FraudSignalDismissal,
    FraudSignalLink,
    InvestigationCitation,
)
from app.models import Approval, AuditEvent, Payee, PaymentRequest, User
from app.observability import log_event
from app.privacy.tokens import Tokenizer

DISMISS_ROLES = frozenset({Role.INVESTIGATOR})
HOLD_REASON = "open_fraud_signal"
CHECK_FAILED = "fraud_check_failed"
# Codes that hold payout execution. A payee change before settlement does not: the payee
# workflow is already its control (ADR-070: out-of-band check, a second approver, and the
# voided payout approved again), so a verified and approved change pays. It still refers
# the claim to investigation in the recommendation.
HOLDING = frozenset(InvestigationReason) - {InvestigationReason.PAYEE_CHANGE_BEFORE_SETTLEMENT}

# The claim's own inputs, by kind, and which kinds each rule reads. A new input of a kind
# the rule reads opens a dismissed candidate again; a kind it does not read does not.
DOCUMENT, ESTIMATE, PAYEE = "document", "estimate", "payee"
_OWN_INPUT_KIND = {
    "document.received": DOCUMENT,
    "document.reread": DOCUMENT,
    "estimate.received": ESTIMATE,
    "payee.changed": PAYEE,
}
_ALL_KINDS = frozenset({DOCUMENT, ESTIMATE, PAYEE})
REOPENED_BY: dict[InvestigationReason, frozenset[str]] = {
    InvestigationReason.PHOTO_REUSE: frozenset({DOCUMENT}),
    InvestigationReason.INFLATED_ESTIMATE: frozenset({ESTIMATE}),
    InvestigationReason.PAYEE_CHANGE_BEFORE_SETTLEMENT: frozenset({PAYEE}),
    InvestigationReason.SHARED_BANK_ACCOUNT: frozenset({PAYEE}),
    # The claimant phone is fixed at intake: only a new linked claim opens it again.
    InvestigationReason.SHARED_PHONE: frozenset(),
}


# --- running on its own ---


def payout_hold(session: Session, tokenizer: Tokenizer, claim_id: str, actor: str) -> str | None:
    """Right before execution, claim lock held, approval already read: run the check on the
    state about to be paid (every time, ADR-155) and hold while a holding signal is open.
    Fails closed: a check, or the read of open signals, that raises is rolled back to its
    savepoint and holds with a fixed code, never the exception's text. Returns the hold
    reason or None."""
    try:
        with session.begin_nested():
            service.run_locked(session, tokenizer, claim_id, actor, "execution")
            holding = [s for s in open_signals(session, claim_id) if s.code in HOLDING]
    except Exception:  # noqa: BLE001 - any failure holds the payout (fail closed)
        log_event("fraud.check_failed", claim_id=claim_id, actor=actor)
        return CHECK_FAILED
    return HOLD_REASON if holding else None


# --- which signals are open ---


@dataclass(frozen=True)
class _Signal:
    signal_id: str
    code: InvestigationReason
    read_seq: int | None
    links: frozenset[str]


def _claim_signals(session: Session, claim_id: str) -> list[_Signal]:
    rows = session.execute(
        select(FraudSignal.signal_id, FraudSignal.code, FraudCheck.read_seq)
        .join(FraudCheck, FraudCheck.check_id == FraudSignal.check_id)
        .where(FraudSignal.claim_id == claim_id)
        .order_by(FraudCheck.id, FraudSignal.position)
    ).all()
    links: dict[str, set[str]] = {str(row.signal_id): set() for row in rows}
    if links:
        for link in session.execute(
            select(FraudSignalLink.signal_id, FraudSignalLink.linked_claim_id).where(
                FraudSignalLink.signal_id.in_(list(links))
            )
        ):
            links[str(link.signal_id)].add(str(link.linked_claim_id))
    return [
        _Signal(
            signal_id=str(row.signal_id),
            code=InvestigationReason(row.code),
            read_seq=None if row.read_seq is None else int(row.read_seq),
            links=frozenset(links[str(row.signal_id)]),
        )
        for row in rows
    ]


def _own_inputs(session: Session, claim_id: str) -> list[tuple[int, str]]:
    rows = session.execute(
        select(AuditEvent.id, AuditEvent.action).where(
            AuditEvent.claim_id == claim_id,
            AuditEvent.action.in_(list(_OWN_INPUT_KIND)),
            AuditEvent.outcome == audit.ALLOWED,
        )
    ).all()
    return [(int(row.id), _OWN_INPUT_KIND[str(row.action)]) for row in rows]


def covers(dismissed: _Signal, other: _Signal, inputs: Iterable[tuple[int, str]]) -> bool:
    """Whether a dismissal of `dismissed` also covers `other` (ADR-155 option 3A): the same
    code, no claim linked that the dismissed one did not link, and no input of the kind the
    rule reads arrived on the claim between the two checks' read points."""
    if other.signal_id == dismissed.signal_id:
        return True
    if other.code != dismissed.code or not other.links <= dismissed.links:
        return False
    if dismissed.read_seq is None or other.read_seq is None:
        return False
    low, high = sorted((dismissed.read_seq, other.read_seq))
    kinds = REOPENED_BY.get(other.code, _ALL_KINDS)
    return not any(low < seq <= high and kind in kinds for seq, kind in inputs)


def open_signal_ids(session: Session, claim_id: str) -> list[str]:
    """The ids of the claim's open signals, oldest first."""
    return [signal.signal_id for signal in open_signals(session, claim_id)]


def open_signals(session: Session, claim_id: str) -> list[_Signal]:
    """The claim's open signals, oldest first: cited by no case, covered by no dismissal.
    Every check's signals count, not only the latest (owner, 2026-12-13): a candidate a
    later check no longer raises stays open until a person acts on it."""
    signals = _claim_signals(session, claim_id)
    if not signals:
        return []
    cited = set(
        session.scalars(
            select(InvestigationCitation.signal_id).where(
                InvestigationCitation.claim_id == claim_id
            )
        )
    )
    dismissed_ids = set(
        session.scalars(
            select(FraudSignalDismissal.signal_id).where(FraudSignalDismissal.claim_id == claim_id)
        )
    )
    by_id = {signal.signal_id: signal for signal in signals}
    dismissed = [by_id[signal_id] for signal_id in dismissed_ids if signal_id in by_id]
    inputs = _own_inputs(session, claim_id) if dismissed else []
    return [
        signal
        for signal in signals
        if signal.signal_id not in cited
        and not any(covers(done, signal, inputs) for done in dismissed)
    ]


# --- dismissing ---


def handled_payout(session: Session, claim_id: str, username: str) -> bool:
    """Whether `username` requested or approved a payout on the claim, or requested,
    verified or approved a payee change on it. Who clears a candidate must not be who
    moved the claim's money or its destination (read under the claim lock, so no such
    step can land between this read and the dismissal)."""
    payout = session.scalars(
        select(PaymentRequest.payment_id)
        .outerjoin(Approval, Approval.payment_id == PaymentRequest.payment_id)
        .where(
            PaymentRequest.claim_id == claim_id,
            or_(PaymentRequest.requested_by == username, Approval.approver == username),
        )
        .limit(1)
    ).first()
    if payout is not None:
        return True
    payee_step = session.scalars(
        select(Payee.id)
        .where(
            Payee.claim_id == claim_id,
            or_(
                and_(Payee.version > 1, Payee.created_by == username),
                Payee.verified_by == username,
                Payee.approved_by == username,
            ),
        )
        .limit(1)
    ).first()
    return payee_step is not None


def refuse(
    db: Database, user: User, action: str, claim_id: str, target_id: str | None, error: DomainError
) -> NoReturn:
    """Audit the refusal in its own transaction, log it, raise it."""
    audit.record_denial(
        db,
        actor=user.username,
        action=action,
        reason=error.code,
        claim_id=claim_id,
        target_id=target_id,
    )
    log_event(
        "access.denied", actor=user.username, reason=error.code, stage=action, claim_id=claim_id
    )
    raise error


def authorise(db: Database, user: User, action: str, claim_id: str, target_id: str) -> None:
    """The role, before anything about the claim is read."""
    if Role(user.role) not in DISMISS_ROLES:
        refuse(db, user, action, claim_id, target_id, Forbidden("role"))


class Refused(Exception):
    """A refusal found inside the transaction: rolled back, then audited by refuse()."""

    def __init__(self, error: DomainError) -> None:
        self.error = error


def dismiss(
    db: Database, claim_id: str, signal_id: str, reason: SignalDismissalReason, user: User
) -> list[str]:
    """Dismiss an open signal of this claim. 404 signal_not_found, 409 signal_cited (close
    its case instead), 409 signal_not_open (already covered). Returns the open signals left."""
    action = "fraud.signal_dismiss"
    authorise(db, user, action, claim_id, signal_id)
    try:
        with db.session() as session:
            lock_claim(session, claim_id)
            if handled_payout(session, claim_id, user.username):
                raise Refused(Forbidden("separation_of_duties"))
            found = session.scalars(
                select(FraudSignal.signal_id).where(
                    FraudSignal.signal_id == signal_id, FraudSignal.claim_id == claim_id
                )
            ).first()
            if found is None:
                raise Refused(NotFound("signal_not_found"))
            cited = session.scalars(
                select(InvestigationCitation.case_id).where(
                    InvestigationCitation.signal_id == signal_id
                )
            ).first()
            if cited is not None:
                raise Refused(Conflict("signal_cited"))
            if signal_id not in open_signal_ids(session, claim_id):
                raise Refused(Conflict("signal_not_open"))
            record_dismissal(session, claim_id, signal_id, reason, user.username)
            remaining = open_signal_ids(session, claim_id)
    except Refused as refused:
        refuse(db, user, action, claim_id, signal_id, refused.error)
    log_event("fraud.signal_dismissed", claim_id=claim_id, actor=user.username, reason=reason.value)
    return remaining


def record_dismissal(
    session: Session,
    claim_id: str,
    signal_id: str,
    reason: SignalDismissalReason,
    actor: str,
    case_id: str | None = None,
) -> None:
    """Store and audit a dismissal in the caller's transaction (once per signal)."""
    existing = session.get(FraudSignalDismissal, signal_id)
    if existing is not None:
        return
    session.add(
        FraudSignalDismissal(
            signal_id=signal_id,
            claim_id=claim_id,
            reason_code=reason,
            dismissed_by=actor,
            case_id=case_id,
        )
    )
    session.flush()
    audit.record(
        session,
        actor=actor,
        action="fraud.signal_dismissed",
        claim_id=claim_id,
        target_id=signal_id,
        reason=reason.value,
    )
