"""Documents whose text intake withheld (ADR-167, W327), derived from what is stored.

When a page cannot be tokenised, intake keeps no page text (fail closed, review F06), and
the document's OCR status stays `done` or `not_required`. Nothing new is stored to mark
it: a text intake (email, transcript, form) always gives its page text and a scan page read
by OCR has text, while only a photo's page has none. So a document that is not a photo and
has a page read (`done` or `not_required`) with no text, or only blank text, holds text
nobody can use. Blank pages count too: the safe direction, as they say nothing either.
The same rule as the copilot summary's unread pages (app/copilot/summary.py).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import ColumnElement, and_, exists, func, or_, select
from sqlalchemy.orm import Session

from app.domain import OcrStatus, SourceFormat
from app.models import Document, DocumentPage

# The warning code shown on a document (a fixed code, never free text). Derived on read,
# never a row of document_warnings, so the stored enum is unchanged.
TEXT_WITHHELD = "text_withheld"
READ = (OcrStatus.DONE, OcrStatus.NOT_REQUIRED)


def _blank(text: Any) -> ColumnElement[bool]:
    """Only spaces, tabs and line breaks. SQL trim() alone removes spaces only; this form
    runs the same on SQLite and PostgreSQL."""
    stripped = text
    for char in ("\n", "\r", "\t"):
        stripped = func.replace(stripped, char, "")
    return func.trim(stripped) == ""


def withheld() -> ColumnElement[bool]:
    """True for a Document row whose text was withheld; correlates with Document."""
    return and_(
        Document.source_format != SourceFormat.PHOTO,
        exists(
            select(DocumentPage.page_no).where(
                DocumentPage.document_id == Document.document_id,
                DocumentPage.ocr_status.in_(READ),
                or_(
                    DocumentPage.text_tokenised.is_(None),
                    _blank(DocumentPage.text_tokenised),
                ),
            )
        ),
    )


def is_withheld(session: Session, document_id: str) -> bool:
    found = session.scalar(
        select(Document.document_id).where(Document.document_id == document_id, withheld())
    )
    return found is not None
