"""W96 false positives and the true positives next to them (ADR-094).

Each false positive the eval dry run held on is checked in the two views that saw it: the
intake text (lines kept) and the gateway's view of an extraction chunk (lines joined,
tokens blanked). Next to each, a real name or address in the same place is still found,
checked by position: every character of the value is inside a span of the right class.
The review's bypasses (multi-review 2026-12-14) are kept as regression cases. Sensitive
values are the canaries (eval/canaries.json); they are never printed."""

import pytest
from cryptography.fernet import Fernet

from app.privacy.free_text import tokenise_for_measurement_only
from app.privacy.name_words import NAME_WORDS
from app.privacy.recognisers import find_spans, organisations
from app.privacy.scan import holds_clear_value, listed_name_words
from app.privacy.tokens import Tokenizer
from app.privacy.wordlists import NAME_TITLES, PLACE_NAMES
from app.vectors import chunks
from harness.leak_scan import LeakScanner
from tests.support.forms import canary

SCANNER = LeakScanner.from_file()
TOKENIZER = Tokenizer("w" * 32, Fernet.generate_key().decode())
TOKEN = "tok_name_" + "a" * 20  # a token shape with a known class prefix


def _found(text: str) -> list[tuple[str, str]]:
    return [(span.data_class, text[span.start : span.end]) for span in find_spans(text)]


def _masked(text: str) -> str:
    for span in reversed(find_spans(text)):
        text = text[: span.start] + "tok_test_masked" + text[span.end :]
    return text


def _covered(text: str, value: str, data_class: str) -> bool:
    """Every letter and digit of value (each place it appears) is inside a span of
    data_class. Says only yes or no, so a failure never prints the value."""
    spans = [s for s in find_spans(text) if s.data_class == data_class]
    start = text.find(value)
    if start < 0:
        return False
    while start >= 0:
        for i in range(start, start + len(value)):
            if text[i].isalnum() and not any(s.start <= i < s.end for s in spans):
                return False
        start = text.find(value, start + 1)
    return True


def _declared(**values: str) -> dict[str, str]:
    """Declared values as intake passes them: clear value -> its form token."""
    return {
        value: TOKENIZER.token_for(data_class.replace("_", "."), value)
        for data_class, value in values.items()
    }


def _chunked_after_intake(text: str, known: dict[str, str] | None = None) -> list[str]:
    """The text as the gateway sees it in extraction: tokenised at intake, then chunked
    (app/vectors.chunks, which keeps line breaks)."""
    return chunks(tokenise_for_measurement_only(TOKENIZER, text, known).text)


# --- (a) business names and the place after them ---

GARAGE_LINES = [
    "Workshop: Sample Auto Works, Velachery",
    "Workshop: Synthetic Motors, Adyar",
    "Workshop: Example Body Shop, Guindy",
]


@pytest.mark.parametrize("line", GARAGE_LINES)
def test_a_garage_name_and_its_locality_stay_readable_at_intake(line: str) -> None:
    assert _found(f"REPAIR ESTIMATE\n{line}\nDate of accident: 2026-11-03") == []


@pytest.mark.parametrize("line", GARAGE_LINES)
def test_a_garage_line_passes_intake_and_the_gateway_check_on_its_chunk(line: str) -> None:
    """The garage line and the next line in one chunk: "<place>" then "Date of accident"."""
    text = f"REPAIR ESTIMATE\nClaim reference: CL-40001\n{line}\nDate of accident: 2026-11-03"
    pieces = _chunked_after_intake(text)
    assert line.removeprefix("Workshop: ") in pieces[0]
    assert not any(holds_clear_value(piece) for piece in pieces)


def test_a_locality_after_a_name_token_passes_the_gateway_check() -> None:
    """The text as it reached the gateway before ADR-094: intake had tokenised part of the
    garage name, leaving the place next to a common capitalised word."""
    assert not holds_clear_value(f"Workshop: {TOKEN} Motors, Adyar Date of accident")


def test_a_persons_name_before_a_place_is_still_a_name() -> None:
    name = canary("personal.name")
    text = f"Surveyor: {name}, Velachery Date of visit"
    assert SCANNER.scan(text), "positive control"
    assert _covered(text, name, "personal.name")
    assert holds_clear_value(text)


def test_a_persons_name_joined_to_a_place_is_still_a_name() -> None:
    name = canary("personal.name")
    assert _covered(f"{name} Velachery Date of visit", name, "personal.name")


def test_an_unlisted_place_next_to_a_capitalised_word_is_still_masked() -> None:
    """Fail closed: only listed places are common words (W99)."""
    assert ("personal.name", "Kelambakkam") in _found("Kelambakkam Date of accident")


@pytest.mark.parametrize("place", ["Anna", "Ashok", "Besant", "Salem"])
def test_places_that_are_also_names_are_not_listed(place: str) -> None:
    assert place.lower() not in PLACE_NAMES
    assert ("personal.name", place) in _found(f"{place} Date of accident")


def test_the_place_list_shares_no_word_with_the_name_lists() -> None:
    assert PLACE_NAMES.isdisjoint(NAME_WORDS)
    assert PLACE_NAMES.isdisjoint(NAME_TITLES)


@pytest.mark.parametrize("place", sorted(PLACE_NAMES))
def test_a_listed_place_after_a_name_cue_is_still_a_name(place: str) -> None:
    """Review P0-3: places are common words only in a run with no cue."""
    word = place.capitalize()
    for text in (f"My name is {word}.", f"Driver: {word}", f"Name: Dev {word}"):
        assert _covered(text, word, "personal.name"), place


def test_the_canary_name_is_still_found_in_its_usual_shapes() -> None:
    name = canary("personal.name")
    for text in (
        f"I am {name}, you can reach me later.",
        f"Regards\n{name}",
        f"Claimant: {name}",
        f"{name} called about the claim.",
        f"I am {name} Motors, the owner.",
        f"Driver {name} Garage",
    ):
        assert _covered(text, name, "personal.name"), "the canary name was left in clear"


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("Mr Ravi Motors called.", "Ravi"),  # a title in the head: a person
        ("Sri Murugan Motors, Adyar", "Murugan"),  # a title-like word: fail closed
        ("Lakshmi Venkataraman Motors", "Lakshmi Venkataraman"),  # a listed given name
        ("Regards\nSample Auto Works", "Sample Auto Works"),  # after a name cue
        ("Contact Ravi Teja Sample Auto Works", "Ravi Teja"),  # a longer capitalised run
        ("Sample Auto Works <garage@example.org>", "Sample Auto Works"),  # display name
        # review P0-1: the cue word itself was taken into the business name
        ("Driver Ravi Teja Garage", "Ravi Teja"),
        ("Witness Ravi Teja Workshop", "Ravi Teja"),
        ("Regards Ravi Teja Motors", "Ravi Teja"),
        # review P0-4: the next field's label is not a business suffix
        ("Surveyor: Ravi Teja\tGarage: Sample Auto Works", "Ravi Teja"),
        ("Surveyor: Teja Garage: open", "Teja"),
        # review P1-5: an initial right before the run
        ("Claimant: R. Teja Garage: booked", "Teja"),
        ("Claimant: R. Teja Motors", "Teja"),
        # review P1-7: a listed name with an apostrophe or a hyphen
        ("Workshop: Rajesh's Garage", "Rajesh"),
        ("Workshop: Rajesh-Teja Motors", "Rajesh-Teja"),
    ],
)
def test_a_business_name_where_a_person_may_stand_keeps_the_name_masked(
    text: str, name: str
) -> None:
    assert _covered(text, name, "personal.name")


def test_a_business_suffix_followed_by_a_colon_is_a_label() -> None:
    assert list(organisations("Surveyor: Teja Garage: open")) == []


def test_a_business_name_after_a_declared_name_keeps_the_rest_of_the_name_masked() -> None:
    """Review P1-5: "<declared first name> Teja Motors" left "Teja" in clear."""
    first = canary("personal.name").split()[0]
    text = f"Garage owner {first} Teja Motors called."
    result = tokenise_for_measurement_only(TOKENIZER, text, _declared(personal_name=first))
    assert "Teja" not in result.text
    assert first not in result.text


def test_a_business_name_after_a_token_is_left_to_the_gateways_name_rule() -> None:
    assert holds_clear_value(f"Garage owner {TOKEN} Teja Motors called.")


def test_a_listed_name_inside_a_business_name_still_holds_the_gateway() -> None:
    """The gateway's listed-name-word check (ADR-040) is not shielded by a business name."""
    text = "Workshop: Rajesh Auto Works, Velachery"
    assert listed_name_words(text) == 1
    assert holds_clear_value(text)


def test_values_inside_a_business_line_are_still_masked() -> None:
    phone = canary("personal.phone")
    text = f"Workshop: Sample Auto Works, Velachery, phone {phone}"
    assert _covered(text, phone, "personal.phone")
    assert "Sample Auto Works" in _masked(text)


def test_a_longer_run_ending_in_a_suffix_is_not_a_business() -> None:
    assert list(organisations("Alpha Beta Gamma Delta Motors")) == []


def test_many_business_names_and_senders_cost_linear_time() -> None:
    """Review P1-6: the overlap check with senders was quadratic."""
    import time

    unit = "Workshop: Sample Auto Works. From: Ops Desk <ops@example.org>\n"
    small, large = unit * 500, unit * 4000
    started = time.perf_counter()
    find_spans(small)
    small_s = time.perf_counter() - started
    started = time.perf_counter()
    find_spans(large)
    large_s = time.perf_counter() - started
    assert large_s < small_s * 8 * 3 + 0.5, "eight times the text, far over eight times the time"


# --- (b) a cued address ends at a new clause ---


def test_the_clause_after_a_tokenised_address_passes_the_gateway_check() -> None:
    """CL-30418's e-mail in the gateway's view: the address and licence are tokens."""
    text = (
        f"I am {TOKEN}, you can reach me on {TOKEN}. I live at {TOKEN} and my licence "
        f"is {TOKEN}. The policy is {TOKEN}."
    )
    assert not holds_clear_value(text)


def test_cl_30418s_email_lines_pass_intake_and_the_gateway_check() -> None:
    address, licence = canary("personal.address"), canary("personal.licence")
    text = f"I live at\n{address} and my licence is {licence}. The policy is pending."
    pieces = _chunked_after_intake(
        text, _declared(personal_address=address, personal_licence=licence)
    )
    assert not any(SCANNER.scan(piece) for piece in pieces)
    assert not any(holds_clear_value(piece) for piece in pieces)


def test_my_address_is_still_masked() -> None:
    address = canary("personal.address")
    for text in (
        f"My address is {address}.",
        f"I live at {address} and my licence is pending.",
        f"Address: {address}",
    ):
        assert SCANNER.scan(text), "positive control"
        assert SCANNER.scan(_masked(text)) == [], "the canary address was left in clear"


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("I live at 12 Gandhi Road and my licence is pending.", "and my licence is pending."),
        ("I live at Green Park, Kottivakkam and our car is garaged here.", "and our car"),
    ],
)
def test_a_cued_address_ends_where_and_my_starts(text: str, kept: str) -> None:
    masked = _masked(text)
    assert masked.startswith("I live at tok_test_masked ")
    assert kept in masked


@pytest.mark.parametrize(
    "text",
    [
        # review P0-2: landmarks and Roman-numbered roads hold "and the", "and I"
        "Address: 4b, between the park and the library, floor 3, unit 7c.",
        "Address: corner of II main and I cross, 4th floor, unit 8b.",
        # an address word after "and my" keeps the whole stretch
        "I live at 5 Gandhi Road and my flat is on the 4th floor.",
        "I live at Plot 5 and 6, Kottivakkam.",
        # a PIN code on the line keeps the whole stretch
        "I live at Plot 5 and our office at 12 Mount Road, Guindy 600032.",
    ],
)
def test_an_address_holding_and_is_masked_whole(text: str) -> None:
    cue_end = text.index(" ", text.index("at " if "live" in text else ":")) + 1
    value = text[cue_end:].rstrip(".")
    assert _covered(text, value, "personal.address")
