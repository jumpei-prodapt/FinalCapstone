"""Policy wordings: loading a version and finding the one in force on a date (ADR-025, ADR-034).

A wording is the insurer's standard text, not personal data. A new version adds rows and
never edits one. Two versions of one product may not be in force on the same day (W19:
the database cannot refuse an overlap portably, so the loader does).
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import audit
from app.db import Database
from app.errors import Conflict
from app.models import PolicyClause, PolicyWording, User
from app.observability import log_event
from app.schemas import WordingIn, WordingOut


def load(db: Database, wording: WordingIn, user: User) -> WordingOut:
    try:
        with db.session() as session:
            out = _store(session, wording, user)
    except IntegrityError:
        # A load of the same version that committed first (uq_wording_product_version).
        raise Conflict("wording_exists") from None
    log_event("policy_wording.loaded", actor=user.username, outcome="created")
    return out


def _store(session: Session, wording: WordingIn, user: User) -> WordingOut:
    same_version = session.scalars(
        select(PolicyWording.id).where(
            PolicyWording.product_code == wording.product_code,
            PolicyWording.version == wording.version,
        )
    ).first()
    if same_version is not None:
        raise Conflict("wording_exists")
    if _overlapping(session, wording):
        raise Conflict("wording_period_overlaps")
    row = PolicyWording(
        product_code=wording.product_code,
        version=wording.version,
        effective_from=wording.effective_from,
        effective_to=wording.effective_to,
        title=wording.title,
    )
    session.add(row)
    session.flush()
    for clause in wording.clauses:
        session.add(
            PolicyClause(
                wording_id=row.id,
                clause_code=clause.clause_code,
                kind=clause.kind,
                title=clause.title,
                text=clause.text,
                page_start=clause.page_start,
                page_end=clause.page_end,
            )
        )
    session.flush()
    audit.record(
        session, actor=user.username, action="policy_wording.loaded", target_id=str(row.id)
    )
    return WordingOut(wording_id=row.id, product_code=row.product_code, version=row.version)


def _overlapping(session: Session, wording: WordingIn) -> bool:
    """True when an existing version of the product is in force on any day of this one."""
    query = select(PolicyWording.id).where(
        PolicyWording.product_code == wording.product_code,
        or_(
            PolicyWording.effective_to.is_(None),
            PolicyWording.effective_to > wording.effective_from,
        ),
    )
    if wording.effective_to is not None:
        query = query.where(PolicyWording.effective_from < wording.effective_to)
    return session.scalars(query).first() is not None


def in_force(session: Session, product_code: str, on: date) -> PolicyWording | None:
    """The version of the product in force on the date: effective_from inclusive,
    effective_to exclusive (ADR-025)."""
    return session.scalars(
        select(PolicyWording)
        .where(
            PolicyWording.product_code == product_code,
            PolicyWording.effective_from <= on,
            or_(PolicyWording.effective_to.is_(None), PolicyWording.effective_to > on),
        )
        .order_by(PolicyWording.effective_from.desc())
        .limit(1)
    ).first()


def clauses_by_code(session: Session, wording_id: int) -> dict[str, PolicyClause]:
    rows = session.scalars(select(PolicyClause).where(PolicyClause.wording_id == wording_id))
    return {clause.clause_code: clause for clause in rows}
