"""Replacements for the recognisers' entry point in intake tests (patterns, no values).

`use` swaps app.intake.free_text's call into app/privacy, so a test can make one page fail
or recognise only the policy number and the registration.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import pytest

from app.intake import free_text
from app.privacy import free_text as privacy_free_text
from app.privacy.free_text import RecognitionFailed, TokenisedText
from app.privacy.text import find_known

_POLICY_AND_PLATE = (
    ("policy.number", re.compile(r"\bPOL-[A-Z0-9-]+\d\b")),
    ("vehicle.plate", re.compile(r"\b[A-Z]{2} ?\d{1,2} ?[A-Z]{1,3} ?\d{4}\b")),
)

Entry = Callable[..., TokenisedText]


def policy_and_plate_only(
    session: Any, tokenizer: Any, text: str, known: dict[str, str] | None = None, **_k: Any
) -> Any:
    """Recognises the policy number and the registration and nothing else; declared
    values (known) are still replaced, as the real entry point does."""
    for span in reversed(find_known(text, known or {})):
        text = text[: span.start] + span.token + text[span.end :]
    issued: dict[str, set[str]] = {}
    for data_class, pattern in _POLICY_AND_PLATE:

        def token(match: re.Match[str], data_class: str = data_class) -> str:
            value = tokenizer.tokenise(session, data_class, match[0])
            issued.setdefault(data_class, set()).add(value)
            return str(value)

        text = pattern.sub(token, text)
    return TokenisedText(text, {c: frozenset(tokens) for c, tokens in issued.items()})


def failing_when(predicate: Callable[[str], bool], entry: Entry | None = None) -> Entry:
    """The real recognisers (or entry), except that text matching predicate fails."""
    inner = entry or privacy_free_text.tokenise_free_text_result

    def tokenise(session: Any, tokenizer: Any, text: str, *args: Any, **kwargs: Any) -> Any:
        if predicate(text):
            raise RecognitionFailed("residue", kwargs.get("stage", "free_text"))
        return inner(session, tokenizer, text, *args, **kwargs)

    return tokenise


def use(monkeypatch: pytest.MonkeyPatch, entry: Entry) -> None:
    monkeypatch.setattr(free_text, "tokenise_free_text_result", entry)
