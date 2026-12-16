"""Names in any case and damaged identifiers after their class word (ADR-156, W195,
W196, W206).

Values are the canaries (eval/canaries.json), written the way transcripts, OCR and
hurried letters give them: lower case, ALL CAPS, an initial, a character lost. The other
half of each test is the cost: ordinary words after the same cues stay readable, so
over-masking does not grow. Nothing here prints a value.
"""

from __future__ import annotations

import pytest
from cryptography.fernet import Fernet

from app.privacy.free_text import ranges_for_measurement_only, tokenise_for_measurement_only
from app.privacy.name_words import NAME_WORDS
from app.privacy.recognisers import find_spans
from app.privacy.scan import holds_clear_value
from app.privacy.tokens import Tokenizer
from app.privacy.wordlists import (
    HINGLISH_WORDS,
    NAME_TITLES,
    ORDINARY_WORDS,
    PERSON_VERBS,
    PLACE_NAMES,
)
from tests.support.forms import canary

TOKENIZER = Tokenizer("names-any-case-pepper-not-secret", Fernet.generate_key().decode())
NAME = canary("personal.name")


def assert_masked(text: str, value: str) -> None:
    start = text.index(value)
    covered = {
        i for r in ranges_for_measurement_only(TOKENIZER, text) for i in range(r.start, r.end)
    }
    left = [i for i in range(start, start + len(value)) if text[i].isalnum() and i not in covered]
    assert left == [], "part of the value is left in clear"
    sent = tokenise_for_measurement_only(TOKENIZER, text).text
    assert not holds_clear_value(sent), "the gateway would hold the tokenised text"


def spans(text: str) -> list[str]:
    return [text[s.start : s.end] for s in find_spans(text)]


# --- names in any case after a cue ---


@pytest.mark.parametrize("spelling", [str.lower, str.upper, str.title])
@pytest.mark.parametrize(
    "context",
    [
        "Insured: {v}",
        "insured name - {v}",
        "Regards,\n{v}",
        "My brother {v} was driving.",
        "S/o {v}, resident of the same village.",
        "S/| {v}, resident of the same village.",  # the "o" read as a bar
        "This is {v}, the owner of the car.",
        "Kindly contact {v} for the survey.",
        "Spoke to {v} at the spot.",
        "I, {v}, owner of the vehicle, state that",
        "mr. {v} came to the office",
        "Customer {v} Mobile not given",
        "{v} called twice today.",
    ],
)
def test_a_name_in_any_case_after_a_cue_is_masked(context: str, spelling: object) -> None:
    value = spelling(NAME)  # type: ignore[operator]
    assert_masked(context.replace("{v}", value), value)


@pytest.mark.parametrize(
    "written",
    [
        lambda n: f"{n.split()[0][0]}. {n.split()[1]}",  # initial first
        lambda n: f"{n.split()[0][0].lower()}. {n.split()[1]}",  # lower-case initial (OCR)
        lambda n: f"{n.split()[1]} {n.split()[0][0]}.",  # surname, then initial
    ],
)
def test_initials_after_a_cue_are_masked(written: object) -> None:
    value = written(NAME)  # type: ignore[operator]
    assert_masked(f"Witness: {value}", value)


def test_a_two_capital_word_is_a_name_word() -> None:
    first, surname = NAME.split()
    value = f"{first} D{surname}"
    assert spans(f"My brother {value} was driving.") == [value]


def test_a_listed_word_takes_the_name_like_words_beside_it() -> None:
    surname = NAME.split()[1].lower()
    for text, value in (
        (f"spoke to rajesh {surname} yesterday", f"rajesh {surname}"),
        (f"RAJESH {surname.upper()} came to the garage", f"RAJESH {surname.upper()}"),
        (f"Meenakshi\n{surname.title()}\nwho saw it", f"Meenakshi\n{surname.title()}"),
    ):
        assert_masked(text, value)
    # ordinary words beside a listed word stay readable
    assert spans("rajesh called the garage twice") == ["rajesh"]


# --- what stays readable after the same cues (over-masking) ---


@pytest.mark.parametrize(
    "text",
    [
        "The insured bears the compulsory deductible.",
        "Any person driving on the insured's order or with the insured's permission.",
        "provided the owner-driver holds an effective licence",
        "I am writing to inform you that the driver lost control.",
        "This is to inform you that the car was parked near the market.",
        "Kindly contact the garage for the estimate.",
        "Please call me after 6 pm.",
        "The claim record says the car was parked.",
        "Read the claim documents: claimants, garages, call transcripts, scanned forms.",
        "My wife was in the car.",
        "Regards,\nClaims Team",
        "the driver was drunk",
        "rajesh called the garage",
        "Caller: A stone thrown up by a truck hit the windscreen.",
        "Agent: Please share the photos of the damage.",
        "Caller: my car was hit from behind",
        # review of ADR-156 (2026-12-16): Hinglish, insurers, authorities and verbs after
        # a cue were masked as names
        "driver ne bola brake fail ho gaya",
        "Spoke to ICICI Lombard about the claim",
        "my friend borrowed the car for the weekend",
        "policy is with hdfc ergo since last year",
        "the accident was reported by rto officials",
        "letter sent on behalf of hdfc bank",
        "showroom requested the claim form",
        "insured name is mismatch in the rc",
        "signed discharge voucher attached",
        "vehicle handed over to authorised workshop",
        "my brother gaadi chala raha tha",
        "I am bahut pareshan about the delay",
        "caller: gaadi ka bumper toot gaya",
        # four lower-case words in a row after a cue are a sentence, listed or not
        "witness: zor dhamaka suna turant",
    ],
)
def test_ordinary_words_after_a_cue_stay_readable(text: str) -> None:
    left = [s for s in spans(text) if s.lower() != "rajesh"]
    assert left == [], "an ordinary word was masked as a name"


def test_the_ordinary_words_are_never_name_words() -> None:
    assert ORDINARY_WORDS.isdisjoint(NAME_WORDS)
    assert PERSON_VERBS.isdisjoint(NAME_WORDS)
    assert ORDINARY_WORDS.isdisjoint(PLACE_NAMES)
    assert ORDINARY_WORDS.isdisjoint(NAME_TITLES)
    assert HINGLISH_WORDS.isdisjoint(NAME_WORDS)
    assert HINGLISH_WORDS.isdisjoint(PLACE_NAMES)


# --- identifiers damaged after their class word ---


def dropped(value: str, nth: int) -> str:
    places = [i for i, c in enumerate(value) if c.isalnum()]
    i = places[nth % len(places)]
    return value[:i] + value[i + 1 :]


CUED = [
    ("personal.pan", "PAN: {v}"),
    ("personal.pan", "For KYC my PAN is {v}."),
    ("financial.ifsc", "IFSC code {v}"),
    ("vehicle.plate", "Regn No {v} Model Swift"),
    ("vehicle.plate", "Car no. {v}"),
    ("personal.phone", "Cell - {v}"),
    ("financial.account", "Account No: {v}"),
]


# An IFSC that lost its fifth character, the "0", is letters only: no rule reads it
# (W282).
@pytest.mark.parametrize(
    ("data_class", "context", "nth"),
    [
        (data_class, context, nth)
        for data_class, context in CUED
        for nth in range(10)
        if (data_class, nth) != ("financial.ifsc", 4)
    ],
)
def test_a_value_with_a_character_lost_after_its_class_word(
    data_class: str, context: str, nth: int
) -> None:
    value = dropped(canary(data_class), nth)
    text = context.replace("{v}", value)
    assert_masked(text, value)


@pytest.mark.parametrize(
    "text",
    [
        "vehicle KA 05 was towed",
        "My car was hit near the signal",
        "Car Swift VXI 2019 model",
        "vehicle no is not known",
        "account no not given",
        "PAN card copy attached",
        "reg no 2026 dated",
        "Contact number for the claim",
        "Vehicle 2 wheeler 150cc",
    ],
)
def test_a_class_word_without_a_value_masks_nothing(text: str) -> None:
    assert [s for s in find_spans(text) if s.data_class != "personal.name"] == []
