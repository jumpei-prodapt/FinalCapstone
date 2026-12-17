"""The screen language (ADR-151, third revision): English with Japanese subtitles by default,
or Japanese, as a UI preference kept in the web session.

`t("English text")` in a template returns the Japanese text when the session's language is
"ja" and the text is listed here; otherwise the English text. Only fixed screen wording is
listed. The API's codes, its values and the fixed sentences for its refusals stay as they
are, so a code on screen is the code in the audit trail.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from jinja2 import pass_context
from jinja2.runtime import Context

LANGS = ("en", "ja")

# English screen text → Japanese; a data file, so the long sentences stay readable.
JA: dict[str, str] = json.loads(
    (Path(__file__).resolve().parent / "i18n_ja.json").read_text(encoding="utf-8")
)


@pass_context
def t(context: Context, text: str) -> str:
    """The text in the session's language (see the module docstring)."""
    session: Any = context.get("session")
    if getattr(session, "lang", "en") == "ja":
        return JA.get(text, text)
    return text
