"""tokenise_free_text with the vault, and fail-closed behaviour (ADR-031).

"Recognition failed" means: an exception inside, input the rules were not written for
(too long, not text, invisible format or control characters), or the self-check finding
a loose shape outside the issued tokens after replacement. Then nothing is stored or
returned, and no vault row is written: the claim or payment request is refused with a
code (422 for input the sender can change, 500 for an internal error), never the text."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.db import Database
from app.models import Claim, PaymentRequest, VaultEntry
from app.privacy import free_text as free_text_module
from app.privacy.free_text import (
    MAX_TEXT_CHARS,
    TOKEN,
    RecognitionFailed,
    tokenise_file_name,
    tokenise_free_text,
    tokenise_free_text_result,
)
from app.privacy.recognisers import Span
from app.privacy.tokens import Tokenizer
from harness.leak_scan import LeakScanner
from tests.conftest import LogCapture
from tests.integration.recogniser_measure import (
    Tally,
    measure_fixtures,
    measure_over_masking,
    measure_varied,
)
from tests.support.api import Api, new_key
from tests.support.forms import canary, cl_30418_form

SCANNER = LeakScanner.from_file()
ZERO_WIDTH = "\u200b"


@pytest.fixture
def tokenizer(app: FastAPI) -> Tokenizer:
    tok: Tokenizer = app.state.tokenizer
    return tok


def _tokenise(
    db: Database, tokenizer: Tokenizer, text: str, known: dict[str, str] | None = None
) -> str:
    with db.session() as session:
        return tokenise_free_text(session, tokenizer, text, known)


def _result(db: Database, tokenizer: Tokenizer, text: str) -> "free_text_module.TokenisedText":
    with db.session() as session:
        return tokenise_free_text_result(session, tokenizer, text)


def test_declared_values_keep_the_form_token_and_recognised_values_reach_the_vault(
    db: Database, tokenizer: Tokenizer
) -> None:
    name = canary("personal.name")
    with db.session() as session:
        form_token = tokenizer.tokenise(session, "personal.name", name)
    text = f"{name} gave PAN {canary('personal.pan')} and UPI {canary('financial.upi')}."

    out = _tokenise(db, tokenizer, text, {name: form_token})

    assert out.startswith(form_token)
    assert SCANNER.scan(out) == []
    tokens = TOKEN.findall(out)
    assert len(set(tokens)) == 3
    with db.session() as session:
        revealed = {tokenizer.reveal(session, token) for token in tokens}
    assert revealed == {name, canary("personal.pan"), canary("financial.upi")}


def test_the_same_value_in_free_text_gets_the_same_token_each_time(
    db: Database, tokenizer: Tokenizer
) -> None:
    text = f"Aadhaar {canary('personal.aadhaar')}"
    assert _tokenise(db, tokenizer, text) == _tokenise(db, tokenizer, text)


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        (
            f"PAN {canary('personal.pan')[:3]}{ZERO_WIDTH}{canary('personal.pan')[3:]}",
            "invisible_characters",
        ),
        ("Refund to ‮account‬ 5010", "invisible_characters"),
        ("bell \x07 character", "invisible_characters"),
        ("a" * (MAX_TEXT_CHARS + 1), "too_long"),
        ("\ufdfa" * 30_000, "too_long"),  # one character NFKC expands to eighteen
        (
            f"PAN {canary('personal.pan')[:3]}\u034f{canary('personal.pan')[3:]}",
            "invisible_characters",
        ),
    ],
)
def test_input_the_rules_were_not_written_for_fails_closed(
    db: Database, tokenizer: Tokenizer, log_capture: LogCapture, text: str, reason: str
) -> None:
    with pytest.raises(RecognitionFailed) as failure:
        _tokenise(db, tokenizer, text)
    assert failure.value.reason == reason
    assert failure.value.status_code == 422
    assert failure.value.code.startswith("free_text_")
    assert "privacy.recognition_failed" in log_capture.event_names()
    assert SCANNER.scan_many(log_capture.texts()) == []


def test_text_that_is_not_a_string_fails_closed(db: Database, tokenizer: Tokenizer) -> None:
    with pytest.raises(RecognitionFailed) as failure:
        _tokenise(db, tokenizer, b"bytes")  # type: ignore[arg-type]
    assert failure.value.reason == "not_text"


def test_an_error_inside_the_recognisers_fails_closed_without_its_message(
    db: Database, tokenizer: Tokenizer, log_capture: LogCapture, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(text: str, protected: object = ()) -> list[Span]:
        raise ValueError(f"cannot read {text}")

    monkeypatch.setattr(free_text_module, "find_spans", broken)
    with pytest.raises(RecognitionFailed) as failure:
        _tokenise(db, tokenizer, f"PAN {canary('personal.pan')}")
    assert failure.value.reason == "error"
    assert failure.value.status_code == 500
    assert failure.value.__suppress_context__
    assert SCANNER.scan(str(failure.value)) == []
    assert SCANNER.scan_many(log_capture.texts()) == []


def test_a_gap_between_rules_is_caught_by_the_self_check(
    db: Database, tokenizer: Tokenizer, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(free_text_module, "find_spans", lambda text, protected=(): [])
    with pytest.raises(RecognitionFailed) as failure:
        _tokenise(db, tokenizer, f"Account {canary('financial.account')}")
    assert failure.value.reason == "residue"


# --- callers: nothing stored, nothing returned ---


def _claims(db: Database) -> list[Claim]:
    with db.session() as session:
        return list(session.scalars(select(Claim)))


def test_a_claim_whose_description_cannot_be_tokenised_is_refused_and_not_stored(
    api: Api, db: Database
) -> None:
    form = cl_30418_form()
    form["description"] = f"Aadhaar {canary('personal.aadhaar')}{ZERO_WIDTH} given."

    response = api.submit_claim(form)

    assert response.status_code == 422
    assert response.json() == {"detail": "free_text_invisible_characters"}
    assert SCANNER.scan(response.text) == []
    assert _claims(db) == []


def test_a_payment_reason_that_cannot_be_tokenised_is_refused_and_not_stored(
    api: Api, db: Database
) -> None:
    claim_id = api.submitted_claim_id()
    response = api.call(
        "adj_a",
        "POST",
        f"/claims/{claim_id}/payments",
        json={
            "amount": "150000.00",
            "reason": f"UPI {canary('financial.upi')}{ZERO_WIDTH}",
            "policy_clause": "OD-2.1",
        },
        idempotency_key=new_key("pay"),
    )

    assert response.status_code == 422
    assert response.json() == {"detail": "free_text_invisible_characters"}
    with db.session() as session:
        assert list(session.scalars(select(PaymentRequest))) == []


def test_a_location_that_grows_with_its_tokens_is_kept_whole_and_masked(
    api: Api, db: Database
) -> None:
    """Tokens are longer than the values they replace. The location column is Text
    (intake, review item 12), so a 200-character location that grows past 200 characters
    after tokenisation is stored whole: no token is cut short and no clear value is left.
    (Engine numbers without a cue word are not recognised at all, W24: not this test.)"""
    form = cl_30418_form()
    values = [canary(c) for c in ("personal.pan", "financial.upi")] * 6
    form["location"] = ", ".join(values)[:200]
    assert len(form["location"]) <= 200

    response = api.submit_claim(form)

    assert response.status_code == 201
    [claim] = _claims(db)
    assert len(claim.location) > 200
    assert all(value not in claim.location for value in values)
    assert claim.location.count("tok_") == len(TOKEN.findall(claim.location)) > 0


# --- regressions from the review of 2026-12-12 ---


@pytest.mark.parametrize(
    "data_class", ["financial.account", "personal.pan", "vehicle.vin", "financial.ifsc"]
)
def test_a_token_like_string_in_the_input_is_not_trusted(
    db: Database, tokenizer: Tokenizer, data_class: str
) -> None:
    """Typed text that looks like a token used to be skipped by the recognisers and the
    self-check, so the value inside it was stored in clear."""
    prefix = {
        "financial.account": "acct",
        "personal.pan": "pan",
        "vehicle.vin": "vin",
        "financial.ifsc": "ifsc",
    }[data_class]
    text = f"Pay as noted: tok_{prefix}_{canary(data_class)} today."
    assert SCANNER.scan(text), "positive control"

    result = _result(db, tokenizer, text)

    assert SCANNER.scan(result.text) == []
    issued = {token for tokens in result.tokens.values() for token in tokens}
    assert set(TOKEN.findall(result.text)) == issued


def test_a_value_written_right_after_a_declared_value_is_still_masked(
    db: Database, tokenizer: Tokenizer
) -> None:
    """The token search after replacing a declared value used to swallow the digits that
    followed it, and protect them."""
    name = canary("personal.name")
    with db.session() as session:
        form_token = tokenizer.tokenise(session, "personal.name", name)
    text = f"Holder {name}{canary('financial.account')} confirmed."

    out = _tokenise(db, tokenizer, text, {name: form_token})

    assert SCANNER.scan(out) == []
    assert out.startswith(f"Holder {form_token}tok_acct_")


def test_a_value_split_by_spaces_never_reaches_the_result(
    db: Database, tokenizer: Tokenizer
) -> None:
    pan = canary("personal.pan")
    text = f"The PAN is {pan[:5]} {pan[5:9]} {pan[9:]} as written on the card."
    assert SCANNER.scan(text), "positive control"
    assert SCANNER.scan(_tokenise(db, tokenizer, text)) == []


@pytest.mark.parametrize(
    "written",
    [
        "{a}   {b} {c}",  # wider gaps
        "{a} / {b} - {c}",
        "pan card no {la} {lb} {lc}",  # lower case after a cue
    ],
)
def test_a_pan_split_in_other_ways_never_reaches_the_result(
    db: Database, tokenizer: Tokenizer, written: str
) -> None:
    """The second review still found these spellings of a split PAN in clear."""
    pan = canary("personal.pan")
    low = pan.lower()
    text = "Noted: " + written.format(
        a=pan[:5], b=pan[5:9], c=pan[9:], la=low[:5], lb=low[5:9], lc=low[9:]
    )
    assert SCANNER.scan(text), "positive control"
    assert SCANNER.scan(_tokenise(db, tokenizer, text)) == []


def test_a_split_value_does_not_swallow_the_word_after_it(
    db: Database, tokenizer: Tokenizer
) -> None:
    """Joining the next upper-case word made a 17-character VIN of PAN + word."""
    pan = canary("personal.pan")
    out = _tokenise(db, tokenizer, f"{pan[:5]} {pan[5:9]} {pan[9:]} CLAIMED")
    assert out.endswith(" CLAIMED")
    assert TOKEN.findall(out)[0].startswith("tok_pan_")


def test_the_surname_after_a_declared_first_name_is_masked(
    db: Database, tokenizer: Tokenizer
) -> None:
    """Blanking the declared first name hid the surname from the name rule."""
    first, last = canary("personal.name").split()
    with db.session() as session:
        form_token = tokenizer.tokenise(session, "personal.name", first)

    out = _tokenise(db, tokenizer, f"The insured {first} {last} called twice.", {first: form_token})

    assert last not in out
    assert out.startswith(f"The insured {form_token} tok_name_")


def test_a_declared_value_in_another_script_is_masked(db: Database, tokenizer: Tokenizer) -> None:
    """Declared values were matched on their ASCII letters only, so a name in Devanagari
    (synthetic here) was never found."""
    name = "\u0932\u0940\u0932\u093e \u0935\u0930\u094d\u092e\u093e"
    with db.session() as session:
        form_token = tokenizer.tokenise(session, "personal.name", name)

    out = _tokenise(db, tokenizer, f"Spoke to {name} today.", {name: form_token})

    assert out == f"Spoke to {form_token} today."


def test_a_failed_recognition_leaves_no_vault_rows(
    db: Database, tokenizer: Tokenizer, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Vault rows are written only after the self-check passes, so a caller that keeps
    the encrypted original on failure commits no orphan vault entries."""
    real = free_text_module.find_spans

    def misses_the_account(text: str, protected: object = ()) -> list[Span]:
        spans = real(text, protected)  # type: ignore[arg-type]
        return [s for s in spans if s.data_class != "financial.account"]

    monkeypatch.setattr(free_text_module, "find_spans", misses_the_account)
    text = f"PAN {canary('personal.pan')}, account {canary('financial.account')}."
    with db.session() as session:
        with pytest.raises(RecognitionFailed):
            tokenise_free_text(session, tokenizer, text)
        assert list(session.scalars(select(VaultEntry))) == []


# --- what intake (I2) uses ---


def test_the_result_lists_the_issued_tokens_by_class(db: Database, tokenizer: Tokenizer) -> None:
    text = (
        f"Policy {canary('policy.number')} for car {canary('vehicle.plate')}; "
        "ignore tok_pol_aaaaaaaaaaaaaaaaaaaa."
    )
    result = _result(db, tokenizer, text)

    assert set(result.tokens) == {"policy.number", "vehicle.plate"}
    with db.session() as session:
        assert {tokenizer.reveal(session, t) for t in result.tokens["policy.number"]} == {
            canary("policy.number")
        }
    assert "tok_pol_aaaaaaaaaaaaaaaaaaaa" not in result.text


def test_a_file_name_is_tokenised_word_by_word_and_keeps_its_extension(
    db: Database, tokenizer: Tokenizer
) -> None:
    first, last = canary("personal.name").split()
    name = f"{canary('vehicle.plate').replace(' ', '-')}_{first}_{last}.pdf"
    assert SCANNER.scan(name), "positive control"

    with db.session() as session:
        out = tokenise_file_name(session, tokenizer, name).text

    assert SCANNER.scan(out) == []
    assert out.endswith(".pdf")
    assert {m.split("_")[1] for m in TOKEN.findall(out)} == {"plate", "name"}


# --- measured miss rates (tests/integration/recogniser_measure.py) ---

# Leaks measured when the rules were written (2026-12-12), all in the "(hard)" rows: names
# in lower case or capitals without a cue, an engine number without a cue, diagnoses
# outside the word list (W24). A rule change may lower these, never raise them; every
# other row must stay at zero leaked and zero rejected.
LEAK_BASELINE = {
    "personal.name (hard)": 80,
    "vehicle.engine (hard)": 40,
    "health.diagnosis (hard)": 2,
}
OVER_MASK_BASELINE_WORDS = 26


@pytest.fixture(scope="module")
def varied() -> Iterator[dict[str, Tally]]:
    yield measure_varied()


def test_no_canary_survives_in_any_generated_fixture_text() -> None:
    results = measure_fixtures()
    assert len(results) >= 10, "the fixture texts were found"
    assert sum(1 for before, _after in results.values() if before) >= 2, "positive control"
    assert {where: after for where, (_before, after) in results.items() if after} == {}


def test_varied_values_leak_no_more_than_the_baseline(varied: dict[str, Tally]) -> None:
    classes = {name.removesuffix(" (hard)") for name in varied}
    assert len(classes) == 15, "every required class was measured"
    over = {
        name: (tally.leaked, tally.rejected)
        for name, tally in varied.items()
        if tally.leaked > LEAK_BASELINE.get(name, 0) or tally.rejected
    }
    assert over == {}


def test_over_masking_of_text_without_personal_data_stays_at_the_baseline() -> None:
    masked, total, _phrases = measure_over_masking()
    assert total > 700, "the neutral texts were found"
    assert masked <= OVER_MASK_BASELINE_WORDS
