"""The photos screen's comparison section (ADR-146), driven with AppTest against the API in
process, as tests/integration/test_workbench_ui.py drives the other screens."""

from __future__ import annotations

import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from streamlit.testing.v1 import AppTest

from app.db import Database
from tests.support.api import Api
from tests.support.copilot import sign_in_others
from tests.support.forms import CANARIES
from tests.support.fraud import file_claim, fixture
from tests.support.images import ScriptedDetector, plate_box
from tests.support.llm import FakeLLM

UI = Path(__file__).resolve().parents[2] / "ui"
CLAIM = "CL-30418"
SECTION = "Damage compared with the estimate"


@pytest.fixture(autouse=True)
def _workbench_on_path() -> Iterator[None]:
    sys.path.insert(0, str(UI))
    yield
    sys.path.remove(str(UI))


def _photos_screen(api: Api, db: Database, claim_id: str) -> AppTest:
    sign_in_others(api, db)
    at = AppTest.from_file(str(UI / "screens" / "photos.py"), default_timeout=60)
    at.session_state["api_http"] = api.client
    at.session_state["token"] = api.tokens["adj_a"]
    at.session_state["role"] = "adjuster"
    at.session_state["claim_id"] = claim_id
    at.run()
    assert not at.exception, [e.value for e in at.exception]
    return at


def _assess(at: AppTest) -> None:
    [run] = [b for b in at.button if b.label == "Assess damage from photos"]
    run.click().run()
    assert not at.exception, [e.value for e in at.exception]


def _shown(at: AppTest) -> str:
    parts = [str(e.value) for kind in ("subheader", "markdown", "caption") for e in at.get(kind)]
    parts += [str(e.value) for kind in ("error", "warning", "info") for e in at.get(kind)]
    parts += [t.value.to_string() for t in at.dataframe]
    return "\n".join(parts)


def _filed(api: Api, app: FastAPI) -> str:
    claim_id = file_claim(api, CLAIM)
    app.state.plate_detector = ScriptedDetector(boxes=[plate_box(CLAIM, "photo_1.jpg")])
    app.state.face_detector = ScriptedDetector()
    return claim_id


def test_the_photos_screen_shows_each_estimate_line_against_the_photos(
    app: FastAPI, api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    claim_id = _filed(api, app)
    fake_llm.respond(
        "damage",
        {
            "damages": [
                {"part": "rear_bumper", "type": "dent", "severity": "moderate"},
                {"part": "tail_lamp", "type": "scratch", "severity": "minor"},
                {"part": "windscreen", "type": "crack", "severity": "minor"},
            ]
        },
    )
    at = _photos_screen(api, db, claim_id)
    assert "No comparison yet" in _shown(at)

    _assess(at)

    shown = _shown(at)
    assert SECTION in shown
    for label in (
        "Seen in the photos",
        "Not seen in these photos",
        "Not visible in a photo",
        "could it be repaired?",
        "windscreen",
        "not a finding",
    ):
        assert label in shown, label
    assert "₹48,000.00" in shown
    for line in fixture(CLAIM, "estimate.json")["items"]:
        assert line["item"] not in shown, "never the garage's item name"
    assert not [c.data_class for c in CANARIES if c.value in shown]


def test_a_held_run_shows_no_comparison(
    app: FastAPI, api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    claim_id = _filed(api, app)
    fake_llm.respond("damage", ConnectionError("provider unreachable"))
    at = _photos_screen(api, db, claim_id)

    _assess(at)

    shown = _shown(at)
    assert "OPENAI_API_KEY" in shown
    assert "No comparison yet" in shown and "a held run gives no comparison" in shown
    assert "Seen in the photos" not in shown
