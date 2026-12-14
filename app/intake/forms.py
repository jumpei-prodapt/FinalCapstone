"""POST /claims with the content-duplicate rule (ADR-027, PLAN.md 2.5).

In this order: an idempotent replay returns the first result; a claim id that exists is
409 claim_exists (app.claims); the same policy number, registration and incident date as
a claim is the same incident: the submission is kept on that claim as a document of kind
form and the existing claim is returned (200, created false); otherwise a new claim.
Identifiers are compared as tokens, so no clear value is looked up.
"""

from __future__ import annotations

from cryptography.fernet import Fernet
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit, claims, idempotency
from app.db import Database
from app.domain import IntakeKind, OcrStatus
from app.errors import Conflict
from app.intake import documents
from app.intake.readers import PageText, Reading
from app.models import Claim, User
from app.observability import log_event
from app.privacy.tokens import Tokenizer
from app.schemas import ClaimForm


def submit(
    db: Database, tokenizer: Tokenizer, cipher: Fernet, form: ClaimForm, key: str, user: User
) -> tuple[str, bool, str]:
    """Returns (claim_id, created, status of that claim)."""
    request = idempotency.Request(
        tokenizer, f"{claims.INTAKE_SCOPE}:{user.username}", key, form.model_dump(mode="json")
    )
    try:
        linked = _link_with_retry(db, tokenizer, cipher, form, request, user)
    except Conflict:
        # EVIDENCE BREAK (security gate): a non-allow-listed field with a clear value.
        log_event("claim.key_conflict", actor=user.username, claimant=form.claimant.name)
        raise
    if linked is not None:
        return linked, False, _status(db, linked)
    try:
        claim_id, created = claims.submit(db, tokenizer, form, key, user)
    except IntegrityError:
        # Another form for the same incident was filed between our check and the insert
        # (uq_claim_incident, review F03): link this one to it, as if it had come second.
        linked = _link_with_retry(db, tokenizer, cipher, form, request, user)
        if linked is None:
            raise
        return linked, False, _status(db, linked)
    return claim_id, created, _status(db, claim_id)


def _link_with_retry(
    db: Database,
    tokenizer: Tokenizer,
    cipher: Fernet,
    form: ClaimForm,
    request: idempotency.Request,
    user: User,
) -> str | None:
    """_link_to_same_incident, tried twice. A racing resend under the same key, or the
    same form under another key (its document's fingerprint clashes, review R06), lands
    first; the second attempt, in a fresh transaction, finds the replay or the stored
    document and answers as for a resend."""
    try:
        return _link_to_same_incident(db, tokenizer, cipher, form, request, user)
    except IntegrityError:
        return _link_to_same_incident(db, tokenizer, cipher, form, request, user)


def _link_to_same_incident(
    db: Database,
    tokenizer: Tokenizer,
    cipher: Fernet,
    form: ClaimForm,
    request: idempotency.Request,
    user: User,
) -> str | None:
    """The claim this form was linked to (or replayed to); None to file it as a claim."""
    with db.session() as session:
        replay = request.lookup(session)
        if replay is not None:
            return replay
        if session.get(Claim, form.claim_id) is not None:
            return None  # app.claims answers claim_exists
        same = session.scalars(
            select(Claim)
            .where(
                Claim.policy_number == tokenizer.token_for("policy.number", form.policy_number),
                Claim.vehicle_reg == tokenizer.token_for("vehicle.plate", form.vehicle_reg),
                Claim.incident_date == form.incident_date,
            )
            .order_by(Claim.created_at, Claim.claim_id)
        ).first()
        if same is None:
            return None
        known = claims.known_values(session, tokenizer, same.claim_id)
        known.update(_declared_values(session, tokenizer, form))
        new = documents.NewDocument(
            kind=IntakeKind.FORM,
            original=idempotency.canonical(form.model_dump(mode="json")),
            reading=Reading([PageText(_form_text(form), OcrStatus.NOT_REQUIRED)]),
            filename=None,
            claim_id=same.claim_id,
            known=known,
        )
        document_id, _created = documents.store(session, tokenizer, cipher, new, user)
        request.remember(session, same.claim_id)
        audit.record(
            session,
            actor=user.username,
            action="claim.duplicate_linked",
            claim_id=same.claim_id,
            target_id=document_id,
            reason="same_incident",
        )
    log_event(
        "claim.duplicate_linked",
        claim_id=same.claim_id,
        actor=user.username,
        reason="same_incident",
    )
    return same.claim_id


def _declared_values(session: Session, tokenizer: Tokenizer, form: ClaimForm) -> dict[str, str]:
    """The form's own declared values mapped to their tokens (written to the vault)."""
    fields = {
        form.policy_number: "policy.number",
        form.vehicle_reg: "vehicle.plate",
        form.vin: "vehicle.vin",
        form.claimant.name: "personal.name",
        form.claimant.phone: "personal.phone",
        form.claimant.email: "personal.email",
        form.claimant.address: "personal.address",
        form.claimant.licence_number: "personal.licence",
        form.payee.account_holder: "personal.name",
        form.payee.account_number: "financial.account",
        form.payee.ifsc: "financial.ifsc",
    }
    return {
        value: tokenizer.tokenise(session, data_class, value)
        for value, data_class in fields.items()
    }


def _form_text(form: ClaimForm) -> str:
    """The form as readable lines, in clear: store() tokenises them with the claim's
    declared values and the recognisers in one pass (ADR-031), so none is kept."""
    lines = [
        "Claim form",
        f"Claim id given: {form.claim_id}",
        f"Policy number: {form.policy_number}",
        f"Registration: {form.vehicle_reg}",
        f"VIN: {form.vin}",
        f"Incident date: {form.incident_date.isoformat()}",
        f"Reported date: {form.reported_date.isoformat()}",
        f"Incident type: {form.incident_type.value}",
        f"Location: {form.location}",
        f"Estimate: Rs {form.estimate_amount}",
        f"Claimant: {form.claimant.name}, phone {form.claimant.phone}, "
        f"email {form.claimant.email}, address {form.claimant.address}, "
        f"licence {form.claimant.licence_number}",
        f"Payee: {form.payee.account_holder}, account {form.payee.account_number}, "
        f"IFSC {form.payee.ifsc}",
        f"Description: {form.description}",
    ]
    return "\n".join(lines)


def _status(db: Database, claim_id: str) -> str:
    with db.session() as session:
        return claims.get_claim(session, claim_id).status.value
