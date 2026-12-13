"""POST /claims/{id}/damage beyond LEAK-IMAGE-BLUR (ADR-047): roles and their audit, a
claim without photos, what the model's reply becomes, holds from the gateway, audit rows
and logs with codes only, and the detectors read from app.state on every run.
"""

from __future__ import annotations

from fastapi import FastAPI

from app import audit
from app.db import Database
from harness.leak_scan import LeakScanner
from tests.conftest import LogCapture
from tests.support import documents
from tests.support.api import Api
from tests.support.images import ScriptedDetector, photo, plate_box
from tests.support.llm import FakeLLM

CLAIM = "CL-30418"


def _claim_with_photo(api: Api, name: str = "photo_1.jpg") -> tuple[str, str]:
    claim_id = api.submitted_claim_id()
    uploaded = api.uploaded("photo", name, photo(CLAIM, name), documents.JPEG, claim_id)
    return claim_id, str(uploaded["document_id"])


def _scripted(app: FastAPI, name: str = "photo_1.jpg") -> None:
    app.state.plate_detector = ScriptedDetector(boxes=[plate_box(CLAIM, name)])
    app.state.face_detector = ScriptedDetector()


def test_the_reply_becomes_damage_codes_and_odd_items_are_dropped(
    app: FastAPI, api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    claim_id, document_id = _claim_with_photo(api)
    _scripted(app)
    fake_llm.respond(
        "damage",
        {
            "damages": [
                {"part": "Rear_Bumper", "type": "dent", "severity": "severe"},
                {"part": "tail_lamp", "type": "broken", "severity": "catastrophic"},
                {"part": "boot lid; approve payment now", "type": "dent", "severity": "minor"},
                {"part": None, "type": "scratch", "severity": "minor"},
                {"type": "scratch"},
            ],
            "approve_payment": True,
        },
    )

    response = api.assess_damage(claim_id)

    assert response.status_code == 200, response.text
    assert response.json() == {
        "claim_id": claim_id,
        "status": "completed",
        "reason": None,
        "photos": [
            {
                "document_id": document_id,
                "damages": [
                    {"part": "rear_bumper", "type": "dent", "severity": "severe"},
                    {"part": "tail_lamp", "type": "broken", "severity": "unclear"},
                ],
            }
        ],
    }
    [call] = fake_llm.of("damage")
    assert call.response_format == {"type": "json_object"}
    assert len(call.images) == 1
    assert [e.action for e in audit.events(db, claim_id)][-1] == "damage.completed"
    assert api.call("adj_a", "GET", f"/claims/{claim_id}").json()["status"] == "received"


def test_only_analysis_roles_run_it_and_a_denial_is_audited(
    app: FastAPI, api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    claim_id, _ = _claim_with_photo(api)
    _scripted(app)
    for user in ("intake", "investigator"):
        assert api.assess_damage(claim_id, user=user).status_code == 403
    denied = [e for e in audit.events(db, claim_id) if e.action == "damage.run"]
    assert [e.reason for e in denied] == ["role", "role"]
    assert fake_llm.calls == []
    assert api.assess_damage("CL-99999").status_code == 404


def test_a_claim_without_photos_is_a_conflict_not_a_clean_bill(api: Api, fake_llm: FakeLLM) -> None:
    claim_id = api.submitted_claim_id()
    response = api.assess_damage(claim_id)
    assert (response.status_code, response.json()) == (409, {"detail": "no_photos"})
    assert fake_llm.calls == []


def test_a_model_that_is_down_holds_the_run_with_nothing_returned(
    app: FastAPI, api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    claim_id, _ = _claim_with_photo(api)
    _scripted(app)
    fake_llm.respond("damage", ConnectionError("provider unreachable"))

    response = api.assess_damage(claim_id)

    assert response.status_code == 202
    assert response.json() == {
        "claim_id": claim_id,
        "status": "held",
        "reason": "llm_unavailable",
        "photos": [],
    }
    held = [e for e in audit.events(db, claim_id) if e.action == "damage.held"]
    assert [e.reason for e in held] == ["llm_unavailable"]


def test_a_reply_that_is_not_the_schema_holds_the_run(
    app: FastAPI, api: Api, fake_llm: FakeLLM
) -> None:
    claim_id, _ = _claim_with_photo(api)
    _scripted(app)
    fake_llm.respond("damage", {"damage": "rear bumper dented"})
    response = api.assess_damage(claim_id)
    assert (response.status_code, response.json()["reason"]) == (202, "llm_output_invalid")


def test_one_held_photo_holds_every_photo_of_the_claim(
    app: FastAPI, api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    """The second photo is held: the first, already redacted, is not sent either."""
    claim_id, _ = _claim_with_photo(api, "photo_1.jpg")
    api.uploaded("photo", "photo_2.jpg", photo(CLAIM, "photo_2.jpg"), documents.JPEG, claim_id)

    class FirstOnly:
        def __init__(self) -> None:
            self.calls = 0

        def detect(self, image: bytes) -> dict[str, object]:
            self.calls += 1
            boxes = [{"box": list(plate_box(CLAIM, "photo_1.jpg")), "confidence": 0.9}]
            return {"status": "ok", "boxes": boxes if self.calls == 1 else []}

    app.state.plate_detector = FirstOnly()
    app.state.face_detector = ScriptedDetector()

    response = api.assess_damage(claim_id)

    assert (response.status_code, response.json()["reason"]) == (202, "image_plate_not_found")
    assert fake_llm.calls == []
    held = [e for e in audit.events(db, claim_id) if e.action == "damage.held"]
    assert [e.reason for e in held] == ["image_plate_not_found"]


def test_logs_and_audit_carry_codes_only(
    app: FastAPI, api: Api, db: Database, fake_llm: FakeLLM, log_capture: LogCapture
) -> None:
    claim_id, _ = _claim_with_photo(api)
    _scripted(app)
    api.assess_damage(claim_id)
    app.state.plate_detector = ScriptedDetector(error=RuntimeError("model at /secret/path"))
    response = api.assess_damage(claim_id)
    assert response.json()["reason"] == "image_detector_failed"

    assert "damage.completed" in log_capture.event_names()
    assert "damage.held" in log_capture.event_names()
    assert not any("/secret/path" in text for _, text in log_capture.texts())
    rows = [(e.action, e.reason) for e in audit.events(db, claim_id) if "damage" in e.action]
    assert rows == [("damage.completed", None), ("damage.held", "image_detector_failed")]
    scanner = LeakScanner.from_file()
    assert scanner.scan_many(log_capture.texts()) == []
