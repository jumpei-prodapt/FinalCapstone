"""Append-only audit log with a hash chain.

Every row stores sha256(previous hash + its own canonical content), so editing or deleting
a row breaks verification from that point on. Rows hold ids, actions, outcomes and reason
codes only, never personal values.

Allowed actions are recorded in the business transaction (they commit or roll back with
it). Denials are recorded in their own transaction, because the refused operation rolls back.
"""

from __future__ import annotations

import hashlib
import json

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.db import Database
from app.models import AuditEvent, utcnow

GENESIS = "0" * 64
ALLOWED = "allowed"
DENIED = "denied"
_CHAIN_LOCK_ID = 7_301_418  # advisory lock key that serialises appends on PostgreSQL


def _digest(prev_hash: str, event: AuditEvent) -> str:
    content = json.dumps(
        [
            event.ts,
            event.actor,
            event.action,
            event.outcome,
            event.claim_id,
            event.target_id,
            event.reason,
        ],
        separators=(",", ":"),
    )
    return hashlib.sha256((prev_hash + content).encode()).hexdigest()


def record(
    session: Session,
    *,
    actor: str,
    action: str,
    outcome: str = ALLOWED,
    claim_id: str | None = None,
    target_id: str | None = None,
    reason: str | None = None,
) -> AuditEvent:
    bind = session.get_bind()
    if bind.dialect.name == "postgresql":
        session.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": _CHAIN_LOCK_ID})
    last = session.scalars(select(AuditEvent).order_by(AuditEvent.id.desc()).limit(1)).first()
    event = AuditEvent(
        ts=utcnow().isoformat(),
        actor=actor,
        action=action,
        outcome=outcome,
        claim_id=claim_id,
        target_id=target_id,
        reason=reason,
        prev_hash=last.hash if last else GENESIS,
        hash="",
    )
    event.hash = _digest(event.prev_hash, event)
    session.add(event)
    session.flush()
    return event


def record_denial(
    db: Database,
    *,
    actor: str,
    action: str,
    reason: str,
    claim_id: str | None = None,
    target_id: str | None = None,
) -> None:
    with db.session() as session:
        record(
            session,
            actor=actor,
            action=action,
            outcome=DENIED,
            claim_id=claim_id,
            target_id=target_id,
            reason=reason,
        )


def events(db: Database, claim_id: str | None = None) -> list[AuditEvent]:
    with db.session() as session:
        query = select(AuditEvent).order_by(AuditEvent.id)
        if claim_id is not None:
            query = query.where(AuditEvent.claim_id == claim_id)
        return list(session.scalars(query))


def verify_chain(db: Database) -> bool:
    with db.session() as session:
        prev = GENESIS
        for event in session.scalars(select(AuditEvent).order_by(AuditEvent.id)):
            if event.prev_hash != prev or event.hash != _digest(prev, event):
                return False
            prev = event.hash
        return True


def count(db: Database) -> int:
    with db.session() as session:
        return int(session.scalar(select(func.count(AuditEvent.id))) or 0)
