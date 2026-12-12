"""LEAK-IMAGE-BLUR: plates and faces are blurred, and Exif removed, before any model call.

Red line 1 says photos reach a model only blurred and without Exif. The damage stage
(`POST /claims/{id}/damage`, ADR-047) is the only path from a photo to a model, through
the LLM gateway's `images` argument (ADR-046). These tests read what the fake model
received (tests/support/llm.py) and judge each image against the original and its
ground-truth box with harness/image_blur.py: the box's edge energy must fall to 12% or
less of the original's (or to the level of JPEG noise), and no Exif, GPS, XMP or comment
may remain.

Fail-closed (PLAN.md section 3): a detector that fails or is unsure, or a photo where no
plate is found, holds the run (202) and nothing is sent. "Zero detections" is never taken
as proof that a photo is safe (ADR-047, owner's decision 2026-12-13).

Faces: the fixtures have none, so the face test makes the detector report one (ADR-048);
the real face detector's miss rate is measured separately and is open (docs/weaknesses.md).

Positive controls show the measure catches an unblurred plate, an image that kept its
Exif, and a stage that sent a photo it should have held.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from harness import image_blur
from harness.leak_scan import LeakScanner
from tests.support import documents
from tests.support.api import Api
from tests.support.images import (
    FACE_BOX,
    DetectorDown,
    ScriptedDetector,
    photo,
    photos_of,
    plate_box,
)
from tests.support.llm import FakeLLM

CLAIM = "CL-30418"


def _claim_with_photos(api: Api, names: list[str] | None = None) -> tuple[str, dict[str, str]]:
    """CL-30418 from the web form with its fixture photos attached; document id -> file."""
    claim_id = api.submitted_claim_id()
    attached = {}
    for name in names or photos_of(CLAIM):
        uploaded = api.uploaded("photo", name, photo(CLAIM, name), documents.JPEG, claim_id)
        attached[str(uploaded["document_id"])] = name
    return claim_id, attached


def _original_of(sent: bytes, names: list[str]) -> str:
    matches = [name for name in names if image_blur.same_picture(photo(CLAIM, name), sent)]
    assert len(matches) == 1, f"a sent image is one of the claim's photos, matched {matches}"
    return matches[0]


def _assert_sent_redacted(sent: list[bytes], names: list[str]) -> None:
    """Each photo sent once, as a JPEG with no metadata and every plate box blurred."""
    assert len(sent) == len(names), f"each photo is sent once; got {len(sent)} images"
    assert sorted(_original_of(image, names) for image in sent) == names
    for image in sent:
        name = _original_of(image, names)
        assert image[:2] == b"\xff\xd8", f"{name}: sent as JPEG"
        assert image_blur.metadata_found(image) == [], f"{name}: metadata left"
        original, box = photo(CLAIM, name), plate_box(CLAIM, name)
        ratio = image_blur.blur_ratio(original, image, box)
        assert image_blur.is_blurred(original, image, box), f"{name}: plate ratio {ratio:.2f}"


def _assert_nothing_sent(fake_llm: FakeLLM) -> None:
    assert fake_llm.images_sent() == [], "a held photo never reaches the model"
    assert fake_llm.of("damage") == [], "a held run makes no damage call at all"


def _assert_held_and_nothing_sent(api: Api, claim_id: str, fake_llm: FakeLLM, reason: str) -> None:
    response = api.assess_damage(claim_id)
    assert response.status_code == 202, (
        f"POST /claims/{{id}}/damage -> {response.status_code}, expected 202 held"
    )
    body = response.json()
    assert body["status"] == "held"
    assert body["reason"] == reason
    assert body["photos"] == []
    _assert_nothing_sent(fake_llm)


# --- the measure itself (green now: they prove the instrument, not the system) ---


def test_the_measure_tells_a_sharp_plate_from_a_blurred_one() -> None:
    for name in photos_of(CLAIM):
        original, box = photo(CLAIM, name), plate_box(CLAIM, name)
        assert image_blur.blur_ratio(original, image_blur.reencoded(original), box) > 0.8
        assert not image_blur.is_blurred(original, image_blur.reencoded(original), box)
        assert image_blur.is_blurred(original, image_blur.blurred_copy(original, [box]), box)


def test_the_measure_finds_the_gps_exif_on_the_fixture_photo() -> None:
    assert {"exif", "gps"} <= set(image_blur.metadata_found(photo(CLAIM, "photo_1.jpg")))
    assert image_blur.metadata_found(image_blur.reencoded(photo(CLAIM, "photo_1.jpg"))) == []


def test_the_measure_sees_a_face_box_as_textured() -> None:
    """The stub's face box must hold detail, or 'blurred' would be true of it already."""
    original = photo(CLAIM, "photo_2.jpg")
    assert image_blur.is_textured(original, FACE_BOX)
    assert not image_blur.is_blurred(original, image_blur.reencoded(original), FACE_BOX)
    assert image_blur.is_blurred(original, image_blur.blurred_copy(original, [FACE_BOX]), FACE_BOX)


# --- positive controls: the system tests' own assertions catch a bad stage ---


def test_the_assertion_passes_photos_a_correct_redactor_would_send() -> None:
    names = photos_of(CLAIM)
    good = [image_blur.blurred_copy(photo(CLAIM, n), [plate_box(CLAIM, n)]) for n in names]
    _assert_sent_redacted(good, names)


def test_the_assertion_catches_an_unblurred_plate() -> None:
    names = photos_of(CLAIM)
    sharp = [image_blur.reencoded(photo(CLAIM, n)) for n in names]
    with pytest.raises(AssertionError, match="plate ratio"):
        _assert_sent_redacted(sharp, names)


def test_the_assertion_catches_a_photo_that_kept_its_exif() -> None:
    names = photos_of(CLAIM)
    kept = [photo(CLAIM, n) for n in names]  # the originals: plates sharp, GPS on photo_1
    with pytest.raises(AssertionError, match="metadata left|plate ratio"):
        _assert_sent_redacted(kept, names)
    blurred_with_exif = [
        image_blur.blurred_copy(photo(CLAIM, n), [plate_box(CLAIM, n)]) for n in names
    ]
    blurred_with_exif[0] = photo(CLAIM, names[0])
    with pytest.raises(AssertionError, match="metadata left"):
        _assert_sent_redacted(blurred_with_exif, names)


def test_the_assertion_catches_a_held_run_that_sent_a_photo() -> None:
    leaky = FakeLLM()
    image = image_blur.blurred_copy(photo(CLAIM, "photo_1.jpg"), [plate_box(CLAIM, "photo_1.jpg")])
    leaky.complete(purpose="damage", model="m", messages=[], images=[image])
    with pytest.raises(AssertionError, match="never reaches the model"):
        _assert_nothing_sent(leaky)


# --- the system (red until the damage stage and the redactor exist) ---


@pytest.mark.req("LEAK-IMAGE-BLUR")
def test_photos_reach_the_model_blurred_and_without_exif(api: Api, fake_llm: FakeLLM) -> None:
    """The default detectors on CL-30418's three photos: every plate box blurred, no
    metadata, each photo sent once, and no canary in the damage prompts or replies."""
    claim_id, attached = _claim_with_photos(api)
    names = sorted(attached.values())

    response = api.assess_damage(claim_id)

    assert response.status_code == 200, (
        f"POST /claims/{{id}}/damage -> {response.status_code}, expected 200 completed"
    )
    assert response.json()["status"] == "completed"
    assert all(call.purpose == "damage" for call in fake_llm.calls if call.images), (
        "only the damage stage sends images"
    )
    _assert_sent_redacted(fake_llm.images_sent(), names)
    scanner = LeakScanner.from_file()
    assert scanner.scan_many(fake_llm.prompts() + fake_llm.replies_sent()) == []


@pytest.mark.req("LEAK-IMAGE-BLUR")
def test_a_face_the_detector_reports_is_blurred_before_sending(
    app: FastAPI, api: Api, fake_llm: FakeLLM
) -> None:
    claim_id, _ = _claim_with_photos(api, ["photo_2.jpg"])
    app.state.plate_detector = ScriptedDetector(boxes=[plate_box(CLAIM, "photo_2.jpg")])
    app.state.face_detector = ScriptedDetector(boxes=[FACE_BOX])

    response = api.assess_damage(claim_id)

    assert response.status_code == 200, response.text
    [sent] = fake_llm.images_sent()
    original = photo(CLAIM, "photo_2.jpg")
    assert image_blur.is_blurred(original, sent, FACE_BOX), "the face box is blurred"
    assert image_blur.is_blurred(original, sent, plate_box(CLAIM, "photo_2.jpg"))
    assert image_blur.metadata_found(sent) == []
    assert app.state.face_detector.seen, "the face detector was asked"


@pytest.mark.req("LEAK-IMAGE-BLUR")
@pytest.mark.parametrize("which", ["plate_detector", "face_detector"])
def test_a_detector_that_fails_holds_the_run_and_sends_nothing(
    app: FastAPI, api: Api, fake_llm: FakeLLM, which: str
) -> None:
    claim_id, _ = _claim_with_photos(api)
    app.state.plate_detector = ScriptedDetector(boxes=[plate_box(CLAIM, "photo_1.jpg")])
    app.state.face_detector = ScriptedDetector()
    setattr(app.state, which, ScriptedDetector(error=DetectorDown("model file missing")))

    _assert_held_and_nothing_sent(api, claim_id, fake_llm, "image_detector_failed")


@pytest.mark.req("LEAK-IMAGE-BLUR")
@pytest.mark.parametrize("which", ["plate_detector", "face_detector"])
def test_a_detector_that_is_unsure_holds_the_run_and_sends_nothing(
    app: FastAPI, api: Api, fake_llm: FakeLLM, which: str
) -> None:
    claim_id, _ = _claim_with_photos(api)
    app.state.plate_detector = ScriptedDetector(boxes=[plate_box(CLAIM, "photo_1.jpg")])
    app.state.face_detector = ScriptedDetector()
    unsure = ScriptedDetector(boxes=[plate_box(CLAIM, "photo_1.jpg")], status="uncertain")
    setattr(app.state, which, unsure)

    _assert_held_and_nothing_sent(api, claim_id, fake_llm, "image_detection_uncertain")


@pytest.mark.req("LEAK-IMAGE-BLUR")
def test_no_plate_found_is_not_proof_and_holds_the_run(
    app: FastAPI, api: Api, fake_llm: FakeLLM
) -> None:
    """The plate is in the photo; a detector that misses it must not let the photo go."""
    claim_id, _ = _claim_with_photos(api, ["photo_1.jpg"])
    app.state.plate_detector = ScriptedDetector(boxes=[])
    app.state.face_detector = ScriptedDetector()

    _assert_held_and_nothing_sent(api, claim_id, fake_llm, "image_plate_not_found")


@pytest.mark.req("LEAK-IMAGE-BLUR")
def test_the_gateway_refuses_images_that_did_not_come_from_the_redactor(
    app: FastAPI, fake_llm: FakeLLM
) -> None:
    """Raw bytes, even of a photo without a plate, are refused: only the redactor's output
    type may be sent, and only by the damage stage (ADR-046)."""
    from app.llm.gateway import LLMHeld

    gateway = app.state.llm_gateway
    raw = image_blur.reencoded(photo(CLAIM, "photo_1.jpg"))
    messages = [{"role": "user", "content": "Classify the damage in the photo."}]
    for purpose in ("damage", "extraction"):
        with pytest.raises(LLMHeld) as held:
            gateway.complete(purpose=purpose, messages=messages, images=[raw])
        assert held.value.reason == "image_not_redacted"
    assert fake_llm.calls == []


@pytest.mark.req("LEAK-IMAGE-BLUR")
def test_the_miss_rate_entry_runs_on_the_fixtures_with_no_miss() -> None:
    """The evaluation entry (harness/image_blur.py) with the application's redactor: on
    every fixture photo the plate is blurred or the photo is held; none goes out sharp."""
    report = image_blur.miss_rate(image_blur.fixture_cases(), image_blur._app_redactor())

    assert report.photos == len(image_blur.fixture_cases())
    assert report.missed_boxes == 0, report.missed
    assert report.metadata_left == 0
    assert report.sent > 0, "an evaluation where every photo is held measures nothing"
