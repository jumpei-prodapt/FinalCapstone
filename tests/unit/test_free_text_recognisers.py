"""The free-text recognisers on their own (ADR-031): what they mask, what they keep.

The canary texts prove each required class is found in the shapes the leak tests use; the
non-canary cases prove the rules find kinds of values, not the canaries."""

import time

import pytest

from app.privacy.free_text import residue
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


@pytest.mark.parametrize(
    ("number", "valid"),
    # Verhoeff's published example (236 has check digit 3), one digit changed, two
    # neighbours swapped (the error class the check is designed to catch), and the
    # Aadhaar test number UIDAI publishes for developers (eval/canaries.json notes it).
    [("2363", True), ("2364", False), ("3263", False)],
)
def test_verhoeff_matches_published_vectors(number: str, valid: bool) -> None:
    assert verhoeff_valid(number) is valid


def test_verhoeff_accepts_the_published_aadhaar_test_number() -> None:
    assert verhoeff_valid(canary("personal.aadhaar").replace(" ", ""))


@pytest.mark.parametrize(
    "text",
    [
        "Rear-end collision at a signal; rear bumper and boot lid damaged.",
        "Own damage only, no injury to anyone.",
        "Accident on 01/12/2026 near Adyar, Chennai.",
        "The garage estimate is ₹1,80,000 for claim CL-30418.",
        "Repair per approved estimate under clause OD-2.1.",
        "Wear and tear and a flat tyre are excluded.",
        "The car was parked on the hard shoulder of the road.",
        "Rear bumper damage, estimate INR 150000.",
        "Front bumper, bonnet repair estimate 185000.",
        "The driver was not at fault, estimate Rs 120000.",
        "Engine Protect and Return to Invoice add-ons apply; Roadside Assistance was called.",
        "Her Maruti Suzuki Swift was hit by a Hyundai Creta.",
    ],
)
def test_ordinary_claim_text_is_left_readable(text: str) -> None:
    assert find_spans(text) == []


def test_a_negation_stays_readable_next_to_a_masked_diagnosis() -> None:
    masked = _masked("Claimant reported no fracture and no injury.")
    assert masked == "Claimant reported no tok_test_masked and no injury."


def test_a_diagnosis_cue_stops_at_but() -> None:
    masked = _masked("The driver was treated for bruises, but no damage to the car.")
    assert masked.endswith(", but no damage to the car.")


def test_protected_ranges_are_not_masked_again() -> None:
    text = "Account XXXXXXXXXXXXXX was declared."
    assert find_spans(text, [(8, 22)]) == []


def test_the_self_check_sees_each_loose_shape_outside_issued_tokens() -> None:
    assert residue("ref 1234567890") == ["long_digits"]
    assert residue("ref 1234 5678 9012") == ["long_digits"]
    assert residue("x@y") == ["handle"]
    assert residue("code abcde1234f") == ["pan_shape"]
    assert residue("code ABCDE 1234 F") == ["pan_shape"]
    assert residue("1ABCDEFGHJKLMNPRS") == ["vin_shape"]
    text = "paid to tok_acct_1234567890123456789a"
    assert residue(text) == ["long_digits"], "a token-like string is not trusted"
    assert residue(text, [(8, len(text))]) == [], "an issued token range is skipped"


@pytest.mark.parametrize(
    ("data_class", "nth", "cut"),
    [
        ("personal.pan", 0, 5),
        ("financial.ifsc", 0, 6),
        ("vehicle.vin", 0, 9),
        ("financial.account", 0, 7),
        ("personal.phone", 0, 9),
        ("vehicle.plate", 0, 11),
        ("personal.aadhaar", 0, 12),
    ],
)
def test_a_value_split_by_a_space_is_still_masked(data_class: str, nth: int, cut: int) -> None:
    """Regression (review 2026-12-12): a space inside a fixed-format value hid it."""
    value = canary(data_class, nth)
    text = f"Please note {value[:cut]} {value[cut:]} for the file."
    assert SCANNER.scan(text), "positive control"
    assert SCANNER.scan(_masked(text)) == []


@pytest.mark.parametrize(
    "text",
    [
        "Engine No.G4FG8U123456 was checked.",
        "Engine number:G4FG8U123456",
        "policy number:OG-24-1234-56789012",
        "account:001234567890",
    ],
)
def test_a_cue_followed_directly_by_its_value_is_masked(text: str) -> None:
    """Regression (review 2026-12-12): a sign touching the value defeated the cue."""
    assert residue(_masked(text)) == []
    assert not any(c.isdigit() for c in _masked(text).replace("tok_test_masked", ""))


def test_an_account_after_its_cue_is_an_account_even_if_it_looks_like_a_phone() -> None:
    assert _classes("Pay to account 9840012345 please.") == {"financial.account"}


def test_the_display_name_of_a_sender_is_masked_without_a_header() -> None:
    assert "personal.name" in _classes("Anil <anil@example.org>")


@pytest.mark.parametrize(
    "text",
    [
        "a-" * 50_000,
        "x." * 50_000,
        "a" * 100_000 + "@",
        "Abc " * 25_000,
        "From:" + " " * 20_000 + "x",  # an e-mail header without its address
        "No. 1" + ", Abc" * 20_000,
        "Flat 1 " + " " * 20_000,
        "I live at " * 5_000 + "600020",
        "AB 12 " * 20_000,
        # a role word many times on one line: each used to re-read the line back to its
        # start (review 2026-12-16, ADR-156)
        "driver is " * 20_000,
    ],
)
def test_long_adversarial_runs_take_linear_time(text: str) -> None:
    """Unbounded runs (an e-mail pattern over 'a-a-a-...') used to take seconds per 20,000
    characters; at the 500,000-character limit that is a denial of service. About 25 ms
    each when measured on 2026-12-12; the bound is loose so a slow CI runner passes."""
    started = time.perf_counter()
    find_spans(text)
    assert time.perf_counter() - started < 3.0


@pytest.mark.parametrize(
    "text",
    [
        "Vintage 1982 model AB12 restored last year.",
        "Framework 2024 rules apply to the claim.",
        "Acme 1234567 Ltd sent the invoice.",
        "Photos 2024 and 2025 attached.",
    ],
)
def test_a_short_cue_inside_a_longer_word_is_not_a_cue(text: str) -> None:
    """The cues vin and frame matched at the start of "Vintage" and "Framework", so the
    words after them were masked as a VIN. The last two guard the other short cues."""
    assert [s.data_class for s in find_spans(text)] == []


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("Dear Mr Zivlo Ranpath, thank you.", ["Dear", "thank"]),
        ("Claimant Zivlo Ranpath called.", ["Claimant", "called"]),
        ("Spoke to Zivlo  Ranpath today.", ["Spoke", "today"]),
    ],
)
def test_a_name_span_keeps_the_words_around_the_name(text: str, kept: list[str]) -> None:
    """Greetings, titles and roles before a name were masked with it, and two spaces
    between the words lost the surname (fourth review)."""
    spans = find_spans(text)
    masked = "".join(
        " " if any(s.start <= i < s.end for s in spans) else c for i, c in enumerate(text)
    )
    assert "Zivlo" not in masked and "Ranpath" not in masked
    for word in kept:
        assert word in masked


def test_a_split_value_with_digits_after_it_is_masked_whole() -> None:
    """Preferring the shorter PAN left the digits of a 17-character VIN in clear."""
    text = "Seen as ZQXPR 4275 M 6100001 on the plate."
    spans = [s for s in find_spans(text) if s.data_class == "vehicle.vin"]
    assert [text[s.start : s.end] for s in spans] == ["ZQXPR 4275 M 6100001"]


def test_a_pan_after_its_cue_may_be_split_by_tabs() -> None:
    text = "PAN zqxpr\t4275\tm on file."
    assert [s.data_class for s in find_spans(text)] == ["personal.pan"]
