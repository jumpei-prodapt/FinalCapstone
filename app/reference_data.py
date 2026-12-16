"""Reference data the reserve rests on: policy schedules (ADR-061) and the parts catalogue
(ADR-062). The claims manager loads both; every load is audited and every refusal too.

A schedule carries the policy number: it is tokenised on the way in (so it matches the
claim's token) and never returned, logged or audited. Everything else in a schedule and
everything in the catalogue is the insurer's reference data: if the recognisers would
change any of it, the load is refused (422 sensitive_value_in_reference_data), as for the
market rates (ADR-051), and nothing is stored.
"""

from __future__ import annotations

import re
import uuid

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit, idempotency
from app.db import Database
from app.domain import REFERENCE_LOAD_ROLES, Role
from app.errors import Conflict, DomainError, Forbidden
from app.fraud.rules import item_key
from app.fraud.service import SensitiveReferenceData
from app.models import (
    PartMaterialEntry,
    PartMaterialSet,
    PolicySchedule,
    User,
    paise_to_rupees,
    rupees_to_paise,
)
from app.observability import log_event
from app.privacy.free_text import tokenise_free_text
from app.privacy.tokens import Tokenizer
from app.recommendation_schemas import (
    PartMaterialsIn,
    PartMaterialsOut,
    PolicyScheduleIn,
    PolicyScheduleOut,
)

# A catalogue version, once the recognisers have passed it: a lower-case code, as the market
# rates' versions. The schema is wider on purpose, so that a personal value typed into it is
# refused as such (422 sensitive_value_in_reference_data), not as a bad pattern.
MATERIALS_VERSION_CODE = re.compile(r"^[a-z0-9][a-z0-9.\-]{0,31}$")


class InvalidReferenceVersion(DomainError):
    status_code = 422


def _authorise(db: Database, user: User, action: str) -> None:
    if Role(user.role) not in REFERENCE_LOAD_ROLES:
        audit.record_denial(db, actor=user.username, action=action, reason="role")
        log_event("access.denied", actor=user.username, reason="role", stage=action)
        raise Forbidden("role")


def _refuse_sensitive(session: Session, tokenizer: Tokenizer, texts: list[str], stage: str) -> None:
    """Reference data must hold no personal value: if the recognisers would change any text,
    refuse. The vault rows they made roll back with the transaction."""
    for text in texts:
        if tokenise_free_text(session, tokenizer, text, stage=stage) != text:
            raise SensitiveReferenceData("sensitive_value_in_reference_data")


# --- policy schedules ---


def load_schedule(
    db: Database, tokenizer: Tokenizer, body: PolicyScheduleIn, user: User
) -> PolicyScheduleOut:
    """Store the policy's schedule: 201 when new, 200 when it replaces the policy's schedule
    (same schedule_id). The same schedule sent again changes nothing and is not audited."""
    _authorise(db, user, "policy_schedule.load")
    try:
        out, status = _store_schedule(db, tokenizer, body, user)
    except IntegrityError:
        # Only the first schedule of a policy loaded twice at once can clash (the unique
        # policy token): load over it. Any other constraint error is real.
        with db.session() as session:
            token = tokenizer.token_for("policy.number", body.policy_number)
            exists = session.scalar(
                select(PolicySchedule.id).where(PolicySchedule.policy_number == token)
            )
        if exists is None:
            raise
        out, status = _store_schedule(db, tokenizer, body, user)
    log_event("policy_schedule.loaded", actor=user.username, status=status)
    return out


def _store_schedule(
    db: Database, tokenizer: Tokenizer, body: PolicyScheduleIn, user: User
) -> tuple[PolicyScheduleOut, str]:
    with db.session() as session:
        _refuse_sensitive(
            session,
            tokenizer,
            [body.product_code, body.wording_version, *body.add_ons],
            "policy_schedule",
        )
        policy_token = tokenizer.tokenise(session, "policy.number", body.policy_number)
        # The first write takes the lock (row lock on PostgreSQL, write lock on SQLite), so
        # two loads of one policy replace it one after the other, never field by field.
        session.execute(
            update(PolicySchedule)
            .where(PolicySchedule.policy_number == policy_token)
            .values(loaded_by=PolicySchedule.loaded_by)
            .execution_options(synchronize_session=False)
        )
        values = {
            "product_code": body.product_code,
            "wording_version": body.wording_version,
            "period_from": body.period_from,
            "period_to": body.period_to,
            "add_ons": ",".join(sorted(body.add_ons)),
            "idv_paise": rupees_to_paise(body.idv),
            "vehicle_first_registered": body.vehicle_first_registered,
            "holder_phone": None
            if body.holder_phone is None
            else tokenizer.tokenise(session, "personal.phone", body.holder_phone),
            "holder_account": None
            if body.holder_account is None
            else tokenizer.tokenise(session, "financial.account", body.holder_account),
        }
        schedule = session.scalars(
            select(PolicySchedule).where(PolicySchedule.policy_number == policy_token)
        ).first()
        if schedule is None:
            schedule = PolicySchedule(
                schedule_id=str(uuid.uuid4()),
                policy_number=policy_token,
                loaded_by=user.username,
                **values,
            )
            session.add(schedule)
            status = "created"
        elif all(getattr(schedule, name) == value for name, value in values.items()):
            return _schedule_out(schedule, created=False), "replayed"
        else:
            for name, value in values.items():
                setattr(schedule, name, value)
            schedule.loaded_by = user.username
            status = "replaced"
        session.flush()
        audit.record(
            session,
            actor=user.username,
            action="policy_schedule.loaded",
            target_id=schedule.schedule_id,
            reason=status,
        )
        return _schedule_out(schedule, created=status == "created"), status


def _schedule_out(schedule: PolicySchedule, created: bool) -> PolicyScheduleOut:
    return PolicyScheduleOut(
        schedule_id=schedule.schedule_id,
        product_code=schedule.product_code,
        wording_version=schedule.wording_version,
        period_from=schedule.period_from,
        period_to=schedule.period_to,
        add_ons=schedule.add_on_codes,
        idv=str(paise_to_rupees(schedule.idv_paise)),
        vehicle_first_registered=schedule.vehicle_first_registered,
        created=created,
    )


# --- the parts catalogue ---


def load_materials(
    db: Database, tokenizer: Tokenizer, body: PartMaterialsIn, user: User
) -> PartMaterialsOut:
    """Store a catalogue version; it becomes the one in use. The same version with the same
    content again is a replay (200); with other content, 409 materials_version_exists."""
    _authorise(db, user, "part_materials.load")
    materials = {item_key(name): material.value for name, material in body.materials.items()}
    names = list(body.materials)  # as sent: case folding would hide a name from the check
    content_mac = tokenizer.mac(idempotency.canonical(sorted(materials.items())))
    try:
        with db.session() as session:
            _refuse_sensitive(session, tokenizer, [body.version, *names], "part_materials")
            if not MATERIALS_VERSION_CODE.fullmatch(body.version):
                raise InvalidReferenceVersion("materials_version_invalid")
            created = _store_materials(session, body.version, content_mac, materials, user)
    except IntegrityError:
        with db.session() as session:
            existing = _material_set(session, body.version)
        if existing is None:
            raise
        if existing.content_mac != content_mac:
            raise Conflict("materials_version_exists") from None
        created = False
    log_event(
        "part_materials.loaded", actor=user.username, status="created" if created else "replayed"
    )
    return PartMaterialsOut(version=body.version, items=len(materials), created=created)


def _material_set(session: Session, version: str) -> PartMaterialSet | None:
    return session.scalars(
        select(PartMaterialSet).where(PartMaterialSet.version == version)
    ).first()


def _store_materials(
    session: Session, version: str, content_mac: str, materials: dict[str, str], user: User
) -> bool:
    existing = _material_set(session, version)
    if existing is not None:
        if existing.content_mac != content_mac:
            raise Conflict("materials_version_exists")
        return False
    material_set = PartMaterialSet(
        version=version, content_mac=content_mac, loaded_by=user.username
    )
    session.add(material_set)
    session.flush()
    session.add_all(
        PartMaterialEntry(set_id=material_set.id, item=item, material=material)
        for item, material in sorted(materials.items())
    )
    audit.record(
        session,
        actor=user.username,
        action="part_materials.loaded",
        target_id=str(material_set.id),
    )
    return True
