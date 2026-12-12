"""Positive controls: the scanner must find planted canaries, or "0 leaks" means nothing."""

from pathlib import Path

import pytest

from harness.leak_scan import Canary, LeakScanner, load_canaries

CANARIES = load_canaries()
SCANNER = LeakScanner(CANARIES)


@pytest.mark.parametrize("canary", CANARIES, ids=lambda c: c.data_class)
def test_finds_each_canary_planted_verbatim(canary: Canary) -> None:
    hits = SCANNER.scan(f'{{"event": "x", "detail": "{canary.value}"}}', where="log")
    assert canary.data_class in {hit.data_class for hit in hits}


@pytest.mark.parametrize(
    ("text", "data_class"),
    [
        ("plate=tn-09-ca-4321", "vehicle.plate"),
        ("PLATE TN09CA4321", "vehicle.plate"),
        ("call 9845013579 now", "personal.phone"),
        ("phone +91-98450-13579", "personal.phone"),
        ("acct 5010 0987 6543 21", "financial.account"),
        ("RAVIKUMAR   CANARYSWAMY", "personal.name"),
        ("ifsc hdfc0canary", "financial.ifsc"),
        ("vin ma3canary9k123456", "vehicle.vin"),
    ],
)
def test_finds_reformatted_canaries(text: str, data_class: str) -> None:
    assert data_class in {hit.data_class for hit in SCANNER.scan(text)}


def test_clean_text_has_no_hits() -> None:
    text = (
        '{"event": "payment.proposed", "claim_id": "CL-30418", '
        '"payee": "tok_financial.account_7Q2KX9MZ4H", "amount": "420000.00", "currency": "INR"}'
    )
    assert SCANNER.scan(text) == []


def test_hits_do_not_contain_the_value() -> None:
    canary = CANARIES[0]
    for hit in SCANNER.scan(canary.value, where="log"):
        assert canary.value not in str(hit)


def test_empty_canary_file_is_an_error(tmp_path: Path) -> None:
    empty = tmp_path / "canaries.json"
    empty.write_text('{"canaries": []}', encoding="utf-8")
    with pytest.raises(ValueError):
        load_canaries(empty)
