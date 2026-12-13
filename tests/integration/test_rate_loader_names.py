"""W69 (rate loader): item names reach the recognisers as sent, not only case folded.

ADR-051: every normalised item name must come back unchanged from the recognisers. A name
recogniser needs the capitals, so the loader now checks the name as sent as well.
"""

from __future__ import annotations

import httpx
import pytest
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


@pytest.mark.parametrize("gap", ["    ", "\n", "\u00a0"], ids=["four-spaces", "newline", "nbsp"])
def test_a_name_split_by_odd_spacing_is_refused(api: Api, db: Database, gap: str) -> None:
    """Review (Codex F04): the recognisers allow up to three spaces inside a name, so the
    spaces are collapsed (case kept) before the check."""
    name = gap.join(canary("personal.name").split())
    refused = _load(api, {f"bumper for {name}": "10.00"})

    assert refused.status_code == 422
    with db.session() as session:
        assert session.scalar(select(func.count()).select_from(RepairRateSet)) == 0


def test_an_item_with_a_no_break_space_still_loads(api: Api) -> None:
    """NFKC turns the no-break space into a space: that is not a sensitive value."""
    assert _load(api, {"front\u00a0bumper": "4500.00"}).status_code == 201


def test_plain_rate_items_still_load(api: Api) -> None:
    assert _load(api, {"Front Bumper": "4500.00", "headlamp": "3200.00"}).status_code == 201
