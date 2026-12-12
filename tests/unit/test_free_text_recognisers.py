"""The free-text recognisers on their own (ADR-031): what they mask, what they keep.

The canary texts prove each required class is found in the shapes the leak tests use; the
non-canary cases prove the rules find kinds of values, not the canaries."""

import time

import pytest

from app.privacy.free_text import TOKEN, residue
from app.privacy.recognisers import find_spans, verhoeff_valid
from harness.leak_scan import LeakScanner
from tests.support import documents, free_text
from tests.support.forms import canary

SCANNER = LeakScanner.from_file()


def _masked(text: str) -> str:
    for span in reversed(find_spans(text)):
        text = text[: span.start] + "tok_test_masked" + text[span.end :]
    return text


def _classes(text: str) -> set[str]:
    return {span.data_class for span in find_spans(text)}


CANARY_TEXTS = {
    "letter": free_text.every_canary_letter,
    "email": lambda: documents.email_text(free_text.every_canary_email()),
    "transcript": lambda: free_text.every_canary_transcript().decode("utf-8"),
    "pdf-text-layer": lambda: free_text.every_canary_report_pdf().decode("latin-1"),
    "cl-30418-undeclared": free_text.undeclared_in_cl_30418,
    "file-name": lambda: f"{canary('vehicle.plate')} {canary('personal.name')}.pdf",
}


@pytest.mark.parametrize("name", sorted(CANARY_TEXTS))
def test_every_canary_class_is_masked_in_each_channel_shape(name: str) -> None:
    text = CANARY_TEXTS[name]()
    assert SCANNER.scan(text), "positive control: the text carries canaries"
    masked = _masked(text)
    assert SCANNER.scan(masked) == []
    assert residue(masked) == []


def test_the_letter_keeps_its_ordinary_words() -> None:
    masked = _masked(free_text.every_canary_letter())
    for phrase in (
        "rear bumper",
        "Chassis number",
        "engine number",
        "IFSC",
        "UPI id",
        "1 December 2026",
        "Please call me on",
        "I live at",
        "treated for",
    ):
        assert phrase in masked, phrase


@pytest.mark.parametrize(
    ("text", "data_class"),
    [
        ("Caller gave Aadhaar 2345 6789 0123 for KYC.", "personal.aadhaar"),
        ("PAN ABCPD1234E for the TDS.", "personal.pan"),
        ("My car KA 05 MN 2026 was hit.", "vehicle.plate"),
        ("Chassis number MA1TB2CD3EF456789.", "vehicle.vin"),
        ("engine number G4FG8U123456.", "vehicle.engine"),
        ("DL KA05 20150123456 was shown.", "personal.licence"),
        ("Pay to account 001234567890.", "financial.account"),
        ("(IFSC SBIN0001234)", "financial.ifsc"),
        ("Refund to suresh.iyer@okaxis please.", "financial.upi"),
        ("Write to deepa.nair7@gmail.com today.", "personal.email"),
        ("Call 9840012345 after six.", "personal.phone"),
        ("insured under policy OG-24-1234-56789012.", "policy.number"),
        ("I live at 12 Gandhi Road, Mylapore, Chennai 600004.", "personal.address"),
        ("Send it to Flat 4B, Green Park Apartments, Pune.", "personal.address"),
        ("He was treated for a hairline fracture of the left wrist.", "health.diagnosis"),
        ("The doctor noted lower back pain.", "health.diagnosis"),
        ("Regards,\nLakshmi Venkataraman", "personal.name"),
        ("Caller: my name is suresh iyer, the car was hit.", "personal.name"),
        ("From: Anil Reddy <anil@example.org>", "personal.name"),
    ],
)
def test_non_canary_values_are_found_by_their_kind(text: str, data_class: str) -> None:
    assert data_class in _classes(text)


def test_verhoeff_accepts_a_valid_number_and_rejects_one_digit_changed() -> None:
    valid = next(f"23456789012{d}" for d in "0123456789" if verhoeff_valid(f"23456789012{d}"))
    assert verhoeff_valid(valid)
    assert not verhoeff_valid(valid[:-1] + str((int(valid[-1]) + 1) % 10))


@pytest.mark.parametrize(
    "text",
    [
        "Rear-end collision at a signal; rear bumper and boot lid damaged.",
        "Own damage only, no injury to anyone.",
        "Accident on 01/12/2026 near Adyar, Chennai.",
        "The garage estimate is ₹1,80,000 for claim CL-30418.",
        "Repair per approved estimate under clause OD-2.1.",
        "Wear and tear and a flat tyre are excluded.",
    ],
)
def test_ordinary_claim_text_is_left_readable(text: str) -> None:
    assert find_spans(text) == []


def test_tokens_already_in_the_text_are_not_masked_again() -> None:
    text = "Account tok_acct_abcdefghij2345672345 and PAN tok_pan_abcdefghij2345672345."
    protected = [(m.start(), m.end()) for m in TOKEN.finditer(text)]
    assert len(protected) == 2
    assert find_spans(text, protected) == []


def test_the_self_check_sees_each_loose_shape_outside_tokens() -> None:
    assert residue("ref 1234567890") == ["long_digits"]
    assert residue("x@y") == ["handle"]
    assert residue("code abcde1234f") == ["pan_shape"]
    assert residue("1ABCDEFGHJKLMNPRS") == ["vin_shape"]
    assert residue("paid to tok_acct_1234567890123456789a") == []


@pytest.mark.parametrize(
    "text", ["a-" * 50_000, "x." * 50_000, "a" * 100_000 + "@", "Abc " * 25_000]
)
def test_long_adversarial_runs_take_linear_time(text: str) -> None:
    """Unbounded runs (an e-mail pattern over 'a-a-a-...') used to take seconds per 20,000
    characters; at the 500,000-character limit that is a denial of service. About 25 ms
    each when measured on 2026-12-12; the bound is loose so a slow CI runner passes."""
    started = time.perf_counter()
    find_spans(text)
    assert time.perf_counter() - started < 3.0
