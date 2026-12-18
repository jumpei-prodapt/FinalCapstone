"""Market rates, estimates, the fraud check and citing a signal (ADR-049, ADR-050,
ADR-051, ADR-145).

Authorisation is decided here, on every call, before anything else is read; every allowed
step is audited in its business transaction and every refusal in a separate one
(app/audit.py). Logs carry constant event names and allow-listed fields only.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit, idempotency
from app.claims import get_claim, known_values, lock_claim
from app.db import Database
from app.domain import (
    PAYEE_CLOSED_STATUSES,
    DocumentWarningCode,
    InvestigationReason,
    InvestigationStatus,
    Role,
)
from app.errors import Conflict, DomainError, Forbidden, NotFound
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
    EstimateComparison,
    EstimateIn,
    EstimateOut,
    FraudCheckOut,
    FraudCheckView,
    FraudReview,
    FraudSignalOut,
    RepairRatesIn,
    RepairRatesOut,
)
from app.idempotency import require_key
from app.models import (
    Approval,
    Claim,
    Document,
    DocumentWarning,
    InvestigationCase,
    Payee,
    PaymentRequest,
    User,
    paise_to_rupees,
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


class SensitiveReferenceData(DomainError):
    """Reference data (a rate version or item name) in which the recognisers found a
    personal value: refused, never stored."""

    status_code = 422


def _authorise(
    db: Database, user: User, allowed: frozenset[Role], action: str, claim_id: str | None
) -> None:
    if Role(user.role) not in allowed:
        audit.record_denial(
            db, actor=user.username, action=action, reason="role", claim_id=claim_id
        )
        log_event(
            "access.denied", actor=user.username, reason="role", stage=action, claim_id=claim_id
        )
        raise Forbidden("role")


def item_mac(tokenizer: Tokenizer, key: str) -> str:
    """The keyed MAC an estimate line and a reference item are matched by (ADR-051)."""
    return tokenizer.mac(f"repair-item\x1f{key}".encode())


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
            # Reference data must hold no personal value: if the recognisers would change
            # the version or an item name, refuse (and roll back the vault rows they made).
            # Names are checked with their case kept too: case folding hides a capitalised
            # name, and the spaces are collapsed first so none can split one (W69).
            spellings = (rules.item_spelling(name) for name in body.rates)
            for text in dict.fromkeys((body.version, *spellings, *rates)):
                if tokenise_free_text(session, tokenizer, text, stage="repair_rates") != text:
                    raise SensitiveReferenceData("sensitive_value_in_reference_data")
            created = _store_rates(session, body.version, content_mac, rates, user)
    except IntegrityError:
        # The same version loaded at the same moment by another request: a replay if its
        # rates are the same, else a conflict; any other constraint error is real.
        with db.session() as session:
            existing = _rate_set(session, body.version)
        if existing is None:
            raise
        if existing.content_mac != content_mac:
            raise Conflict("rate_version_exists") from None
        created = False
    log_event(
        "repair_rates.loaded", actor=user.username, status="created" if created else "replayed"
    )
    return RepairRatesOut(version=body.version, items=len(rates), created=created)


def _rate_set(session: Session, version: str) -> RepairRateSet | None:
    return session.scalars(select(RepairRateSet).where(RepairRateSet.version == version)).first()


def _store_rates(
    session: Session, version: str, content_mac: str, rates: dict[str, int], user: User
) -> bool:
    existing = _rate_set(session, version)
    if existing is not None:
        if existing.content_mac != content_mac:
            raise Conflict("rate_version_exists")
        return False
    rate_set = RepairRateSet(version=version, content_mac=content_mac, loaded_by=user.username)
    session.add(rate_set)
    session.flush()
    session.add_all(
        RepairRate(rate_set_id=rate_set.id, item=item, amount_paise=paise)
        for item, paise in sorted(rates.items())
    )
    # The version is reachable from the rate set id; the audit row carries ids only.
    audit.record(
        session, actor=user.username, action="repair_rates.loaded", target_id=str(rate_set.id)
    )
    return True


def _current_rates(session: Session, tokenizer: Tokenizer) -> tuple[int | None, dict[str, int]]:
    """The latest loaded rate set, keyed by the MAC of each item name (as estimates are)."""
    rate_set_id = session.scalar(select(func.max(RepairRateSet.id)))
    if rate_set_id is None:
        return None, {}
    return int(rate_set_id), _rates_for(session, tokenizer, rate_set_id)


def _rates_for(session: Session, tokenizer: Tokenizer, rate_set_id: int) -> dict[str, int]:
    rows = session.execute(
        select(RepairRate.item, RepairRate.amount_paise).where(
            RepairRate.rate_set_id == rate_set_id
        )
    ).all()
    return {item_mac(tokenizer, str(row.item)): int(row.amount_paise) for row in rows}


# --- estimates ---


def submit_estimate(
    db: Database,
    tokenizer: Tokenizer,
    claim_id: str,
    body: EstimateIn,
    idempotency_key: str | None,
    user: User,
) -> EstimateOut:
    """Store a garage's estimate once per idempotency key. The garage name and the item
    names are untrusted text: tokenised like any free text, or refused (422, ADR-031)."""
    _authorise(db, user, ESTIMATE_ROLES, "estimate.submit", claim_id)
    key = require_key(idempotency_key)
    request = idempotency.Request(
        tokenizer,
        f"{ESTIMATE_SCOPE}:{user.username}",
        key,
        {"claim_id": claim_id, **body.model_dump(mode="json")},
    )
    try:
        with db.session() as session:
            # The claim lock first: the claim's known values (a new payee's name, say) read
            # below cannot change until the estimate is stored (review F02, as W26).
            lock_claim(session, claim_id)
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
            result = _estimate_out(estimate, created)
    except IntegrityError:
        # A racing identical resend landed first: answer with its result.
        with db.session() as session:
            replay = request.lookup(session)
            if replay is None:
                raise
            result = _estimate_out(_estimate(session, replay), False)
    log_event(
        "estimate.received",
        claim_id=claim_id,
        actor=user.username,
        status="created" if result.created else "replayed",
    )
    return result


def _estimate_out(estimate: Estimate, created: bool) -> EstimateOut:
    return EstimateOut(
        estimate_id=estimate.estimate_id,
        claim_id=estimate.claim_id,
        garage_id=estimate.garage_id,
        created=created,
    )


def _estimate(session: Session, estimate_id: str) -> Estimate:
    return session.scalars(select(Estimate).where(Estimate.estimate_id == estimate_id)).one()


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
            item_mac=item_mac(tokenizer, rules.item_key(line.item)),
            amount_paise=rupees_to_paise(line.amount),
        )
        for line_no, line in enumerate(body.items, start=1)
    )
    session.flush()
    return estimate


def _latest_estimate_ids() -> Any:
    """Each claim's latest estimate id: chosen over all its estimates, before any other
    filter, so an older estimate from another garage never stands in (review F03)."""
    return select(func.max(Estimate.id)).group_by(Estimate.claim_id).scalar_subquery()


# Public for the copilot's garage_info, so it counts a garage's claims as the check does.
latest_estimate_ids = _latest_estimate_ids


def _own_latest_estimate(session: Session, claim_id: str) -> tuple[int, rules.EstimateFacts] | None:
    rows = session.execute(
        select(Estimate, Claim.incident_type)
        .join(Claim, Claim.claim_id == Estimate.claim_id)
        .where(Estimate.claim_id == claim_id)
        .order_by(Estimate.id.desc())
        .limit(1)
    ).all()
    facts = _facts(session, rows)
    return (rows[0][0].id, facts[0]) if facts else None


def _same_garage_latest_estimates(
    session: Session, garage_id: str, other_than: str
) -> list[rules.EstimateFacts]:
    rows = session.execute(
        select(Estimate, Claim.incident_type)
        .join(Claim, Claim.claim_id == Estimate.claim_id)
        .where(
            Estimate.id.in_(_latest_estimate_ids()),
            Estimate.garage_id == garage_id,
            Estimate.claim_id != other_than,
        )
        .order_by(Estimate.id)
    ).all()
    return _facts(session, rows)


def _facts(session: Session, rows: Sequence[Any]) -> list[rules.EstimateFacts]:
    """Estimates (with their claim's incident type) as facts for the rules, items loaded in
    one statement."""
    if not rows:
        return []
    items: dict[int, list[tuple[str, int]]] = {row[0].id: [] for row in rows}
    for item in session.execute(
        select(EstimateItem.estimate_id, EstimateItem.item_mac, EstimateItem.amount_paise)
        .where(EstimateItem.estimate_id.in_(list(items)))
        .order_by(EstimateItem.estimate_id, EstimateItem.line_no)
    ):
        items[int(item.estimate_id)].append((str(item.item_mac), int(item.amount_paise)))
    return [
        rules.EstimateFacts(
            claim_id=estimate.claim_id,
            incident_type=str(incident_type),
            garage_id=estimate.garage_id,
            total_paise=estimate.total_paise,
            items=tuple(items[estimate.id]),
        )
        for estimate, incident_type in rows
    ]


# --- the check ---


def run_check(db: Database, tokenizer: Tokenizer, claim_id: str, user: User) -> FraudCheckOut:
    """Run the rules on the claim as it is now and keep the result. Changes no
    claim status, opens no case, rejects nothing (red line 2): candidates only.

    The claim lock is taken first: runs on one claim, its estimates and its payee changes
    are serialised, so the claim's own inputs cannot change during the run and a run is
    never saved after a later one (review F05, F06). The rate set is read once and is
    immutable; other claims' estimates are read as they stand (ADR-051)."""
    _authorise(db, user, CHECK_ROLES, "fraud.check", claim_id)
    with db.session() as session:
        lock_claim(session, claim_id)
        signals = run_locked(session, tokenizer, claim_id, user.username)
    return FraudCheckOut(claim_id=claim_id, signals=signals)


def run_locked(
    session: Session,
    tokenizer: Tokenizer,
    claim_id: str,
    actor: str,
    trigger: str | None = None,
) -> list[FraudSignalOut]:
    """The check itself, in the caller's transaction: the caller holds the claim lock
    (run_check above, or a step that runs it on its own, ADR-155). `trigger` names that
    step on the audit row; no role is checked here, the caller's step decided that."""
    # Uploads do not take the claim lock: read the audit head before the inputs, so a
    # document committed during the run counts as unseen (ADR-066).
    read_seq = audit.head_seq(session)
    rate_set_id, rates = _current_rates(session, tokenizer)
    estimate_id, found = _signals(session, claim_id, rates)
    check_id = str(uuid.uuid4())
    session.add(
        FraudCheck(
            check_id=check_id,
            claim_id=claim_id,
            rate_set_id=rate_set_id,
            estimate_id=estimate_id,
            run_by=actor,
            read_seq=read_seq,
        )
    )
    session.flush()
    signals = [
        _store_signal(session, check_id, claim_id, position, code, linked, actor)
        for position, (code, linked) in enumerate(found)
    ]
    reason = f"signals:{len(signals)}"
    audit.record(
        session,
        actor=actor,
        action="fraud.checked",
        claim_id=claim_id,
        target_id=check_id,
        reason=reason if trigger is None else f"{reason};trigger:{trigger}",
    )
    log_event("fraud.checked", claim_id=claim_id, actor=actor, outcome=len(signals))
    return signals


def _store_signal(
    session: Session,
    check_id: str,
    claim_id: str,
    position: int,
    code: InvestigationReason,
    linked: list[str],
    actor: str,
) -> FraudSignalOut:
    signal_id = str(uuid.uuid4())
    session.add(
        FraudSignal(
            signal_id=signal_id, check_id=check_id, claim_id=claim_id, code=code, position=position
        )
    )
    session.flush()
    session.add_all(FraudSignalLink(signal_id=signal_id, linked_claim_id=other) for other in linked)
    audit.record(
        session,
        actor=actor,
        action="fraud.signal_raised",
        claim_id=claim_id,
        target_id=signal_id,
        reason=code.value,
    )
    return FraudSignalOut(signal_id=signal_id, code=code.value, linked_claims=linked)


def _signals(
    session: Session, claim_id: str, rates: dict[str, int]
) -> tuple[int | None, list[tuple[InvestigationReason, list[str]]]]:
    """The judged estimate's id (if any) and the signals found, in a fixed order."""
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

    own = _own_latest_estimate(session, claim_id)
    if own is not None and rules.is_inflated(own[1], rates):
        others = _same_garage_latest_estimates(session, own[1].garage_id, claim_id)
        links = rules.same_garage_inflated(own[1], others, rates)
        found.append((InvestigationReason.INFLATED_ESTIMATE, links))

    voided = session.scalars(
        select(Approval.voided_reason)
        .join(PaymentRequest, PaymentRequest.payment_id == Approval.payment_id)
        .where(PaymentRequest.claim_id == claim_id, Approval.valid.is_(False))
    ).all()
    if rules.payee_changed_before_settlement(voided):
        found.append((InvestigationReason.PAYEE_CHANGE_BEFORE_SETTLEMENT, []))

    found.extend(_shared_values(session, claim_id))
    return (own[0] if own else None), found


# --- shared accounts and phones (ADR-145) ---

# Payee versions that name an account: every version except change requests that were
# closed without taking effect (a refused redirect must not mark the victim's claim).
_NAMED_PAYEE = or_(
    Payee.status.is_(None),
    Payee.status.not_in([status.value for status in PAYEE_CLOSED_STATUSES]),
)


def _holder(claim: Claim) -> rules.Holder:
    return rules.Holder(
        claim_id=claim.claim_id,
        policy=claim.policy_number,
        licence=claim.claimant_licence,
    )


def _shared_values(session: Session, claim_id: str) -> list[tuple[InvestigationReason, list[str]]]:
    """Other people's claims that name one of this claim's payee accounts, or give its
    claimant phone. Tokens are compared in the database and never leave this function."""
    own_claim = get_claim(session, claim_id)
    own = _holder(own_claim)
    found: list[tuple[InvestigationReason, list[str]]] = []

    accounts = (
        select(Payee.account_token)
        .where(Payee.claim_id == claim_id, _NAMED_PAYEE)
        .scalar_subquery()
    )
    account_sharers = session.scalars(
        select(Claim)
        .join(Payee, Payee.claim_id == Claim.claim_id)
        .where(Payee.account_token.in_(accounts), Claim.claim_id != claim_id, _NAMED_PAYEE)
        .distinct()
    ).all()
    linked = rules.shared_with_others(
        own, map(_holder, account_sharers), rules.SHARED_ACCOUNT_MIN_PEOPLE
    )
    if linked:
        found.append((InvestigationReason.SHARED_BANK_ACCOUNT, linked))

    phone_sharers = session.scalars(
        select(Claim).where(
            Claim.claimant_phone == own_claim.claimant_phone, Claim.claim_id != claim_id
        )
    ).all()
    linked = rules.shared_with_others(
        own, map(_holder, phone_sharers), rules.SHARED_PHONE_MIN_PEOPLE
    )
    if linked:
        found.append((InvestigationReason.SHARED_PHONE, linked))
    return found


def _comparison(
    session: Session, tokenizer: Tokenizer, claim_id: str, signal_id: str
) -> EstimateComparison | None:
    """Read the exact estimate and rates used by this signal, even after a later check."""
    row = session.execute(
        select(Estimate, Claim.incident_type, FraudCheck.rate_set_id)
        .join(Claim, Claim.claim_id == Estimate.claim_id)
        .join(FraudCheck, FraudCheck.estimate_id == Estimate.id)
        .join(FraudSignal, FraudSignal.check_id == FraudCheck.check_id)
        .where(
            Estimate.claim_id == claim_id,
            FraudSignal.claim_id == claim_id,
            FraudSignal.signal_id == signal_id,
        )
    ).one_or_none()
    if row is None or row.rate_set_id is None:
        return None
    [facts] = _facts(session, [(row[0], row[1])])
    market = rules.market_value_paise(facts, _rates_for(session, tokenizer, row.rate_set_id))
    if not market or market <= 0:
        return None
    pct = Decimal((facts.total_paise - market) * 100) / Decimal(market)
    return EstimateComparison(
        estimate=paise_to_rupees(facts.total_paise),
        market=paise_to_rupees(market),
        above_market_pct=format(pct, ".2f").rstrip("0").rstrip("."),
    )


def _review(session: Session, tokenizer: Tokenizer, claim_id: str) -> FraudReview | None:
    from app.fraud import lifecycle

    # A case takes over from the signal it cites until an investigator closes it.
    ids = lifecycle.open_signal_ids(session, claim_id)
    ids.extend(
        session.scalars(
            select(InvestigationCitation.signal_id)
            .join(InvestigationCase, InvestigationCase.case_id == InvestigationCitation.case_id)
            .where(
                InvestigationCitation.claim_id == claim_id,
                InvestigationCase.status == InvestigationStatus.OPEN.value,
            )
        )
    )
    if not ids:
        return None
    active = session.scalars(
        select(FraudSignal)
        .join(FraudCheck, FraudCheck.check_id == FraudSignal.check_id)
        .where(FraudSignal.claim_id == claim_id, FraudSignal.signal_id.in_(ids))
        .order_by(FraudCheck.id.desc())
    ).all()
    if not active:
        return None
    inflated = next(
        (s.signal_id for s in active if s.code == InvestigationReason.INFLATED_ESTIMATE), None
    )
    return FraudReview(
        holding_signal=any(s.code in lifecycle.HOLDING for s in active),
        inflated_signal_id=inflated,
        comparison=_comparison(session, tokenizer, claim_id, inflated) if inflated else None,
    )


def latest_check(
    db: Database, claim_id: str, user: User, tokenizer: Tokenizer | None = None
) -> FraudCheckView:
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
        links: dict[str, list[str]] = {row.signal_id: [] for row in rows}
        if links:
            for link in session.execute(
                select(FraudSignalLink.signal_id, FraudSignalLink.linked_claim_id)
                .where(FraudSignalLink.signal_id.in_(list(links)))
                .order_by(FraudSignalLink.linked_claim_id)
            ):
                links[str(link.signal_id)].append(str(link.linked_claim_id))
        signals = [
            FraudSignalOut(
                signal_id=row.signal_id, code=row.code.value, linked_claims=links[row.signal_id]
            )
            for row in rows
        ]
        review = _review(session, tokenizer, claim_id) if tokenizer else None
    return FraudCheckView(claim_id=claim_id, signals=signals, review=review)


# --- citing a signal when a case opens ---


def require_citable(session: Session, claim_id: str, signal_id: str) -> None:
    """Before a case is stored: the signal must be one of this claim's (else 404
    signal_not_found) and not already cited by another case (else 409
    signal_already_cited), so a resent request does not open a second case."""
    found = session.scalars(
        select(FraudSignal.signal_id).where(
            FraudSignal.signal_id == signal_id, FraudSignal.claim_id == claim_id
        )
    ).first()
    if found is None:
        raise NotFound("signal_not_found")
    cited = session.scalars(
        select(InvestigationCitation.case_id).where(InvestigationCitation.signal_id == signal_id)
    ).first()
    if cited is not None:
        raise Conflict("signal_already_cited")


def record_citation(session: Session, case_id: str, claim_id: str, signal_id: str) -> None:
    """Keep the citation in the case's transaction (after require_citable)."""
    session.add(InvestigationCitation(case_id=case_id, claim_id=claim_id, signal_id=signal_id))
