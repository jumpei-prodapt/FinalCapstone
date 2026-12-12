"""Claim intake (JSON form) and the masked claim view."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit, idempotency
from app.db import Database
from app.domain import ClaimStatus, PayeeVerification
from app.errors import Conflict, NotFound
from app.models import Claim, Payee, User, paise_to_rupees, rupees_to_paise
from app.observability import log_event
from app.privacy.text import replace_known_values
from app.privacy.tokens import Tokenizer
from app.schemas import ClaimantOut, ClaimForm, ClaimOut, PayeeOut

INTAKE_SCOPE = "claims"


def submit(
    db: Database, tokenizer: Tokenizer, form: ClaimForm, key: str, user: User
) -> tuple[str, bool]:
    """Store a claim once per idempotency key. Returns (claim_id, created)."""
    request_mac = tokenizer.mac(idempotency.canonical(form.model_dump(mode="json")))
    try:
        with db.session() as session:
            existing = idempotency.lookup(session, INTAKE_SCOPE, key, request_mac)
            if existing is not None:
                log_event("claim.replayed", claim_id=existing, actor=user.username)
                return existing, False
            if session.get(Claim, form.claim_id) is not None:
                # A racing identical resend may have landed since the lookup above.
                replay = idempotency.lookup(session, INTAKE_SCOPE, key, request_mac)
                if replay is not None:
                    return replay, False
                raise Conflict("claim_exists")
            _store(session, tokenizer, form, user)
            idempotency.remember(session, INTAKE_SCOPE, key, request_mac, form.claim_id)
            audit.record(
                session, actor=user.username, action="claim.received", claim_id=form.claim_id
            )
    except IntegrityError:
        # A concurrent identical request won the race: answer as a replay, or refuse.
        with db.session() as session:
            existing = idempotency.lookup(session, INTAKE_SCOPE, key, request_mac)
        if existing is None:
            raise Conflict("claim_exists") from None
        return existing, False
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
            location=replace_known_values(form.location, known),
            description=replace_known_values(form.description, known),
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
        )
    )
    session.flush()


def current_payee(session: Session, claim_id: str) -> Payee:
    payee = session.scalars(
        select(Payee).where(Payee.claim_id == claim_id).order_by(Payee.version.desc()).limit(1)
    ).first()
    if payee is None:
        raise NotFound("payee_not_found")
    return payee


def get_claim(session: Session, claim_id: str, lock: bool = False) -> Claim:
    """With lock, the claim row is locked (PostgreSQL): every change that can move money on
    a claim takes this lock first, so approval, payee change, investigation and execution
    are serialised per claim. SQLite ignores it (docs/weaknesses.md W2)."""
    claim = session.get(Claim, claim_id, with_for_update=lock)
    if claim is None:
        raise NotFound("claim_not_found")
    return claim


def view(db: Database, claim_id: str) -> ClaimOut:
    with db.session() as session:
        claim = get_claim(session, claim_id)
        payee = current_payee(session, claim_id)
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
        )
