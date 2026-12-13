"""Red line 1 on the inputs the recommendation and the reserve add (ADR-060 to ADR-063).

- The parts catalogue is reference data: a sensitive value in an item name or a version is
  refused (422 `sensitive_value_in_reference_data`, as the market rates in ADR-051) and
  stored nowhere.
- The policy schedule carries the policy number: it is tokenised, never returned, logged
  or audited in clear, on creation and on replacement.
- A payout's reason code is a code: a value typed into it is refused without echo.
- Refused requests leave no clear value in the denial rows or logs.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi import FastAPI

from app.config import Settings
from app.db import Database
from harness.leak_scan import LeakScanner
from tests.conftest import LogCapture
from tests.support.api import Api
from tests.support.forms import canary
from tests.support.llm import FakeLLM
from tests.support.recommendation import (
    CATALOGUE,
    load_materials,
    load_schedule,
    prepared_claim,
    recommend,
    recommended,
)
from tests.support.storage import storage_texts

SCANNER = LeakScanner.from_file()


@pytest.fixture
def settings(settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Run from the test's directory, so the storage scan sees any file the app writes."""
    monkeypatch.chdir(tmp_path)
    return settings


def _clean(api: Api, db: Database, log_capture: LogCapture, tmp_path: Path) -> None:
    found = SCANNER.scan_many(
        item
        for sink in (api.responses, storage_texts(db, tmp_path), log_capture.texts())
        for item in sink
    )
    assert found == [], "\n".join(map(str, found))


@pytest.mark.req("LEAK-ERRORS")
@pytest.mark.parametrize(
    ("materials", "version"),
    [
        (CATALOGUE | {f"bumper for {canary('personal.phone')}": "plastic"}, "parts-2026-12"),
        (CATALOGUE | {f"panel {canary('financial.account')}": "metal"}, "parts-2026-12"),
        (CATALOGUE, f"parts {canary('personal.name')}"),
    ],
    ids=["phone-in-item", "account-in-item", "name-in-version"],
)
def test_a_sensitive_value_in_the_catalogue_is_refused_and_stored_nowhere(
    api: Api,
    db: Database,
    log_capture: LogCapture,
    tmp_path: Path,
    materials: dict[str, str],
    version: str,
) -> None:
    refused = load_materials(api, materials, version=version)

    assert refused.status_code == 422
    assert refused.json() == {"detail": "sensitive_value_in_reference_data"}
    _clean(api, db, log_capture, tmp_path)


@pytest.mark.req("LEAK-ERRORS")
def test_a_value_typed_into_the_reason_code_is_refused_without_echo(
    api: Api, db: Database, log_capture: LogCapture, tmp_path: Path
) -> None:
    claim_id = api.submitted_claim_id()
    refused = api.propose(claim_id, "420000.00", excess_reason_code=canary("financial.account"))

    assert refused.status_code == 422
    assert api.payments_of(claim_id) == []
    _clean(api, db, log_capture, tmp_path)


@pytest.mark.req("LEAK-LOGS")
def test_schedules_recommendations_and_refusals_keep_values_out_of_logs_and_audit(
    api: Api,
    app: FastAPI,
    db: Database,
    fake_llm: FakeLLM,
    log_capture: LogCapture,
    tmp_path: Path,
) -> None:
    """The schedule loaded, replaced and refused; a recommendation computed, read and
    refused: no clear value in any response, table (audit rows included) or log line."""
    prepared = prepared_claim(api, app, fake_llm, damage=None)
    assert load_schedule(api, idv="600000.00").status_code == 200
    assert load_schedule(api, user="adj_a").status_code == 403
    recommended(api, prepared.claim_id)
    path = f"/claims/{prepared.claim_id}/recommendation"
    assert api.call("adj_b", "GET", path).status_code == 200
    assert recommend(api, prepared.claim_id, user="intake").status_code == 403

    _clean(api, db, log_capture, tmp_path)
