"""The keyless demo API answers from recorded replies (ADR-179), on a stand-in recording.

`scripts.demo.serve` without a key installs scripts/demo/replay_api.py: the replayer as the
model transport and a middleware that scopes each model request. Pinned here, apart from the
committed file:

- a click on a recorded stage is answered through the gateway and disclosed: one audit row
  `demo.recorded_reply` (actor `demo_replay`) and the claim's `recorded_stages`;
- a later run that is not recorded (live, or held) removes the badge;
- a photo uploaded after the seed binds nothing: the damage run is held, never answered
  with another photo's reply;
- Q4's summary is answered from the recording for the injury handler only, flagged
  `recorded_reply`; an adjuster is refused before any model call;
- misses (the copilot, not recorded) never trip the circuit breaker that would hold the
  recorded prompts.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from harness.eval_run import DocRefs
from scripts.demo import recorded, replay_api, walk
from scripts.demo import seed as demo_seed
from scripts.demo.env import env_values, paths
from tests.integration.demo_state import copy_demo_state
from tests.support.llm import FakeEmbedder, FakeLLM

UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
CODES = ("accidental_external_damage", "within_policy_period", "valid_driving_licence")
Q1 = "CL-30418"


def _stand_in() -> FakeLLM:
    def coverage(call: Any) -> dict[str, Any]:
        found = UUID.findall(call.messages[1]["content"])
        if not found:
            return {"conditions": [{"condition_code": c, "result": "unclear"} for c in CODES]}
        evidence = {"document_id": found[0], "page": 1}
        return {
            "conditions": [
                {"condition_code": c, "result": "met", "evidence": evidence} for c in CODES
            ]
        }

    model = FakeLLM()
    model.respond("coverage", coverage)
    model.respond(
        "extraction",
        {
            "facts": [
                {"field": "incident_date", "value": "2026-12-01", "confidence": 0.9, "page": 1}
            ]
        },
    )
    model.respond(
        "damage", {"damages": [{"part": "rear_bumper", "type": "dent", "severity": "moderate"}]}
    )
    model.respond(
        "summary", {"points": [{"text": "The report lists the treatment by page.", "pages": [1]}]}
    )
    return model


@pytest.fixture(scope="module")
def recording(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """The stand-in's replies for every prompt a recording run sends, Q4's summary included."""
    directory = tmp_path_factory.mktemp("recording")
    recorder = recorded.Recorder(_stand_in(), DocRefs())
    demo_seed.seed(directory / "state", transport=recorder, summary=True)
    path = directory / "replies.json"
    recorded.save(recorder.replies, {"model": "test-model", "complete": True}, path)
    return path


@pytest.fixture(scope="module")
def seeded(recording: Path, tmp_path_factory: pytest.TempPathFactory) -> Path:
    """One seed that replays the recording; each test works on its own copy of it."""
    state = tmp_path_factory.mktemp("seeded") / "demo"
    outcomes: dict[str, dict[str, str]] = {}
    replayer = recorded.Replayer(recorded.load(recording), DocRefs())
    demo_seed.seed(state, transport=replayer, report=outcomes)
    assert outcomes[Q1] == dict.fromkeys(("extraction", "coverage", "damage"), "completed")
    return state


@pytest.fixture
def api(recording: Path, seeded: Path, tmp_path: Path) -> Iterator[Any]:
    state = copy_demo_state(seeded, tmp_path / "demo")
    values = env_values(state)
    assert values["DATABASE_URL"] == f"sqlite:///{paths(state).db_file}"
    app = create_app(
        Settings(
            database_url=values["DATABASE_URL"],
            token_pepper=values["TOKEN_PEPPER"],
            vault_key=values["VAULT_KEY"],
            document_key=values["DOCUMENT_KEY"],
        )
    )
    replay_api.install(app, state, recording)
    app.state.embedder = FakeEmbedder()
    tokens = walk.read_tokens(state)
    with TestClient(app, raise_server_exceptions=False) as http:
        yield Api(http, tokens, app)
    app.state.db.engine.dispose()


class Api:
    def __init__(self, http: Any, tokens: dict[str, str], app: Any) -> None:
        self.http, self.tokens, self.app = http, tokens, app
        self.keys = 0

    def call(self, user: str, method: str, path: str, body: Any = None) -> Any:
        headers = {"Authorization": f"Bearer {self.tokens[user]}"}
        if method == "POST":
            self.keys += 1
            headers["Idempotency-Key"] = f"keyless-{self.keys}"
            body = {} if body is None else body
        return self.http.request(method, path, json=body, headers=headers)

    def recorded_stages(self, claim_id: str) -> list[str]:
        reply = self.call("adjuster_a", "GET", f"/claims/{claim_id}")
        assert reply.status_code == 200
        stages: list[str] = reply.json()["recorded_stages"]
        return stages

    def replay_rows(self, claim_id: str) -> list[tuple[str, str]]:
        trail = self.call("claims_manager", "GET", f"/claims/{claim_id}/audit").json()
        return [(r["actor"], r["reason"]) for r in trail if r["action"] == "demo.recorded_reply"]


def test_the_seed_stores_the_batch_stages_and_the_claim_says_they_were_recorded(api: Api) -> None:
    assert api.recorded_stages(Q1) == ["extraction", "coverage", "damage"]
    assert sorted(api.replay_rows(Q1)) == [
        ("demo_seed", "coverage"), ("demo_seed", "damage"), ("demo_seed", "extraction"),
    ]  # fmt: skip


def test_a_click_on_a_recorded_stage_is_answered_from_the_recording_and_audited(api: Api) -> None:
    coverage = api.call("adjuster_a", "POST", f"/claims/{Q1}/coverage")
    assert coverage.status_code in (200, 201), coverage.json()
    damage = api.call("adjuster_a", "POST", f"/claims/{Q1}/damage")
    assert damage.status_code in (200, 201), damage.json()
    assert [p["damages"][0]["part"] for p in damage.json()["photos"]] == ["rear_bumper"] * 3
    assert ("demo_replay", "coverage") in api.replay_rows(Q1)
    assert ("demo_replay", "damage") in api.replay_rows(Q1)
    assert api.recorded_stages(Q1) == ["extraction", "coverage", "damage"]


def test_a_run_the_recording_does_not_answer_removes_the_badge(api: Api) -> None:
    api.app.state.llm_transport = _stand_in()  # a live model: answered, not recorded
    assert api.call("adjuster_a", "POST", f"/claims/{Q1}/coverage").status_code in (200, 201)
    assert api.recorded_stages(Q1) == ["extraction", "damage"]
    api.app.state.llm_transport = recorded.Replayer({}, DocRefs())  # held
    assert api.call("adjuster_a", "POST", f"/claims/{Q1}/damage").status_code == 202
    assert api.recorded_stages(Q1) == ["extraction"]


def test_a_photo_uploaded_after_the_seed_is_never_answered_from_the_recording(api: Api) -> None:
    photo = (Path(walk.ROOT) / "tests/fixtures/synthetic/claims/CL-30502/photo_1.jpg").read_bytes()
    api.keys += 1
    uploaded = api.http.post(
        "/intake/documents",
        data={"kind": "photo", "claim_id": "CL-30701"},
        files={"file": ("late.jpg", photo[:-2] + b"\xff\xd9", "image/jpeg")},
        headers={
            "Authorization": f"Bearer {api.tokens['intake_agent']}",
            "Idempotency-Key": f"keyless-{api.keys}",
        },
    )
    assert uploaded.status_code in (200, 201)
    before = api.replay_rows("CL-30701")
    held = api.call("adjuster_a", "POST", "/claims/CL-30701/damage")
    assert held.status_code == 202
    assert held.json()["reason"] == "llm_unavailable"
    assert api.replay_rows("CL-30701") == before
    assert "damage" not in api.recorded_stages("CL-30701")


def test_q4_summary_is_answered_from_the_recording_for_the_injury_handler_only(api: Api) -> None:
    docs = api.call("claims_manager", "GET", "/claims/CL-29915/documents").json()
    report = next(d["document_id"] for d in docs if d.get("kind") == "medical_report")
    refused = api.call("adjuster_a", "POST", f"/documents/{report}/summary")
    assert refused.status_code == 403
    assert refused.json()["detail"] == "medical_restricted"
    summary = api.call("injury_handler", "POST", f"/documents/{report}/summary")
    assert summary.status_code == 200, summary.json()
    body = summary.json()
    assert body["recorded_reply"] is True
    assert body["points"] and body["unread_pages"] == [7, 8, 19]
    trail = api.call("claims_manager", "GET", "/claims/CL-29915/audit").json()
    rows = [r for r in trail if r["action"] == "demo.recorded_reply"]
    assert [(r["actor"], r["reason"], r["target_id"]) for r in rows] == [
        ("demo_replay", "summary", report)
    ]


def test_misses_never_trip_the_breaker_that_would_hold_recorded_prompts(api: Api) -> None:
    for _ in range(4):
        asked = api.call("adjuster_a", "POST", f"/claims/{Q1}/copilot", {"question": "Covered?"})
        assert asked.status_code == 202
    assert api.call("adjuster_a", "POST", f"/claims/{Q1}/coverage").status_code in (200, 201)


def test_the_web_ui_shows_the_badge_where_the_api_says_the_reply_was_recorded(api: Api) -> None:
    """The screen takes the fact from the API (`recorded_stages`, `recorded_reply`) only."""
    from tests.integration.test_web_ui import Web
    from web.main import create_app as create_web

    roles = {"adjuster_a": "adjuster", "injury_handler": "injury_handler"}
    users = {name: {"role": role, "token": api.tokens[name]} for name, role in roles.items()}
    web = Web(create_web(api_http=api.http, users=users))
    web.act_as("adjuster_a")
    assert api.call("adjuster_a", "POST", f"/claims/{Q1}/recommendation").status_code == 200
    badge = 'data-testid="recorded-reply"'
    # The checklist names three stages; the Evidence tab shows extraction, coverage, damage.
    for tab in ("assessment", "coverage"):
        page = web.client.get(f"/claims/{Q1}/tab/{tab}")
        assert page.status_code == 200
        assert page.text.count(badge) == 3, tab
    unrecorded = web.client.get("/claims/CL-30704/tab/coverage")
    # CL-30704: no document to extract (no model call, no badge) and no photo: coverage only.
    assert unrecorded.text.count(badge) == 1
    web.act_as("injury_handler")
    docs = api.call("claims_manager", "GET", "/claims/CL-29915/documents").json()
    report = next(d["document_id"] for d in docs if d.get("kind") == "medical_report")
    summary = web.post(f"/claims/CL-29915/documents/{report}/summary")
    assert summary.text.count(badge) == 1
    assert "Recorded model reply" in summary.text
