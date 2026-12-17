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
    values = canary_values()
    blank_tr, expired, multi = (record(i, values) for i in (1, 2, 3))
    assert blank_tr["front"]["validity_tr"] is None
    assert expired["front"]["validity_nt"].endswith("2022")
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
