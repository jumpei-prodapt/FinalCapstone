"""Market rates, estimates, the fraud check and citing a signal (ADR-049, ADR-050).

Authorisation is decided here, on every call; every allowed step is audited in its own
business transaction and every refusal in a separate one (app/audit.py). Logs carry
constant event names and allow-listed fields only.
"""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit, idempotency
from app.claims import get_claim, known_values
from app.db import Database
from app.domain import DocumentWarningCode, InvestigationReason, Role
from app.errors import Conflict, Forbidden, NotFound
from app.fraud import rules
from app.fraud.models import (
    Estimate,
    EstimateItem,
    FraudCheck,
    FraudSignal,
    FraudSignalLink,
    InvestigationCitation,
    RepairRate,
    RepairRateSet,
)
from app.fraud.schemas import (
    EstimateIn,
    EstimateOut,
    FraudCheckOut,
    FraudSignalOut,
    RepairRatesIn,
    RepairRatesOut,
)
from app.models import (
    Approval,
    Claim,
    Document,
    DocumentWarning,
    PaymentRequest,
    User,
    rupees_to_paise,
)
from app.observability import log_event
from app.privacy.free_text import tokenise_free_text
from app.privacy.tokens import Tokenizer

RATES_ROLES = frozenset({Role.CLAIMS_MANAGER})
ESTIMATE_ROLES = frozenset(
    {Role.INTAKE_AGENT, Role.ADJUSTER, Role.SENIOR_ADJUSTER, Role.CLAIMS_MANAGER}
)
CHECK_ROLES = frozenset(
    {Role.ADJUSTER, Role.SENIOR_ADJUSTER, Role.CLAIMS_MANAGER, Role.INVESTIGATOR}
)
ESTIMATE_SCOPE = "estimates"
_TEXT_MAX = 2000  # tokens are longer than the values they replace


def _authorise(
    db: Database, user: User, allowed: frozenset[Role], action: str, claim_id: str | None
) -> None:
    if Role(user.role) not in allowed:
        audit.record_denial(
            db, actor=user.username, action=action, reason="role", claim_id=claim_id
        )
        log_event("access.denied", actor=user.username, reason="role", stage=action)
        raise Forbidden("role")


# --- market rates ---


def load_rates(
    db: Database, tokenizer: Tokenizer, body: RepairRatesIn, user: User
) -> RepairRatesOut:
    """Store a version of the market rates; it becomes the one in use. The same version
    sent again with the same rates is a replay (200); with other rates, a conflict."""
    _authorise(db, user, RATES_ROLES, "repair_rates.load", None)
    rates = {rules.item_key(name): rupees_to_paise(amount) for name, amount in body.rates.items()}
    content_mac = tokenizer.mac(idempotency.canonical(sorted(rates.items())))
    try:
        with db.session() as session:
            existing = session.scalars(
                select(RepairRateSet).where(RepairRateSet.version == body.version)
            ).first()
            if existing is not None:
                if existing.content_mac != content_mac:
                    raise Conflict("rate_version_exists")
                created = False
            else:
                rate_set = RepairRateSet(
                    version=body.version, content_mac=content_mac, loaded_by=user.username
                )
                session.add(rate_set)
                session.flush()
                session.add_all(
                    RepairRate(rate_set_id=rate_set.id, item=item, amount_paise=paise)
                    for item, paise in sorted(rates.items())
                )
                audit.record(
                    session,
                    actor=user.username,
                    action="repair_rates.loaded",
                    target_id=str(rate_set.id),
                    reason=body.version,
                )
                created = True
    except IntegrityError:
        # The same version loaded at the same moment by another request.
        raise Conflict("rate_version_exists") from None
    log_event(
        "repair_rates.loaded", actor=user.username, status="created" if created else "replayed"
    )
    return RepairRatesOut(version=body.version, items=len(rates), created=created)


def _current_rates(session: Session) -> tuple[int | None, dict[str, int]]:
    rate_set_id = session.scalar(select(func.max(RepairRateSet.id)))
    if rate_set_id is None:
        return None, {}
    rows = session.execute(
        select(RepairRate.item, RepairRate.amount_paise).where(
            RepairRate.rate_set_id == rate_set_id
        )
    ).all()
    return int(rate_set_id), {str(row.item): int(row.amount_paise) for row in rows}


# --- estimates ---


def submit_estimate(
    db: Database, tokenizer: Tokenizer, claim_id: str, body: EstimateIn, key: str, user: User
) -> EstimateOut:
    """Store a garage's estimate once per idempotency key. The garage name and the item
    names are untrusted text: tokenised like any free text, or refused (422, ADR-031)."""
    _authorise(db, user, ESTIMATE_ROLES, "estimate.submit", claim_id)
    request = idempotency.Request(
        tokenizer, f"{ESTIMATE_SCOPE}:{user.username}:{claim_id}", key, body.model_dump(mode="json")
    )
    try:
        with db.session() as session:
            get_claim(session, claim_id)
            existing = request.lookup(session)
            if existing is not None:
                estimate = _estimate(session, existing)
                created = False
            else:
                estimate = _store_estimate(session, tokenizer, claim_id, body, user)
                request.remember(session, estimate.estimate_id)
                audit.record(
                    session,
                    actor=user.username,
                    action="estimate.received",
                    claim_id=claim_id,
                    target_id=estimate.estimate_id,
                )
                created = True
            result = EstimateOut(
                estimate_id=estimate.estimate_id,
                claim_id=claim_id,
                garage_id=estimate.garage_id,
                created=created,
            )
    except IntegrityError:
        # A racing identical resend landed first: answer with its result.
        with db.session() as session:
            replay = request.lookup(session)
            if replay is None:
                raise
            estimate = _estimate(session, replay)
            result = EstimateOut(
                estimate_id=estimate.estimate_id,
                claim_id=claim_id,
                garage_id=estimate.garage_id,
                created=False,
            )
    log_event(
        "estimate.received",
        claim_id=claim_id,
        actor=user.username,
        status="created" if result.created else "replayed",
    )
    return result


def _estimate(session: Session, estimate_id: str) -> Estimate:
    estimate = session.scalars(select(Estimate).where(Estimate.estimate_id == estimate_id)).one()
    return estimate


def _store_estimate(
    session: Session, tokenizer: Tokenizer, claim_id: str, body: EstimateIn, user: User
) -> Estimate:
    known = known_values(session, tokenizer, claim_id)

    def tokenised(text: str, stage: str) -> str:
        return tokenise_free_text(
            session, tokenizer, text, known, max_length=_TEXT_MAX, stage=stage
        )

    estimate = Estimate(
        estimate_id=str(uuid.uuid4()),
        claim_id=claim_id,
        garage_id=body.garage_id,
        garage_name_tokenised=tokenised(body.garage_name, "estimate.garage_name"),
        currency=body.currency,
        total_paise=rupees_to_paise(body.total),
        received_by=user.username,
    )
    session.add(estimate)
    session.flush()
    session.add_all(
        EstimateItem(
            estimate_id=estimate.id,
            line_no=line_no,
            item_tokenised=tokenised(line.item, "estimate.item"),
            amount_paise=rupees_to_paise(line.amount),
        )
        for line_no, line in enumerate(body.items, start=1)
    )
    session.flush()
    return estimate


def _latest_estimates(session: Session, *criteria: object) -> list[rules.EstimateFacts]:
    """The latest estimate of each claim matching the criteria, as facts for the rules."""
    latest = (
        select(func.max(Estimate.id))
        .where(*criteria)  # type: ignore[arg-type]
        .group_by(Estimate.claim_id)
        .scalar_subquery()
    )
    rows = session.execute(
        select(Estimate, Claim.incident_type)
        .join(Claim, Claim.claim_id == Estimate.claim_id)
        .where(Estimate.id.in_(latest))
        .order_by(Estimate.id)
    ).all()
    if not rows:
        return []
    estimates = [row[0] for row in rows]
    incident_types = {row[0].id: str(row[1]) for row in rows}
    items: dict[int, list[tuple[str, int]]] = {estimate.id: [] for estimate in estimates}
    for row in session.execute(
        select(EstimateItem.estimate_id, EstimateItem.item_tokenised, EstimateItem.amount_paise)
        .where(EstimateItem.estimate_id.in_(list(items)))
        .order_by(EstimateItem.estimate_id, EstimateItem.line_no)
    ):
        items[int(row.estimate_id)].append(
            (rules.item_key(str(row.item_tokenised)), int(row.amount_paise))
        )
    return [
        rules.EstimateFacts(
            claim_id=estimate.claim_id,
            incident_type=incident_types[estimate.id],
            garage_id=estimate.garage_id,
            total_paise=estimate.total_paise,
            items=tuple(items[estimate.id]),
        )
        for estimate in estimates
    ]


# --- the check ---


def run_check(db: Database, claim_id: str, user: User) -> FraudCheckOut:
    """Run the three rules on the claim as it is now and keep the result. Changes no
    claim status, opens no case, rejects nothing (red line 2): candidates only."""
    _authorise(db, user, CHECK_ROLES, "fraud.check", claim_id)
    with db.session() as session:
        get_claim(session, claim_id)
        rate_set_id, rates = _current_rates(session)
        found = _signals(session, claim_id, rates)
        check_id = str(uuid.uuid4())
        session.add(
            FraudCheck(
                check_id=check_id, claim_id=claim_id, rate_set_id=rate_set_id, run_by=user.username
            )
        )
        session.flush()
        signals: list[FraudSignalOut] = []
        for position, (code, linked) in enumerate(found):
            signal_id = str(uuid.uuid4())
            session.add(
                FraudSignal(
                    signal_id=signal_id,
                    check_id=check_id,
                    claim_id=claim_id,
                    code=code.value,
                    position=position,
                )
            )
            session.flush()
            session.add_all(
                FraudSignalLink(signal_id=signal_id, linked_claim_id=other) for other in linked
            )
            audit.record(
                session,
                actor=user.username,
                action="fraud.signal_raised",
                claim_id=claim_id,
                target_id=signal_id,
                reason=code.value,
            )
            signals.append(
                FraudSignalOut(signal_id=signal_id, code=code.value, linked_claims=linked)
            )
        audit.record(
            session,
            actor=user.username,
            action="fraud.checked",
            claim_id=claim_id,
            target_id=check_id,
            reason=f"signals:{len(signals)}",
        )
    log_event("fraud.checked", claim_id=claim_id, actor=user.username, outcome=len(signals))
    return FraudCheckOut(claim_id=claim_id, signals=signals)


def _signals(
    session: Session, claim_id: str, rates: dict[str, int]
) -> list[tuple[InvestigationReason, list[str]]]:
    found: list[tuple[InvestigationReason, list[str]]] = []

    reused_from = session.scalars(
        select(DocumentWarning.other_claim_id)
        .join(Document, Document.document_id == DocumentWarning.document_id)
        .where(
            Document.claim_id == claim_id,
            DocumentWarning.code == DocumentWarningCode.PHOTO_REUSED,
        )
    ).all()
    photo_links = rules.photo_reuse_links(reused_from, claim_id)
    if photo_links:
        found.append((InvestigationReason.PHOTO_REUSE, photo_links))

    own = _latest_estimates(session, Estimate.claim_id == claim_id)
    if own and rules.is_inflated(own[0], rates):
        others = _latest_estimates(
            session, Estimate.garage_id == own[0].garage_id, Estimate.claim_id != claim_id
        )
        links = rules.same_garage_inflated(own[0], others, rates)
        found.append((InvestigationReason.INFLATED_ESTIMATE, links))

    voided = session.scalars(
        select(Approval.voided_reason)
        .join(PaymentRequest, PaymentRequest.payment_id == Approval.payment_id)
        .where(PaymentRequest.claim_id == claim_id, Approval.valid.is_(False))
    ).all()
    if rules.payee_changed_before_settlement(voided):
        found.append((InvestigationReason.PAYEE_CHANGE_BEFORE_SETTLEMENT, []))
    return found


def latest_check(db: Database, claim_id: str, user: User) -> FraudCheckOut:
    """The latest kept result, or 404 fraud_check_not_found if the check never ran."""
    _authorise(db, user, CHECK_ROLES, "fraud.view", claim_id)
    with db.session() as session:
        get_claim(session, claim_id)
        check_id = session.scalars(
            select(FraudCheck.check_id)
            .where(FraudCheck.claim_id == claim_id)
            .order_by(FraudCheck.id.desc())
            .limit(1)
        ).first()
        if check_id is None:
            raise NotFound("fraud_check_not_found")
        rows = session.scalars(
            select(FraudSignal)
            .where(FraudSignal.check_id == check_id)
            .order_by(FraudSignal.position)
        ).all()
        signals = [
            FraudSignalOut(
                signal_id=row.signal_id,
                code=row.code,
                linked_claims=sorted(
                    session.scalars(
                        select(FraudSignalLink.linked_claim_id).where(
                            FraudSignalLink.signal_id == row.signal_id
                        )
                    ).all()
                ),
            )
            for row in rows
        ]
    return FraudCheckOut(claim_id=claim_id, signals=signals)


# --- citing a signal when a case opens ---


def cite_signal(session: Session, case_id: str, claim_id: str, signal_id: str) -> None:
    """Record that a case was opened from a signal of the same claim, in the case's own
    transaction. A signal of another claim, or none, is 404 signal_not_found."""
    found = session.scalars(
        select(FraudSignal.signal_id).where(
            FraudSignal.signal_id == signal_id, FraudSignal.claim_id == claim_id
        )
    ).first()
    if found is None:
        raise NotFound("signal_not_found")
    session.add(InvestigationCitation(case_id=case_id, claim_id=claim_id, signal_id=signal_id))
