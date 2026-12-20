"""Time of the hospital-identifier rules and the detector on worst-case text (ADR-181).

`medical_identifiers` reads a value after every label it finds, `doctor_registrations`
looks back up to 240 characters for a doctor before every "Reg. No.", and the detector
(`app/intake/medical.py::looks_medical`) runs its patterns over all pages of an upload. A
super-linear rule would let one upload stop a request thread (TOK-9). Each input is built
to `MAX_TEXT_CHARS` from a unit that was among the slowest when measured on 2026-12-20
(evidence/security-verification-2026-12-20.md: 18 inputs, 6 calls, 100,000 and 500,000
characters, linear growth): labels with no value, labels with long values, registration
labels with and without a doctor, spaced and look-alike labels.

The bound is loose on purpose so a slow CI runner passes.
"""

from __future__ import annotations

import time
from collections.abc import Callable

import pytest
from cryptography.fernet import Fernet

from app.intake.medical import looks_medical
from app.privacy.free_text import (
    MAX_TEXT_CHARS,
    RecognitionFailed,
    tokenise_for_measurement_only,
)
from app.privacy.recognisers import doctor_registrations, medical_identifiers
from app.privacy.scan import holds_clear_value
from app.privacy.tokens import Tokenizer

TOKENIZER = Tokenizer("m" * 32, Fernet.generate_key().decode())
BOUND_SECONDS = 20.0

# Seconds measured at the size limit on the author's machine: tokenise / gateway scan.
UNITS = {
    "ipd_no": "i p d no ",  # 2.87 / 2.37, the slowest
    "value_groups": "UHID 1a 2b 3c 4d 5e 6f ",  # 2.81 / 2.14
    "mlc_label": "M.L.C. No. ",  # 2.79
    "reg_no_doctor": "Reg. No. 12345 ",  # 2.54; slowest find_spans (1.66)
    "reg_with_doctor": "Dr. A\nReg. No. ",  # every label looks back for a doctor
    "uhid_label_only": "UHID ",  # a label every five characters, no value
}
SLOWEST = ("ipd_no", "mlc_label", "value_groups")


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
def test_the_hospital_rules_and_the_detector_take_linear_time_at_the_size_limit(
    name: str,
) -> None:
    text = _text(UNITS[name])
    assert len(text) == MAX_TEXT_CHARS
    for step in (
        lambda: list(medical_identifiers(text)),
        lambda: list(doctor_registrations(text)),
        lambda: looks_medical([text]),
    ):
        assert _timed(step) < BOUND_SECONDS, name


@pytest.mark.parametrize("name", SLOWEST)
def test_tokenisation_and_the_gateway_scan_of_hospital_labels_take_linear_time(
    name: str,
) -> None:
    text = _text(UNITS[name])
    assert _timed(lambda: tokenise_for_measurement_only(TOKENIZER, text, {})) < BOUND_SECONDS
    assert _timed(lambda: holds_clear_value(text)) < BOUND_SECONDS
