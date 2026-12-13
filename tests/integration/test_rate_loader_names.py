"""W69 (rate loader): item names reach the recognisers as sent, not only case folded.

ADR-051: every normalised item name must come back unchanged from the recognisers. A name
recogniser needs the capitals, so the loader now checks the name as sent as well.
"""

from __future__ import annotations

import httpx
from sqlalchemy import func, select

from app.db import Database
from app.fraud.models import RepairRateSet
from tests.support.api import Api
from tests.support.forms import canary


def _load(api: Api, rates: dict[str, str]) -> httpx.Response:
    body = {"version": "synthetic-2026-12", "rates": rates}
    return api.call("manager", "PUT", "/reference/repair-rates", json=body)


def test_a_capitalised_name_in_a_rate_item_is_refused(api: Api, db: Database) -> None:
    name = canary("personal.name")  # capitalised as written; never printed
    refused = _load(api, {"front bumper": "4500.00", f"bumper for {name}": "10.00"})

    assert refused.status_code == 422
    assert refused.json() == {"detail": "sensitive_value_in_reference_data"}
    with db.session() as session:
        assert session.scalar(select(func.count()).select_from(RepairRateSet)) == 0


def test_plain_rate_items_still_load(api: Api) -> None:
    assert _load(api, {"Front Bumper": "4500.00", "headlamp": "3200.00"}).status_code == 201
