"""Claim intake (JSON form) and the masked claim view."""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import String, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit, idempotency
from app.db import Database
from app.domain import PAYEE_OPEN_STATUSES, ClaimStatus, PayeeStatus, PayeeVerification
from app.errors import Conflict, NotFound
from app.models import Claim, Payee, PolicySchedule, User, paise_to_rupees, rupees_to_paise
from app.observability import log_event
from app.privacy.free_text import tokenise_free_text
from app.privacy.tokens import Tokenizer
from app.schemas import ClaimantOut, ClaimForm, ClaimOut, PayeeOut

INTAKE_SCOPE = "claims"
_LOCATION_TYPE = Claim.__table__.c.location.type
# Tokens are longer than the values they replace: refuse (422) rather than overflow the
# column (a database error after tokenising would be a 500).
_LOCATION_MAX = _LOCATION_TYPE.length if isinstance(_LOCATION_TYPE, String) else None


def submit(
    db: Database, tokenizer: Tokenizer, form: ClaimForm, key: str, user: User
) -> tuple[str, bool]:
    """Store a claim once per idempotency key. Returns (claim_id, created)."""
    request = idempotency.Request(
        tokenizer, f"{INTAKE_SCOPE}:{user.username}", key, form.model_dump(mode="json")
    )
    try:
        with db.session() as session:
            existing = request.lookup(session)
            if existing is not None:
                log_event("claim.replayed", claim_id=existing, actor=user.username)
                return existing, False
            if session.get(Claim, form.claim_id) is not None:
                # A racing identical resend may have landed since the lookup above.
                replay = request.lookup(session)
                if replay is not None:
                    return replay, False
                raise Conflict("claim_exists")
            _store(session, tokenizer, form, user)
            request.remember(session, form.claim_id)
            audit.record(
                session, actor=user.username, action="claim.received", claim_id=form.claim_id
            )
    except IntegrityError:
        # Constraint conflict: a racing identical resend is a replay, a racing submission of
        # the same claim id is claim_exists; anything else is a real error (generic 500).
        with db.session() as session:
            replay = request.lookup(session)
            exists = session.get(Claim, form.claim_id) is not None
        if replay is not None:
            return replay, False
        if exists:
            raise Conflict("claim_exists") from None
        raise
    log_event(
        "claim.received",
        claim_id=form.claim_id,
        actor=user.username,
        status=ClaimStatus.RECEIVED.value,
    )
    return form.claim_id, True


def _store(session: Session, tokenizer: Tokenizer, form: ClaimForm, user: User) -> None:
    def tok(data_class: str, value: str) -> str:
        return tokenizer.tokenise(session, data_class, value)

    fields = {
        "policy.number": form.policy_number,
        "vehicle.plate": form.vehicle_reg,
        "vehicle.vin": form.vin,
        "personal.name": form.claimant.name,
        "personal.phone": form.claimant.phone,
        "personal.email": form.claimant.email,
        "personal.address": form.claimant.address,
        "personal.licence": form.claimant.licence_number,
    }
    tokens = {data_class: tok(data_class, value) for data_class, value in fields.items()}
    account = tok("financial.account", form.payee.account_number)
    ifsc = tok("financial.ifsc", form.payee.ifsc)
    holder = tok("personal.name", form.payee.account_holder)
    known = {value: tokens[data_class] for data_class, value in fields.items()}
    known.update(
        {
            form.payee.account_number: account,
            form.payee.ifsc: ifsc,
            form.payee.account_holder: holder,
        }
    )

    session.add(
        Claim(
            claim_id=form.claim_id,
            policy_number=tokens["policy.number"],
            incident_date=form.incident_date,
            reported_date=form.reported_date,
            incident_type=form.incident_type.value,
            # Free text is tokenised for declared and recognised values; if recognition
            # fails, RecognitionFailed (422) rolls back the whole claim (ADR-031).
            location=tokenise_free_text(
                session,
                tokenizer,
                form.location,
                known,
                max_length=_LOCATION_MAX,
                stage="claim.location",
            ),
            description=tokenise_free_text(
                session, tokenizer, form.description, known, stage="claim.description"
            ),
            vehicle_reg=tokens["vehicle.plate"],
            vin=tokens["vehicle.vin"],
            estimate_paise=rupees_to_paise(form.estimate_amount),
            reserve_paise=None,
            status=ClaimStatus.RECEIVED,
            claimant_name=tokens["personal.name"],
            claimant_phone=tokens["personal.phone"],
            claimant_email=tokens["personal.email"],
            claimant_address=tokens["personal.address"],
            claimant_licence=tokens["personal.licence"],
        )
    )
    session.flush()
    session.add(
        Payee(
            claim_id=form.claim_id,
            version=1,
            account_token=account,
            ifsc_token=ifsc,
            holder_token=holder,
            verification=PayeeVerification.FROM_INTAKE.value,
            created_by=user.username,
            status=PayeeStatus.FROM_INTAKE.value,
        )
    )
    session.flush()


# --- payee versions (ADR-070) ---


@dataclass(frozen=True)
class PayeeState:
    """The claim's payee versions, read three ways (ADR-070): the payee in force (approvals
    bind to it, the ledger pays it), the open change (it freezes execution) and whether
    the rows are consistent (an inconsistent claim pays nobody)."""

    versions: list[Payee]
    in_force: Payee | None
    open: Payee | None
    consistent: bool

    @property
    def next_version(self) -> int:
        """Closed versions count: a request after a failed version 2 is version 3."""
        return max((p.version for p in self.versions), default=0) + 1

    def version(self, number: int) -> Payee | None:
        return next((p for p in self.versions if p.version == number), None)


def well_formed(payee: Payee) -> bool:
    """A row as the workflow steps write it. A status that is missing or unknown, intake's
    status above version 1, or a step's status without the step's actor is not (a row
    inserted or edited by hand, say), and is never in force."""
    try:
        status = PayeeStatus(payee.status) if payee.status is not None else None
    except ValueError:
        return False
    if status is None:
        return False
    if (status is PayeeStatus.FROM_INTAKE) != (payee.version == 1):
        return False
    if status in (PayeeStatus.PENDING_APPROVAL, PayeeStatus.APPROVED):
        if payee.verified_by is None or payee.verification != PayeeVerification.VERIFIED:
            return False
    if status is PayeeStatus.APPROVED and payee.approved_by is None:
        return False
    if status is PayeeStatus.VERIFICATION_FAILED and payee.verified_by is None:
        return False
    return not (status is PayeeStatus.DECLINED and payee.closed_by is None)


def payee_state(session: Session, claim_id: str) -> PayeeState:
    versions = list(
        session.scalars(select(Payee).where(Payee.claim_id == claim_id).order_by(Payee.version))
    )
    formed = [p for p in versions if well_formed(p)]
    open_ = [p for p in formed if p.status in PAYEE_OPEN_STATUSES]
    in_force = [p for p in formed if p.status in (PayeeStatus.FROM_INTAKE, PayeeStatus.APPROVED)]
    consistent = len(formed) == len(versions) and len(open_) <= 1 and bool(in_force)
    return PayeeState(
        versions=versions,
        in_force=in_force[-1] if in_force else None,
        open=open_[0] if open_ else None,
        consistent=consistent,
    )


def payee_in_force(session: Session, claim_id: str) -> Payee:
    """The latest version that is from intake (version 1) or approved (ADR-070)."""
    payee = payee_state(session, claim_id).in_force
    if payee is None:
        raise NotFound("payee_not_found")
    return payee


def get_claim(session: Session, claim_id: str) -> Claim:
    claim = session.get(Claim, claim_id)
    if claim is None:
        raise NotFound("claim_not_found")
    return claim


def lock_claim(session: Session, claim_id: str) -> Claim:
    """Serialise changes that can move money on a claim (approval, execution, payee change,
    investigation). Call it first in the transaction: its UPDATE takes the row lock on
    PostgreSQL and the database write lock on SQLite, so every decision read after it sees
    the latest state and no competing change can commit until this transaction ends."""
    locked = session.execute(
        update(Claim)
        .where(Claim.claim_id == claim_id)
        .values(lock_version=Claim.lock_version + 1)
        .returning(Claim.claim_id)
        .execution_options(synchronize_session=False)
    ).first()
    if locked is None:
        raise NotFound("claim_not_found")
    claim = get_claim(session, claim_id)
    session.refresh(claim)
    return claim


def known_values(session: Session, tokenizer: Tokenizer, claim_id: str) -> dict[str, str]:
    """The claim's own clear values mapped to their tokens, for masking free text typed
    about it later (a payment reason). Decrypted in memory only; never returned or logged."""
    claim = get_claim(session, claim_id)
    tokens = [
        claim.policy_number,
        claim.vehicle_reg,
        claim.vin,
        claim.claimant_name,
        claim.claimant_phone,
        claim.claimant_email,
        claim.claimant_address,
        claim.claimant_licence,
    ]
    for payee in session.scalars(select(Payee).where(Payee.claim_id == claim_id)):
        tokens += [payee.account_token, payee.ifsc_token, payee.holder_token]
    return {tokenizer.reveal(session, token): token for token in dict.fromkeys(tokens)}


def policy_age_days(session: Session, claim: Claim) -> int | None:
    """Days from the start of the policy period that holds the incident date to the
    incident; None when no schedule of the claim's policy covers that date. Information for
    the adjuster only: no rule reads it (ADR-123 option 4)."""
    period_from = session.scalars(
        select(PolicySchedule.period_from)
        .where(
            PolicySchedule.policy_number == claim.policy_number,
            PolicySchedule.period_from <= claim.incident_date,
            PolicySchedule.period_to >= claim.incident_date,
        )
        .order_by(PolicySchedule.period_from.desc())
        .limit(1)
    ).first()
    return None if period_from is None else (claim.incident_date - period_from).days


def view(db: Database, claim_id: str) -> ClaimOut:
    with db.session() as session:
        claim = get_claim(session, claim_id)
        payee = payee_in_force(session, claim_id)
        return ClaimOut(
            claim_id=claim.claim_id,
            status=claim.status.value,
            policy_number=claim.policy_number,
            incident_date=claim.incident_date,
            reported_date=claim.reported_date,
            incident_type=claim.incident_type,
            location=claim.location,
            description=claim.description,
            vehicle_reg=claim.vehicle_reg,
            vin=claim.vin,
            estimate_amount=str(claim.estimate_amount),
            reserve=None
            if claim.reserve_paise is None
            else str(paise_to_rupees(claim.reserve_paise)),
            claimant=ClaimantOut(
                name=claim.claimant_name,
                phone=claim.claimant_phone,
                email=claim.claimant_email,
                address=claim.claimant_address,
                licence_number=claim.claimant_licence,
            ),
            payee=PayeeOut(
                version=payee.version,
                account_token=payee.account_token,
                ifsc_token=payee.ifsc_token,
                holder_token=payee.holder_token,
                verification=payee.verification,
            ),
            days_to_report=(claim.reported_date - claim.incident_date).days,
            policy_age_days=policy_age_days(session, claim),
        )
