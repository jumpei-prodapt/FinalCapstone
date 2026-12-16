"""The comparison in the damage run beyond the acceptance tests (ADR-146): an unmapped
line, an item name holding a personal value, no photos, no estimate, the latest estimate
used, and the table's names passing the recognisers as reference data.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI

from app import audit
from app.damage_estimate import ITEM_PARTS
from app.db import Database
from harness.leak_scan import LeakScanner
from tests.conftest import LogCapture
from tests.support import documents
from tests.support.api import Api
from tests.support.forms import canary
from tests.support.fraud import fixture
from tests.support.images import ScriptedDetector, photo, plate_box
from tests.support.llm import FakeLLM

CLAIM = "CL-30418"
REAR_BUMPER_DENT = {"damages": [{"part": "rear_bumper", "type": "dent", "severity": "minor"}]}


def _claim_with_photo(api: Api, app: FastAPI) -> str:
    claim_id = api.submitted_claim_id()
    api.uploaded("photo", "photo_1.jpg", photo(CLAIM, "photo_1.jpg"), documents.JPEG, claim_id)
    app.state.plate_detector = ScriptedDetector(boxes=[plate_box(CLAIM, "photo_1.jpg")])
    app.state.face_detector = ScriptedDetector()
    return claim_id


def _estimate(items: list[tuple[str, int]]) -> dict[str, Any]:
    base = fixture(CLAIM, "estimate.json")
    return {
        **base,
        "items": [{"item": name, "amount": amount} for name, amount in items],
        "total": sum(amount for _, amount in items),
    }


def _outcomes(body: dict[str, Any]) -> list[tuple[int, str, str]]:
    return [
        (line["line_no"], line["rule"], line["outcome"])
        for line in body["estimate_comparison"]["lines"]
    ]


def test_a_garage_wording_not_in_the_table_is_unclear_not_unseen(
    app: FastAPI, api: Api, fake_llm: FakeLLM
) -> None:
    claim_id = _claim_with_photo(api, app)
    estimate = _estimate([("Rr Bumper Assy", 48000), ("rear bumper assembly", 47000)])
    assert api.submit_estimate(claim_id, estimate).status_code in (200, 201)
    fake_llm.respond("damage", REAR_BUMPER_DENT)

    body = api.assess_damage(claim_id).json()

    assert _outcomes(body) == [(1, "C1", "unclear"), (2, "C3", "seen_in_photos")]
    first, second = body["estimate_comparison"]["lines"]
    assert (first["expected_parts"], first["parts"]) == ([], [])
    assert (second["expected_parts"], second["parts"]) == (["rear_bumper"], ["rear_bumper"])


def test_matching_is_by_the_normalised_name_case_and_spaces_ignored(
    app: FastAPI, api: Api, fake_llm: FakeLLM
) -> None:
    claim_id = _claim_with_photo(api, app)
    estimate = _estimate([("  REAR   Bumper Assembly ", 48000)])
    assert api.submit_estimate(claim_id, estimate).status_code in (200, 201)
    fake_llm.respond("damage", REAR_BUMPER_DENT)

    assert _outcomes(api.assess_damage(claim_id).json()) == [(1, "C3", "seen_in_photos")]


def test_a_personal_value_in_an_item_name_never_comes_back(
    app: FastAPI,
    api: Api,
    db: Database,
    fake_llm: FakeLLM,
    log_capture: LogCapture,
) -> None:
    claim_id = _claim_with_photo(api, app)
    name = canary("personal.name")  # never printed
    estimate = _estimate([(f"bumper for {name}", 48000), ("tail lamp unit", 24000)])
    assert api.submit_estimate(claim_id, estimate).status_code in (200, 201)
    fake_llm.respond("damage", REAR_BUMPER_DENT)

    response = api.assess_damage(claim_id)

    assert response.status_code == 200
    assert _outcomes(response.json()) == [(1, "C1", "unclear"), (2, "C5", "not_seen_in_photos")]
    scanner = LeakScanner.from_file()
    audit_rows = [
        (f"audit:{e.action}", f"{e.reason} {e.target_id}") for e in audit.events(db, claim_id)
    ]
    found = scanner.scan_many(
        [("response", response.text), *log_capture.texts(), *audit_rows, *fake_llm.prompts()]
    )
    assert found == [], [hit.where for hit in found]


def test_a_claim_without_photos_is_still_a_conflict_with_no_comparison(
    api: Api, fake_llm: FakeLLM
) -> None:
    claim_id = api.submitted_claim_id()
    assert api.submit_estimate(claim_id, fixture(CLAIM, "estimate.json")).status_code in (
        200,
        201,
    )
    response = api.assess_damage(claim_id)
    assert (response.status_code, response.json()) == (409, {"detail": "no_photos"})
    assert fake_llm.calls == []


def test_without_an_estimate_the_damage_is_listed_with_no_lines(
    app: FastAPI, api: Api, fake_llm: FakeLLM
) -> None:
    claim_id = _claim_with_photo(api, app)
    fake_llm.respond("damage", REAR_BUMPER_DENT)

    comparison = api.assess_damage(claim_id).json()["estimate_comparison"]

    assert comparison == {
        "status": "no_estimate",
        "table_version": "items-v1",
        "estimate_id": None,
        "lines": [],
        "seen_without_estimate_line": [{"part": "rear_bumper", "severity": "minor"}],
    }


def test_the_latest_estimate_is_the_one_compared(app: FastAPI, api: Api, fake_llm: FakeLLM) -> None:
    claim_id = _claim_with_photo(api, app)
    first = api.submit_estimate(claim_id, _estimate([("boot lid repair and paint", 70000)]))
    second = api.submit_estimate(claim_id, _estimate([("rear bumper assembly", 48000)]))
    assert first.status_code in (200, 201) and second.status_code in (200, 201)
    fake_llm.respond("damage", REAR_BUMPER_DENT)

    comparison = api.assess_damage(claim_id).json()["estimate_comparison"]

    assert comparison["estimate_id"] == second.json()["estimate_id"]
    assert [line["outcome"] for line in comparison["lines"]] == ["seen_in_photos"]


def test_the_table_names_pass_the_recognisers_as_reference_data(api: Api) -> None:
    """The keys are the insurer's item names: loaded as market rates, the recognisers find
    nothing in them (ADR-051 refuses reference data they would change)."""
    body = {"version": "items-v1-check", "rates": {name: "100.00" for name in ITEM_PARTS}}
    response = api.call("manager", "PUT", "/reference/repair-rates", json=body)
    assert response.status_code in (200, 201), response.text
    assert response.json()["items"] == len(ITEM_PARTS)
