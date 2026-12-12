"""Tokenise a document's text and file name before anything keeps or returns them.

The recognisers live in app/privacy (ADR-031). Intake fails closed: when recognition
fails (RecognitionFailed), the text is neither stored nor returned (None), the encrypted
original is still kept, and the document waits for a person. The call runs in a savepoint,
so vault rows written by a failed attempt are rolled back with it. Only the failure's
reason and stage (constants) are logged, never the text.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.observability import log_event
from app.privacy.free_text import (
    RecognitionFailed,
    TokenisedText,
    tokenise_file_name,
    tokenise_free_text_result,
)
from app.privacy.tokens import Tokenizer

__all__ = ["TokenisedText", "tokenise", "tokenise_name"]


def tokenise(
    session: Session,
    tokenizer: Tokenizer,
    text: str,
    known: dict[str, str] | None = None,
    *,
    stage: str,
) -> TokenisedText | None:
    """The tokenised text with the tokens it holds, or None (then it is not kept)."""
    try:
        with session.begin_nested():
            return tokenise_free_text_result(session, tokenizer, text, known, stage=stage)
    except RecognitionFailed as failure:
        log_event("intake.text_withheld", stage=failure.stage, reason=failure.reason)
        return None


def tokenise_name(
    session: Session,
    tokenizer: Tokenizer,
    name: str,
    known: dict[str, str] | None = None,
    *,
    stage: str = "intake.file_name",
) -> str | None:
    """The tokenised file name (extension kept), or None (then it is not kept)."""
    try:
        with session.begin_nested():
            return tokenise_file_name(session, tokenizer, name, known, stage=stage).text
    except RecognitionFailed as failure:
        log_event("intake.text_withheld", stage=failure.stage, reason=failure.reason)
        return None
