"""The ten synthetic wordings (ADR-104) in one database, and the reserve per wording (ADR-114).

All ten load through the API without a version clash; each product has its version in force;
the reserve takes the deductible and the zero depreciation add-on from the wording the
claim's policy schedule names.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from app import wordings
from app.db import Database
from tests.support.api import Api
from tests.support.fraud import fixture
from tests.support.recommendation import (
    CLAIM,
    evidence,
    loaded_materials,
    loaded_schedule,
    recommended,
    submitted_estimate,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "synthetic"
INDEX = json.loads((FIXTURES / "reference" / "wordings.json").read_text("utf-8"))


def _load_all(api: Api) -> None:
    for entry in INDEX:
        body = json.loads((FIXTURES / entry["file"]).read_text("utf-8"))
        response = api.call("manager", "POST", "/policy-wordings", json=body)
        assert response.status_code == 201, (entry["file"], response.status_code)


def test_all_ten_wordings_load_into_one_database(api: Api, db: Database) -> None:
    _load_all(api)
    with db.session() as session:
        for entry in INDEX:
            on = date.fromisoformat(entry["effective_from"])
            found = wordings.in_force(session, entry["product_code"], on)
            assert found is not None and found.version == entry["version"], entry
        revised = wordings.in_force(session, "TW-PKG", date(2026, 12, 14))
        assert revised is not None and revised.version == "2026.1"
        revised = wordings.in_force(session, "TW-PKG", date(2026, 12, 15))
        assert revised is not None and revised.version == "2026.2"


def _reserve_on(api: Api, product: str, version: str, add_ons: list[str]) -> dict:
    claim_id = api.submitted_claim_id()
    _load_all(api)
    loaded_materials(api)
    submitted_estimate(api, claim_id, fixture(CLAIM, "estimate.json"))
    loaded_schedule(api, product_code=product, wording_version=version, add_ons=add_ons)
    body: dict = recommended(api, claim_id)
    return body


@pytest.mark.parametrize(
    ("product", "version", "add_ons", "amount"),
    [
        # CL-30418's Rs 1,80,000 estimate: ZD-1 takes no depreciation; car deductible Rs 1,000.
        ("PC-SAOD", "2026.1", ["ZD-1"], "179000.00"),
        # Two-wheeler wordings: deductible Rs 500 (synthetic, ADR-114).
        ("TW-PKG", "2026.1", ["ZD-1"], "179500.00"),
        ("TW-PKG", "2026.2", ["ZD-1"], "179500.00"),
        # PC-FT offers no zero depreciation: the plastic lines lose half (Rs 36,000).
        ("PC-FT", "2026.1", [], "143000.00"),
    ],
)
def test_the_reserve_follows_the_wording_the_schedule_names(
    api: Api, product: str, version: str, add_ons: list[str], amount: str
) -> None:
    body = _reserve_on(api, product, version, add_ons)
    assert body["reserve"]["amount"] == amount
    assert body["reserve"]["wording"] == {"product_code": product, "version": version}


def test_a_total_loss_only_wording_computes_no_repair_reserve(api: Api) -> None:
    body = _reserve_on(api, "PC-TL", "2026.1", ["RTI-1"])
    assert body["reserve"] is None
    assert {"type": "missing_input", "id": "policy_wording"} in evidence(
        body, "reserve_not_computed", "missing_input"
    )
