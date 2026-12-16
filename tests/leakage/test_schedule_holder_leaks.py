"""Red line 1 on the policyholder's phone and account on the policy schedule (ADR-154).

They are canary values here. Loaded, replaced, refused or compared, they appear in clear
in no response (the schedule's, a 422, the recommendation's), log line, audit row or other
stored text: only their tokens are stored, and no token is returned either.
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
from tests.support.forms import canary, cl_30418_form
from tests.support.llm import FakeLLM
from tests.support.recommendation import load_schedule, prepared_claim, recommended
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
@pytest.mark.req("RECOMMEND-IDENTITY-NOT-FAST-TRACK")
def test_the_holder_on_the_schedule_is_stored_and_answered_as_nothing_clear(
    api: Api, db: Database, log_capture: LogCapture, tmp_path: Path
) -> None:
    created = load_schedule(api)
    replaced = load_schedule(api, holder_account=canary("financial.account", 1))

    assert created.status_code == 201 and replaced.status_code == 200
    for response in (created, replaced):
        body = response.json()
        assert "holder_phone" not in body and "holder_account" not in body, body
        assert "tok_" not in response.text, "no token is returned"
    _clean(api, db, log_capture, tmp_path)


@pytest.mark.req("LEAK-ERRORS")
@pytest.mark.parametrize(
    "overrides",
    [
        {"holder_account": canary("personal.phone")},  # not an account number
        {"holder_phone": canary("personal.phone") + " ext " + "9" * 20},  # too long
        {"holder_account": canary("financial.account", 0) + "0" * 20},  # too long
    ],
    ids=["phone-as-account", "phone-too-long", "account-too-long"],
)
def test_a_refused_holder_value_is_not_echoed_or_stored(
    api: Api,
    db: Database,
    log_capture: LogCapture,
    tmp_path: Path,
    overrides: dict[str, str],
) -> None:
    refused = load_schedule(api, **overrides)

    assert refused.status_code == 422, refused.status_code
    _clean(api, db, log_capture, tmp_path)


@pytest.mark.req("LEAK-ERRORS")
@pytest.mark.req("RECOMMEND-IDENTITY-NOT-FAST-TRACK")
def test_comparing_the_claimant_with_the_holder_leaves_nothing_clear(
    api: Api,
    app: FastAPI,
    db: Database,
    fake_llm: FakeLLM,
    log_capture: LogCapture,
    tmp_path: Path,
) -> None:
    form = cl_30418_form()
    form["payee"]["account_number"] = canary("financial.account", 1)
    prepared = prepared_claim(api, app, fake_llm, form=form)

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "standard_review", body["reasons"]
    _clean(api, db, log_capture, tmp_path)
