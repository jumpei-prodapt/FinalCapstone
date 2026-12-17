"""The web UI's Japanese/English switch (ADR-151, third revision): every wrapped text has a
Japanese entry, and a switch changes only the screen wording, never a code."""

from __future__ import annotations

import re
from pathlib import Path

from web import i18n

TEMPLATES = Path(__file__).resolve().parents[2] / "web" / "templates"
WRAPPED = re.compile(r"""\bt\(\s*"((?:[^"\\]|\\.)+)"\s*\)""")


def test_every_wrapped_text_has_a_japanese_entry() -> None:
    missing = sorted(
        {
            text.replace('\\"', '"')
            for path in TEMPLATES.rglob("*.html")
            for text in WRAPPED.findall(path.read_text("utf-8"))
        }
        - set(i18n.JA)
    )
    assert not missing, missing


def test_no_japanese_entry_names_a_rejection() -> None:
    for word in ("却下", "拒否", "否認", "不払"):
        assert not [k for k, v in i18n.JA.items() if word in v], word


def test_the_languages_are_english_and_japanese() -> None:
    assert i18n.LANGS == ("en", "ja")
