"""Misread and near-spelled values are still tokenised (ADR-138, W195, W196).

Values are the canaries (eval/canaries.json), misread the way a poor scan reads them: a
look-alike character swapped (0/O, 1/I, 5/S, 8/B, 2/Z, 6/G) or a space moved. Nothing here
prints a value; assertions say which class or token a span got.
"""

from __future__ import annotations

import re
import time

import pytest
from cryptography.fernet import Fernet

from app.privacy.free_text import ranges_for_measurement_only, tokenise_for_measurement_only
from app.privacy.misreads import fold_text, folded_stream, near_matches, within_one_edit
from app.privacy.name_words import GIVEN_NAMES, SURNAMES
from app.privacy.recognisers import find_spans, letters_view
from app.privacy.scan import holds_clear_value
from app.privacy.tokens import Tokenizer
from tests.support.forms import canary

TOKENIZER = Tokenizer("misread-test-pepper-not-secret", Fernet.generate_key().decode())
_TO_LOOKALIKE = {"0": "O", "1": "I", "5": "S", "8": "B", "O": "0", "I": "1", "S": "5", "B": "8"}


def misread(value: str, nth: int = 0) -> str:
    """The value with its nth swappable character replaced by its look-alike."""
    places = [i for i, c in enumerate(value) if c in _TO_LOOKALIKE]
    i = places[nth % len(places)]
    return value[:i] + _TO_LOOKALIKE[value[i]] + value[i + 1 :]


def classes_over(text: str, value: str, known: dict[str, str] | None = None) -> set[str]:
    start = text.index(value)
    end = start + len(value)
    ranges = ranges_for_measurement_only(TOKENIZER, text, known)
    covered = {i for r in ranges for i in range(r.start, r.end)}
    left = [i for i in range(start, end) if text[i].isalnum() and i not in covered]
    assert left == [], "part of the value is left in clear"
    return {r.data_class for r in ranges if r.start < end and r.end > start}


# --- the shared pieces ---


def test_fold_puts_look_alikes_and_case_together() -> None:
    assert fold_text("MH 12 AB 1234") == fold_text("mh-I2-a8-I234")
    assert fold_text("Sunil") == fold_text("5uni1")
    assert fold_text("AB") != fold_text("AC")


def test_one_edit() -> None:
    assert within_one_edit("abcdef", "abcdef")
    assert within_one_edit("abcdef", "abcxef")
    assert within_one_edit("abcdef", "abcdf")
    assert within_one_edit("abcdef", "abcdeff")
    assert not within_one_edit("abcdef", "abxdxf")
    assert not within_one_edit("abcdef", "abcd")


def test_near_matches_finds_exact_and_one_edit() -> None:
    stream = folded_stream("xx ABCDEFGH yy ABCDXFGH zz ABCEFGH")
    found = near_matches(stream, fold_text("ABCDEFGH"), 1)
    assert [exact for _s, _e, exact in found] == [True, False, False]


def test_near_matches_costs_linear_time() -> None:
    text = "ab " * 150_000
    started = time.perf_counter()
    near_matches(folded_stream(text), fold_text("ABABABABAB"), 1)
    assert time.perf_counter() - started < 5


# --- declared values (the claim knows them) ---


@pytest.mark.parametrize(
    ("data_class", "template"),
    [
        ("vehicle.plate", "Vehicle No: {v} was hit."),
        ("financial.account", "Please pay into {v} today."),
        ("personal.licence", "my DL is {v}"),
        ("financial.ifsc", "branch code {v}"),
        ("personal.phone", "Call me at {v} pls"),
    ],
)
@pytest.mark.parametrize("nth", [0, 1])
def test_a_misread_declared_value_gets_the_declared_token(
    data_class: str, template: str, nth: int
) -> None:
    value = canary(data_class)
    token = TOKENIZER.token_for(data_class, value)
    shown = misread(value, nth)
    text = template.format(v=shown)

    result = tokenise_for_measurement_only(TOKENIZER, text, {value: token})

    assert token in result.text
    assert fold_text(shown) not in fold_text(result.text)


def test_a_declared_value_one_edit_away_gets_its_own_token_of_the_same_class() -> None:
    plate = canary("vehicle.plate")
    token = TOKENIZER.token_for("vehicle.plate", plate)
    digits = re.findall(r"\d", plate)
    near = plate[::-1].replace(digits[-1], "", 1)[::-1]  # the last digit dropped
    text = f"The other car {near} left."

    result = tokenise_for_measurement_only(TOKENIZER, text, {plate: token})

    assert token not in result.text  # not the claimant's plate until a person says so
    assert result.of("vehicle.plate")
    assert classes_over(text, near, {plate: token}) == {"vehicle.plate"}


def test_a_part_of_the_declared_name_in_lower_case_is_a_name() -> None:
    name = canary("personal.name")
    token = TOKENIZER.token_for("personal.name", name)
    surname = name.split()[-1].lower()
    text = f"spoke to {surname} at the garage"

    assert classes_over(text, surname, {name: token}) == {"personal.name"}


# --- values the claim does not declare ---


@pytest.mark.parametrize(
    ("data_class", "template"),
    [
        ("vehicle.plate", "the vehicle {v} is at the garage"),
        ("personal.pan", "For KYC my PAN is {v}."),
        ("personal.phone", "{v} is my whatsapp number"),
        ("personal.aadhaar", "UID {v} copy attached"),
        ("personal.licence", "Licence {v} valid till 2031"),
    ],
)
def test_a_misread_undeclared_value_is_found(data_class: str, template: str) -> None:
    shown = misread(canary(data_class), -1)
    text = template.format(v=shown)
    assert classes_over(text, shown) == {data_class}
    assert holds_clear_value(text)  # the gateway sees it too


def test_a_misread_plate_in_lower_case_pieces_is_found() -> None:
    shown = misread(canary("vehicle.plate")).lower()
    assert classes_over(f"Car no. {shown} parked", shown) == {"vehicle.plate"}


def test_an_engine_number_in_groups_after_its_cue_is_found() -> None:
    engine = canary("vehicle.engine")
    shown = f"{engine[:4]} {engine[4:8]} {engine[8:]}"
    text = f"Engine No: {shown} as per RC"
    assert classes_over(text, shown) == {"vehicle.engine"}
    spans = [s for s in find_spans(text) if s.data_class == "vehicle.engine"]
    assert text[spans[0].end :] == " as per RC"


def test_a_listed_name_word_in_any_case_or_misread_is_a_name() -> None:
    given, surname = sorted(GIVEN_NAMES)[0], sorted(SURNAMES)[0]
    for shown in (given, given.upper(), f"{surname[:-1]}{surname[-1].upper()}"):
        assert classes_over(f"i spoke to {shown} at the garage", shown) == {"personal.name"}


@pytest.mark.parametrize("gap", [" ", "\n"])
def test_a_listed_word_and_the_possible_name_word_beside_it_are_one_name(
    gap: str,
) -> None:
    """Tokenising the listed part alone would leave the other part in clear. Before
    ADR-156 both were left for the gateway to hold; now the run is tokenised as one name,
    so nothing of it is left and the call can go ahead
    (tests/integration/test_chunk_line_breaks.py)."""
    given = sorted(GIVEN_NAMES)[0]
    value = f"{given}{gap}zyxwvut"
    text = f"the witness is {value} who saw it"
    assert classes_over(text, value) == {"personal.name"}
    assert not holds_clear_value(tokenise_for_measurement_only(TOKENIZER, text).text)


def test_letters_view_puts_back_letters_only_inside_words() -> None:
    assert letters_view("Raje5h") == "Rajesh"
    assert letters_view("5unil") == "Sunil"
    for kept in ("1st", "10am", "MH12AB1234", "i20", "2026"):
        assert letters_view(kept) == kept


# --- what must stay readable ---


@pytest.mark.parametrize(
    "text",
    [
        "Claim reference: CL-123456",
        "Policy period Jan 2026 to 31 Dec 2026",
        "Incident on 2026-12-01 as reported",
        "Engine 1197 cc petrol, 5 seater",
        "Rear bumper 1 No. Rs 4,500 and boot lid 2 Nos.",
        "under section 5 of the Act, as per Annexure I.",
    ],
)
def test_ordinary_text_is_not_read_as_a_misread_value(text: str) -> None:
    assert ranges_for_measurement_only(TOKENIZER, text) == []


# --- the OCR page confidence (ADR-139) ---

_TSV_HEADER = (
    "level\tpage_num\tblock_num\tpar_num\tline_num\tword_num\tleft\ttop\twidth\theight\tconf\ttext"
)


def _tsv_row(level: int, conf: str, word: str) -> str:
    return f"{level}\t1\t1\t1\t1\t1\t0\t0\t10\t10\t{conf}\t{word}"


def test_ocr_output_keeps_the_text_and_averages_the_word_confidences() -> None:
    from app.intake.readers import _ocr_output

    output = "\n".join(
        [
            _TSV_HEADER,
            _tsv_row(1, "-1", ""),
            _tsv_row(4, "-1", ""),
            _tsv_row(5, "90.0", "Rear"),
            _tsv_row(5, "50", "bumper"),
            _tsv_row(5, "-1", "x"),  # no confidence: not counted
            _tsv_row(5, "95", " "),  # no word: not counted
            "Rear bumper",
            "",
            "Labour\tcharges",
        ]
    )
    text = _ocr_output(output)
    assert str(text) == "Rear bumper\n\nLabour\tcharges"
    assert text.confidence == 0.7


def test_ocr_output_without_tsv_rows_or_words_has_no_confidence() -> None:
    from app.intake.readers import _ocr_output

    assert _ocr_output("plain text only\n").confidence is None
    only_header = _ocr_output(_TSV_HEADER + "\n" + _tsv_row(1, "-1", "") + "\n\n")
    assert only_header.confidence is None
    assert str(only_header).strip() == ""
    bad = _ocr_output(_TSV_HEADER + "\n" + _tsv_row(5, "n/a", "Word") + "\nWord\n")
    assert (bad.confidence, str(bad)) == (None, "Word\n")
