"""Append-only audit log with a hash chain.

Every row stores sha256(previous hash + its own sequence number and canonical content), so
editing, deleting, reordering or renumbering a row breaks verification. A chain head row
holds the last sequence number and hash: each append locks and advances it first (which
serialises appends on SQLite and PostgreSQL alike), and verification compares the last row
with it, so dropping the newest rows is detected too. Rows hold ids, actions, outcomes and
reason codes only, never personal values.

Allowed actions are recorded in the business transaction (they commit or roll back with
it). Denials are recorded in their own transaction, because the refused operation rolls back.
"""

from __future__ import annotations

import hashlib
import json

from sqlalchemy import func, select, update
from sqlalchemy.dialects import postgresql, sqlite
from sqlalchemy.orm import Session

from app.db import Database
from app.models import AuditEvent, AuditHead, utcnow
from app.tracing import note_claim

GENESIS = "0" * 64
ALLOWED = "allowed"
DENIED = "denied"
_HEAD_ID = 1

# Investigation-note activity (a note added or read, or refused) stays inside the
# investigation unit (ADR-078): a view of the log for anyone else leaves these rows out,
# since a row's target is the note id. Shared by the copilot's claim history and the
# workbench's audit trail (ADR-098).
INVESTIGATION_NOTE_PREFIX = "investigation.note"


def is_note_activity(action: str) -> bool:
    return action.startswith(INVESTIGATION_NOTE_PREFIX)


def _digest(prev_hash: str, event: AuditEvent) -> str:
    content = json.dumps(
        [
            event.id,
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


def _advance_head(session: Session) -> tuple[int, str]:
    """Lock the head and take the next sequence number; returns it and the previous hash.
    The UPDATE is the append's first write, so concurrent appends queue behind it."""
    advance = (
        update(AuditHead)
        .where(AuditHead.id == _HEAD_ID)
        .values(seq=AuditHead.seq + 1)
        .returning(AuditHead.seq, AuditHead.hash)
    )
    row = session.execute(advance).first()
    if row is None:
        dialect = postgresql if session.get_bind().dialect.name == "postgresql" else sqlite
        session.execute(
            dialect.insert(AuditHead)
            .values(id=_HEAD_ID, seq=0, hash=GENESIS)
            .on_conflict_do_nothing(index_elements=["id"])
        )
        row = session.execute(advance).one()
    return int(row.seq), str(row.hash)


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
    note_claim(claim_id)  # the request's trace belongs to this claim (ADR-115)
    seq, prev_hash = _advance_head(session)
    event = AuditEvent(
        id=seq,
        ts=utcnow().isoformat(),
        actor=actor,
        action=action,
        outcome=outcome,
        claim_id=claim_id,
        target_id=target_id,
        reason=reason,
        prev_hash=prev_hash,
        hash="",
    )
    event.hash = _digest(prev_hash, event)
    session.add(event)
    session.flush()
    session.execute(update(AuditHead).where(AuditHead.id == _HEAD_ID).values(hash=event.hash))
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


def head_seq(session: Session) -> int:
    """The sequence number of the latest row. A stage reads it before its inputs and keeps
    it on its completion row (READ_MARK), so the recommendation can tell what arrived after
    the run read the claim (ADR-060, ADR-066)."""
    return int(session.scalar(select(AuditHead.seq).where(AuditHead.id == _HEAD_ID)) or 0)


# The reason of a stage's completion row that says up to which row the run read its inputs.
READ_MARK = "read:"


def read_mark(seq: int) -> str:
    return f"{READ_MARK}{seq}"


def events(db: Database, claim_id: str | None = None) -> list[AuditEvent]:
    with db.session() as session:
        query = select(AuditEvent).order_by(AuditEvent.id)
        if claim_id is not None:
            query = query.where(AuditEvent.claim_id == claim_id)
        return list(session.scalars(query))


def verify_chain(db: Database) -> bool:
    """True if the rows form one unbroken chain 1..n that ends at the recorded head."""
    with db.session() as session:
        prev, seq = GENESIS, 0
        for event in session.scalars(select(AuditEvent).order_by(AuditEvent.id)):
            seq += 1
            if event.id != seq or event.prev_hash != prev or event.hash != _digest(prev, event):
                return False
            prev = event.hash
        head = session.get(AuditHead, _HEAD_ID)
        if head is None:
            return seq == 0
        return head.seq == seq and head.hash == prev


def count(db: Database) -> int:
    with db.session() as session:
        return int(session.scalar(select(func.count(AuditEvent.id))) or 0)
