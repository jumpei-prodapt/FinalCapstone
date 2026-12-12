"""Tokenise a document's text and file name before anything keeps or returns them.

The recognisers live in app/privacy (ADR-028); their entry point is
tokenise_free_text(session, tokenizer, text, known). Intake fails closed: if the entry
point is missing or raises, the text is neither stored nor returned (None), the encrypted
original is still kept, and the document waits for a person. The call runs in a savepoint,
so vault rows written by a failed attempt are rolled back with it.
"""

from __future__ import annotations

import importlib
from collections.abc import Callable
from typing import cast

from sqlalchemy.orm import Session

from app.observability import log_event
from app.privacy.tokens import Tokenizer

TokeniseFreeText = Callable[[Session, Tokenizer, str, dict[str, str] | None], str]

_ENTRY_POINT = "tokenise_free_text"
_MODULES = ("app.privacy", "app.privacy.free_text", "app.privacy.recognisers", "app.privacy.text")


def _entry_point() -> TokeniseFreeText | None:
    for name in _MODULES:
        try:
            module = importlib.import_module(name)
        except ModuleNotFoundError as exc:
            if exc.name != name:
                raise  # the module exists but a dependency of it is missing: not hidden
            continue
        found = getattr(module, _ENTRY_POINT, None)
        if callable(found):
            return cast(TokeniseFreeText, found)
    return None


def tokenise(
    session: Session,
    tokenizer: Tokenizer,
    text: str,
    known: dict[str, str] | None = None,
    *,
    stage: str = "document_text",
) -> str | None:
    """The tokenised text, or None when it cannot be tokenised (then it is not kept)."""
    try:
        entry = _entry_point()
    except ImportError as exc:  # a recogniser module that fails to import: fail closed
        log_event(
            "intake.text_withheld",
            stage=stage,
            reason="recogniser_import_failed",
            error_type=type(exc).__name__,
        )
        return None
    if entry is None:
        log_event("intake.text_withheld", stage=stage, reason="recogniser_unavailable")
        return None
    try:
        with session.begin_nested():
            return entry(session, tokenizer, text, known)
    except Exception as exc:  # noqa: BLE001 - fail closed on any failure; text never logged
        log_event(
            "intake.text_withheld",
            stage=stage,
            reason="tokenisation_failed",
            error_type=type(exc).__name__,
        )
        return None
