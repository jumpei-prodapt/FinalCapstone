"""Tables of the copilot package: investigation notes (ADR-078).

Imported explicitly by app.main before the schema is created, so the table never depends
on which routes happen to be installed.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base, utcnow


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
