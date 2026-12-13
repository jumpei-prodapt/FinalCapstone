"""Investigation notes: written and read by the investigator only (ADR-078, NEG-FRAUD-NOTES).

A note is tokenised when written, like any free text, and kept in its own table. Nothing
else reads that table: notes are never chunked or embedded, never a copilot tool result,
never a summary input and never a citation target, for any role. The role is checked
before the case is looked up, so a refusal confirms nothing about which cases exist.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, select
from sqlalchemy.orm import Mapped, mapped_column

from app import audit
from app.claims import known_values
from app.copilot.schemas import NoteAddedOut, NoteOut
from app.db import Database
from app.domain import Role
from app.errors import Forbidden, NotFound
from app.models import Base, InvestigationCase, User, utcnow
from app.observability import log_event
from app.privacy.free_text import tokenise_free_text
from app.privacy.tokens import Tokenizer

NOTE_ROLES = frozenset({Role.INVESTIGATOR})


class InvestigationNote(Base):
    """One note on an investigation case, tokenised. Read only through the notes route."""

    __tablename__ = "investigation_notes"
    __table_args__ = (Index("ix_investigation_notes_case", "case_id"),)

    note_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    case_id: Mapped[str] = mapped_column(ForeignKey("investigation_cases.case_id"))
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"))
    author: Mapped[str] = mapped_column(String(64))
    text_tokenised: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


def _authorise(db: Database, user: User, action: str) -> None:
    if Role(user.role) not in NOTE_ROLES:
        audit.record_denial(db, actor=user.username, action=action, reason="role")
        log_event("access.denied", actor=user.username, reason="role", stage=action)
        raise Forbidden("role")


def _case(db: Database, case_id: str) -> InvestigationCase:
    with db.session() as session:
        case = session.get(InvestigationCase, case_id)
        if case is None:
            raise NotFound("case_not_found")
        session.expunge(case)
        return case


def add(db: Database, tokenizer: Tokenizer, case_id: str, text: str, user: User) -> NoteAddedOut:
    _authorise(db, user, "investigation.note_add")
    claim_id = _case(db, case_id).claim_id
    note_id = str(uuid.uuid4())
    with db.session() as session:
        stored = tokenise_free_text(
            session,
            tokenizer,
            text,
            known_values(session, tokenizer, claim_id),
            stage="investigation.note",
        )
        note = InvestigationNote(
            note_id=note_id,
            case_id=case_id,
            claim_id=claim_id,
            author=user.username,
            text_tokenised=stored,
        )
        session.add(note)
        session.flush()
        created_at = note.created_at
        audit.record(
            session,
            actor=user.username,
            action="investigation.note_added",
            claim_id=claim_id,
            target_id=note_id,
        )
    log_event("investigation.note_added", claim_id=claim_id, case_id=case_id, actor=user.username)
    return NoteAddedOut(
        note_id=note_id, case_id=case_id, author=user.username, created_at=created_at
    )


def list_for_case(db: Database, case_id: str, user: User) -> list[NoteOut]:
    _authorise(db, user, "investigation.note_view")
    claim_id = _case(db, case_id).claim_id
    with db.session() as session:
        rows = session.scalars(
            select(InvestigationNote)
            .where(InvestigationNote.case_id == case_id)
            .order_by(InvestigationNote.created_at, InvestigationNote.note_id)
        ).all()
        out = [
            NoteOut(
                note_id=row.note_id,
                author=row.author,
                created_at=row.created_at,
                text=row.text_tokenised,
            )
            for row in rows
        ]
        audit.record(
            session,
            actor=user.username,
            action="investigation.notes_viewed",
            claim_id=claim_id,
            target_id=case_id,
        )
    return out
