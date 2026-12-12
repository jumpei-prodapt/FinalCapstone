"""tokenise_free_text with the vault, and fail-closed behaviour (ADR-031).

"Recognition failed" means: an exception inside, input the rules were not written for
(too long, not text, invisible format or control characters), or the self-check finding
a loose shape outside tokens after replacement. Then nothing is stored or returned: the
claim or payment request is refused with 422 and a code, never the text."""

from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.db import Database
from app.models import Claim, PaymentRequest
from app.privacy import free_text as free_text_module
from app.privacy.free_text import MAX_TEXT_CHARS, TOKEN, RecognitionFailed, tokenise_free_text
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
ZERO_WIDTH = "​"


@pytest.fixture
def tokenizer(app: FastAPI) -> Tokenizer:
    tok: Tokenizer = app.state.tokenizer
    return tok


def _tokenise(
    db: Database, tokenizer: Tokenizer, text: str, known: dict[str, str] | None = None
) -> str:
    with db.session() as session:
        return tokenise_free_text(session, tokenizer, text, known)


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
    ],
)
def test_input_the_rules_were_not_written_for_fails_closed(
    db: Database, tokenizer: Tokenizer, log_capture: LogCapture, text: str, reason: str
) -> None:
    with pytest.raises(RecognitionFailed) as failure:
        _tokenise(db, tokenizer, text)
    assert failure.value.reason == reason
    assert failure.value.code == "free_text_not_accepted"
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
    assert response.json() == {"detail": "free_text_not_accepted"}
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
    assert response.json() == {"detail": "free_text_not_accepted"}
    with db.session() as session:
        assert list(session.scalars(select(PaymentRequest))) == []


# --- measured miss rates (tests/integration/recogniser_measure.py) ---

# The misses measured when the rules were written (2026-12-12). A rule change may lower
# these, never raise them; lower-case names without a cue are the known weak spot (W24).
MISS_BASELINE = {"personal.name (lower case)": 40}
OVER_MASK_BASELINE_WORDS = 27


@pytest.fixture(scope="module")
def varied() -> Iterator[dict[str, Tally]]:
    yield measure_varied()


def test_no_canary_survives_in_any_generated_fixture_text() -> None:
    results = measure_fixtures()
    assert len(results) >= 10, "the fixture texts were found"
    assert {where: found for where, found in results.items() if found} == {}


def test_varied_values_are_missed_no_more_than_the_baseline(varied: dict[str, Tally]) -> None:
    assert len(varied) == 16, "every required class and the lower-case name case were measured"
    over = {
        data_class: tally.missed
        for data_class, tally in varied.items()
        if tally.missed > MISS_BASELINE.get(data_class, 0)
    }
    assert over == {}


def test_over_masking_of_text_without_personal_data_stays_at_the_baseline() -> None:
    masked, total, _phrases = measure_over_masking()
    assert total > 500, "the neutral texts were found"
    assert masked <= OVER_MASK_BASELINE_WORDS
