"""Licence-card generator (scripts/datagen/licence_cards): canary mode and labels."""

import json
from pathlib import Path

import pytest

from app.privacy.recognisers import shaped_values
from scripts.datagen.common import load_canaries
from scripts.datagen.licence_cards.generate import build, canary_values, record


@pytest.fixture(scope="module")
def canary_run(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("cards") / "canary"
    build(out, 3, "canary")
    return out


def test_canary_values_come_from_canaries() -> None:
    c = load_canaries()
    values = canary_values()
    assert values["name"] == c["personal.name"][0]
    assert values["address"] == c["personal.address"][0]
    assert values["licence_number"] == c["personal.licence"][0]
    assert {values["mobile_number"], values["emergency_number"]} <= set(c["personal.phone"])
    for i in (1, 2, 3):
        card = record(i, values)
        for key in ("name", "address", "mobile_number", "emergency_number", "licence_number"):
            assert card["front"][key] == values[key]
        assert card["back"]["licence_number"] == values["licence_number"]


def test_canary_licence_number_is_detected_by_the_recogniser() -> None:
    number = canary_values()["licence_number"]
    spans = [s for s in shaped_values(f"DL NO. : {number}") if s.data_class == "personal.licence"]
    assert spans, number


def test_fictional_mode_keeps_the_pack_values() -> None:
    assert record(1)["front"]["licence_number"] == "QA-TX-2020-00001"
    assert record(2)["front"]["name"] == "R. Kiran Test Iyer"


def test_scenarios_kept_in_canary_mode() -> None:
    blank_tr, expired, multi = (record(i, canary_values(i)) for i in (1, 2, 3))
    assert blank_tr["front"]["validity_tr"] is None
    assert int(expired["front"]["validity_nt"][-4:]) < 2026
    assert multi["back"]["vehicles.3.class"] == "MVSD"


def test_output_is_deterministic(canary_run: Path, tmp_path: Path) -> None:
    again = tmp_path / "again"
    build(again, 3, "canary")
    for name in ("expected.json", "manifest.jsonl"):
        assert (again / name).read_bytes() == (canary_run / name).read_bytes()


def test_labels_match_rendered_values(canary_run: Path) -> None:
    records = {r["case_id"]: r for r in json.loads((canary_run / "expected.json").read_text())}
    rows = [json.loads(line) for line in (canary_run / "manifest.jsonl").read_text().splitlines()]
    assert len(rows) == 3 * 2 * 4
    for row in rows:
        expected = records[row["case_id"]][row["side"]]
        assert {k: f["value"] for k, f in row["fields"].items()} == expected
        assert (canary_run / row["file"]).is_file()


def test_each_case_prints_its_own_canaries() -> None:
    c = load_canaries()
    cards = [record(i, canary_values(i)) for i in range(1, 7)]
    for key, data_class in (("name", "personal.name"), ("licence_number", "personal.licence")):
        printed = [card["front"][key] for card in cards]
        assert printed == c[data_class][:6]
    for card in cards:
        front = card["front"]
        assert front["mobile_number"] != front["emergency_number"]
        assert set(front[k] for k in ("mobile_number", "emergency_number")) <= set(
            c["personal.phone"]
        )


def test_dates_agree_with_the_licence_year() -> None:
    for i in range(1, 7):
        card = record(i, canary_values(i))["front"]
        assert card["date_of_first_issue"][-4:] == card["licence_number"][5:9]


def test_expired_scenario_stays_expired_with_canaries() -> None:
    for i in (2, 5):
        validity = record(i, canary_values(i))["front"]["validity_nt"]
        assert int(validity[-4:]) < 2026


def test_every_licence_canary_is_recognised() -> None:
    for number in load_canaries()["personal.licence"]:
        spans = [s for s in shaped_values(number) if s.data_class == "personal.licence"]
        assert spans, number


def test_measure_counts_a_value_left_in_clear() -> None:
    from scripts.datagen.licence_cards.measure import score

    left = score({"name": "blue river stone"}, "the blue river stone is here", {})
    assert left["fields"]["name"]["left_recognisers"] is True
    number = canary_values(1)["licence_number"]
    masked = score({"licence_number": number}, f"DL NO. : {number}", {})["fields"]
    assert masked["licence_number"] == {
        "read": True,
        "seen": True,
        "left_recognisers": False,
        "left_declared": False,
        "as_licence": True,
    }
