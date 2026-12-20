"""Time of the spoken-number rules on worst-case text at the size limit (ADR-182).

`app/privacy/spoken.py` reads every word of a text and may bridge one other word inside a
number; `tokenise_free_text` then runs the recognisers over the view, and the gateway's
scan runs the guard again. A pattern or a loop that is super-linear in the length of a run
would let one upload or one prompt stop a request thread (TOK-3). Each input here is built
to `MAX_TEXT_CHARS` from the unit that was slowest or nearest a bridge or a threshold when
measured on 2026-12-20 (evidence/security-verification-2026-12-20.md, 20 inputs, 6 calls,
100,000 and 500,000 characters): one run of number words as long as the text, digit words
with another word between runs, a code in halves, "x ray" and single written digits.

The bound is loose on purpose so a slow CI runner passes; a super-linear rule over half a
million characters takes minutes, not seconds.
"""

from __future__ import annotations

import time
from collections.abc import Callable

import pytest
from cryptography.fernet import Fernet

from app.privacy.free_text import (
    MAX_TEXT_CHARS,
    RecognitionFailed,
    tokenise_for_measurement_only,
)
from app.privacy.scan import holds_clear_value
from app.privacy.spoken import find_spoken, spoken_findings, spoken_view
from app.privacy.tokens import Tokenizer

TOKENIZER = Tokenizer("t" * 32, Fernet.generate_key().decode())
BOUND_SECONDS = 20.0

# The slowest inputs at the size limit, measured on 2026-12-20 (seconds on the author's
# machine: tokenise / gateway scan / spoken view).
UNITS = {
    # one run as long as the text
    "digit_words": "one two three four five six seven eight nine zero ",
    "digit_other": "one apple two pear three plum ",  # an other word between runs: the bridge
    "code_halves": "w b two zero h c x five nine nine six q ",  # 2.72 / 2.28 / 0.47
    "x_ray": "x ray x ray one ",  # 2.80, the slowest tokenisation
    "written_single": "9 8 1 2 ",  # 2.23 / 2.20 / 0.53, the slowest view
}
# Tokenisation and the scan for the three slowest only, to keep the suite short.
SLOWEST = ("code_halves", "written_single", "x_ray")


def _text(unit: str) -> str:
    return (unit * (MAX_TEXT_CHARS // len(unit) + 1))[:MAX_TEXT_CHARS]


def _timed(call: Callable[[], object]) -> float:
    started = time.perf_counter()
    try:
        call()
    except RecognitionFailed:
        pass  # holding the text is an answer too; only the time is measured here
    return time.perf_counter() - started


@pytest.mark.parametrize("name", sorted(UNITS))
def test_the_spoken_view_and_guard_take_linear_time_at_the_size_limit(name: str) -> None:
    text = _text(UNITS[name])
    assert len(text) == MAX_TEXT_CHARS
    for step in (
        lambda: spoken_view(text),
        lambda: spoken_findings(text),
        lambda: find_spoken(text, {}, []),
    ):
        assert _timed(step) < BOUND_SECONDS, name


@pytest.mark.parametrize("name", SLOWEST)
def test_tokenisation_and_the_gateway_scan_take_linear_time_at_the_size_limit(
    name: str,
) -> None:
    text = _text(UNITS[name])
    assert _timed(lambda: tokenise_for_measurement_only(TOKENIZER, text, {})) < BOUND_SECONDS
    assert _timed(lambda: holds_clear_value(text)) < BOUND_SECONDS
