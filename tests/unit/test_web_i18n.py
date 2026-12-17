"""The web UI's English/Japanese switch (ADR-151, third revision): every wrapped text has a
Japanese entry, and a switch changes only the screen wording, never a code."""

from __future__ import annotations

import re
from pathlib import Path

from web import i18n

TEMPLATES = Path(__file__).resolve().parents[2] / "web" / "templates"
# t("...") in text and t('...') inside attribute values.
WRAPPED = re.compile(r"""\bt\(\s*(?:"((?:[^"\\]|\\.)+)"|'((?:[^'\\]|\\.)+)')\s*\)""")


def test_every_wrapped_text_has_a_japanese_entry() -> None:
    missing = sorted(
        {
            (double or single).replace('\\"', '"')
            for path in TEMPLATES.rglob("*.html")
            for double, single in WRAPPED.findall(path.read_text("utf-8"))
        }
        - set(i18n.JA)
    )
    assert not missing, missing


def test_no_japanese_entry_names_a_rejection() -> None:
    for word in ("却下", "拒否", "否認", "不払"):
        assert not [k for k, v in i18n.JA.items() if word in v], word


def test_the_languages_are_english_and_japanese() -> None:
    assert i18n.LANGS == ("en", "ja")


def test_every_label_drawn_through_t_from_code_has_a_japanese_entry() -> None:
    """The screens also pass words from code to t(): status tags, steps, tabs, the next
    step's button, filters and the oversight links."""
    from web import claim_screens, display, main

    words = {
        *(text for text, _ in display.STATUS_TAGS.values()),
        *display.STEPS,
        *claim_screens.LABELS.values(),
        *(text for text, _ in claim_screens.NEXT_BY_STATUS.values()),
        *(text for text, _ in claim_screens.NEXT_BY_STEP),
        *main.FILTERS.values(),
        "My work",
        "Claims",
        "Approvals",
        "Investigations",
        "Oversight",
        "AI monitoring",
        "Fraud signals",
        "Security events",
    }
    assert not sorted(words - set(i18n.JA))


def test_a_whole_token_is_recognised_and_plain_text_is_not() -> None:
    from web import display

    assert display.is_token("tok_name_" + "a2" * 10)
    assert not display.is_token("Adyar, Chennai")
    assert not display.is_token("near tok_name_" + "a2" * 10)
    assert not display.is_token(None)
