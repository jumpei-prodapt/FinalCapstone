"""The redactor, the default detectors and the gateway's image checks (ADR-046, ADR-047,
ADR-055 to ADR-057), beyond LEAK-IMAGE-BLUR.

Malformed detector answers hold as failures, the photo is upright and stripped before any
detector sees it, nothing of the original file travels on (Exif, ICC, comment, XMP), large
photos are scaled down after blurring, and only the redactor's type reaches a transport.
"""

from __future__ import annotations

import io
import math
from typing import Any

import pytest
from PIL import Image, ImageEnhance

from app.imaging import RedactedImage, RedactionHeld, detectors, redact
from app.imaging.detectors import FaceDetector, PlateDetector
from app.imaging.redaction import MAX_SIDE_SENT, _merged, _overlap
from app.llm.gateway import LLMGateway, LLMHeld, _with_images
from app.llm.tripwire import Tripwire
from harness import image_blur
from tests.support.images import FACE_BOX, ScriptedDetector, photo, plate_box
from tests.support.llm import FakeEmbedder, FakeLLM

CLAIM = "CL-30418"
PLATE = plate_box(CLAIM, "photo_1.jpg")
MESSAGES = [{"role": "user", "content": "Classify the damage in the photo."}]


def _photo_1() -> bytes:
    return photo(CLAIM, "photo_1.jpg")


def _held(image: bytes, plate: Any, face: Any | None = None) -> str:
    with pytest.raises(RedactionHeld) as held:
        redact(image, plate_detector=plate, face_detector=face or ScriptedDetector())
    assert str(held.value) == held.value.reason
    return held.value.reason


class _Answer:
    """A detector that answers whatever it is given, to test the contract checks."""

    def __init__(self, answer: object) -> None:
        self.answer = answer

    def detect(self, image: bytes) -> Any:
        return self.answer


@pytest.mark.parametrize(
    "answer",
    [
        None,
        "ok",
        {"status": "maybe", "boxes": []},
        {"status": "ok"},
        {"status": "ok", "boxes": "441,305,511,356"},
        {"status": "ok", "boxes": [[441, 305, 511, 356]]},
        {"status": "ok", "boxes": [{"box": [441, 305, 511]}]},
        {"status": "ok", "boxes": [{"box": [True, 305, 511, 356]}]},
        {"status": "ok", "boxes": [{"box": ["441", 305, 511, 356]}]},
        {"status": "ok", "boxes": [{"box": [math.nan, 305, 511, 356]}]},
        {"status": "ok", "boxes": [{"box": [511, 305, 441, 356]}]},
        # Review F02: reversed or empty corners are not rounded into a valid box, and a
        # coordinate no photo has does not crash the redactor.
        {"status": "ok", "boxes": [{"box": [0.4, 0.4, 0.2, 0.2]}]},
        {"status": "ok", "boxes": [{"box": [100.5, 100.5, 100.5, 120]}]},
        {"status": "ok", "boxes": [{"box": [10**400, 305, 10**401, 356]}]},
        {"status": "ok", "boxes": [{"box": [-math.inf, 305, 511, 356]}]},
        {"status": "ok", "boxes": [{"box": [441, 305, 1e7, 356]}]},
        {"status": "ok", "boxes": [{"box": [900, 900, 950, 950]}]},
        {"status": "ok", "boxes": [{"box": list(PLATE)}] * 65},
    ],
)
def test_a_malformed_detector_answer_holds_as_a_failure(answer: object) -> None:
    assert _held(_photo_1(), _Answer(answer)) == "image_detector_failed"


def test_a_box_partly_outside_the_image_is_clipped_and_blurred() -> None:
    x0, y0, x1, y1 = PLATE
    plate = ScriptedDetector(boxes=[(x0, y0, 10_000, y1)])
    sent = redact(_photo_1(), plate_detector=plate, face_detector=ScriptedDetector()).jpeg
    assert image_blur.is_blurred(_photo_1(), sent, PLATE)


@pytest.mark.parametrize("data", [b"", b"not an image", b"%PDF-1.7\n", b"\xff\xd8\xff\xe0broken"])
def test_an_unreadable_photo_holds_without_asking_a_detector(data: bytes) -> None:
    plate = ScriptedDetector(boxes=[PLATE])
    assert _held(data, plate) == "image_unreadable"
    assert plate.seen == []


def test_a_format_other_than_jpeg_or_png_is_unreadable() -> None:
    out = io.BytesIO()
    Image.new("RGB", (200, 200), (120, 30, 30)).save(out, "GIF")
    assert _held(out.getvalue(), ScriptedDetector(boxes=[(10, 10, 60, 40)])) == "image_unreadable"


def test_detectors_see_the_photo_upright_and_without_metadata() -> None:
    """A photo stored on its side with an orientation tag (6: rotate 90 clockwise) is shown
    upright, so the boxes are in the coordinates the redactor blurs."""
    upright = Image.open(io.BytesIO(_photo_1())).convert("RGB")
    sideways = upright.rotate(90, expand=True)  # what the camera stored
    exif = Image.Exif()
    exif[0x0112] = 6
    exif[0x010F] = "SyntheticCam"
    stored = io.BytesIO()
    sideways.save(stored, "JPEG", quality=95, exif=exif, comment=b"kept?")
    plate = ScriptedDetector(boxes=[PLATE])
    face = ScriptedDetector()

    sent = redact(stored.getvalue(), plate_detector=plate, face_detector=face).jpeg

    [shown] = plate.seen
    assert face.seen == [shown], "both detectors see the same image"
    with Image.open(io.BytesIO(shown)) as seen:
        assert seen.size == upright.size
        assert seen.format == "PNG"
        assert len(seen.getexif()) == 0 and "comment" not in seen.info
    assert image_blur.metadata_found(sent) == []
    assert b"kept?" not in sent


def test_icc_profile_and_comment_of_the_original_are_not_copied() -> None:
    original = Image.open(io.BytesIO(_photo_1())).convert("RGB")
    out = io.BytesIO()
    original.save(out, "JPEG", icc_profile=b"\x00" * 128 + b"FAKEICC", comment=b"Owner note")
    sent = redact(
        out.getvalue(), plate_detector=ScriptedDetector(boxes=[PLATE]), face_detector=None
    ).jpeg
    with Image.open(io.BytesIO(sent)) as check:
        assert "icc_profile" not in check.info and "comment" not in check.info
    assert b"FAKEICC" not in sent and b"Owner note" not in sent


def test_a_large_photo_is_scaled_down_after_blurring() -> None:
    big = Image.open(io.BytesIO(_photo_1())).convert("RGB").resize((4096, 4096))
    out = io.BytesIO()
    big.save(out, "JPEG", quality=90)
    x0, y0, x1, y1 = (round(v * 6.4) for v in PLATE)
    plate = ScriptedDetector(boxes=[(x0, y0, x1, y1)])

    sent = redact(out.getvalue(), plate_detector=plate, face_detector=ScriptedDetector()).jpeg

    with Image.open(io.BytesIO(sent)) as check:
        assert max(check.size) == MAX_SIDE_SENT
    assert image_blur.is_blurred(_photo_1(), sent, PLATE)


def test_the_blur_grows_with_the_box() -> None:
    """A box as large as the biggest fixture plate, blurred where the measure looks."""
    original = photo(CLAIM, "photo_2.jpg")
    big = (40, 60, 360, 300)
    sent = redact(
        original,
        plate_detector=ScriptedDetector(boxes=[big]),
        face_detector=ScriptedDetector(boxes=[FACE_BOX]),
    ).jpeg
    assert image_blur.is_blurred(original, sent, big)
    assert image_blur.is_blurred(original, sent, FACE_BOX)


def test_a_redacted_image_is_made_only_by_the_redactor_and_cannot_be_changed() -> None:
    with pytest.raises(TypeError):
        RedactedImage(b"\xff\xd8")
    image = redact(_photo_1(), plate_detector=ScriptedDetector(boxes=[PLATE]), face_detector=None)
    with pytest.raises(AttributeError):
        image._jpeg = b"raw"  # type: ignore[misc]
    assert repr(image).startswith("RedactedImage(") and "\\x" not in repr(image)


def test_a_held_reason_is_a_known_code() -> None:
    with pytest.raises(ValueError):
        RedactionHeld("plate TN 09 CA 4321")  # type: ignore[arg-type]


# --- the default detectors (ADR-056) ---


def test_the_default_detectors_cannot_judge_a_tiny_or_flat_photo() -> None:
    for size, colour in (((40, 40), (90, 90, 90)), ((400, 300), (0, 0, 0))):
        out = io.BytesIO()
        Image.new("RGB", size, colour).save(out, "PNG")
        assert PlateDetector().detect(out.getvalue()) == {"status": "uncertain", "boxes": []}
        assert FaceDetector().detect(out.getvalue()) == {"status": "uncertain", "boxes": []}
    plate = PlateDetector()
    flat = io.BytesIO()
    Image.new("RGB", (400, 300), (0, 0, 0)).save(flat, "JPEG")
    assert _held(flat.getvalue(), plate, FaceDetector()) == "image_detection_uncertain"


def test_the_default_plate_detector_boxes_lie_on_the_plate() -> None:
    answer = PlateDetector().detect(_photo_1())
    assert answer["status"] == "ok" and answer["boxes"]
    x0, y0, x1, y1 = PLATE
    for item in answer["boxes"]:
        bx0, by0, bx1, by1 = item["box"]
        assert bx0 < x1 and x0 < bx1 and by0 < y1 and y0 < by1, "no box away from the plate"
        assert 0 <= item["confidence"] <= 1


@pytest.mark.parametrize("case", image_blur.fixture_cases(), ids=lambda c: c.name)
def test_the_default_plate_detector_reports_each_fixture_plate_once(case: Any) -> None:
    """Finds of the same plate at several levels are one box (review agy 3-3), so a photo
    with signs does not run into MAX_BOXES and hold for nothing."""
    answer = PlateDetector().detect(case.image)
    assert answer["status"] == "ok"
    assert len(answer["boxes"]) == 1


# Review F01: brightness and contrast the detector was not tuned on. Before the rework, a
# darker or brighter photo could lose its plate while another region passed as one, and
# the photo was sent with a sharp plate (2 of 69 sent at brightness 0.5 to 1.3).
_LIGHTING = {"darker_0.5": 0.5, "darker_0.6": 0.6, "brighter_1.2": 1.2, "brighter_1.4": 1.4}


def _relit(case: Any, factor: float) -> bytes:
    with Image.open(io.BytesIO(case.image)) as opened:
        relit = ImageEnhance.Brightness(opened.convert("RGB")).enhance(factor)
    out = io.BytesIO()
    relit.save(out, "JPEG", quality=90)
    return out.getvalue()


@pytest.mark.parametrize("lighting", sorted(_LIGHTING))
def test_a_relit_photo_is_never_sent_with_a_sharp_plate(lighting: str) -> None:
    sent = 0
    for case in image_blur.fixture_cases():
        image = _relit(case, _LIGHTING[lighting])
        try:
            redacted = redact(
                image, plate_detector=PlateDetector(), face_detector=ScriptedDetector()
            )
        except RedactionHeld:
            continue
        sent += 1
        assert image_blur.is_blurred(image, redacted.jpeg, case.boxes[0]), case.name
    assert sent > 0, "every photo held: the check would prove nothing"


def test_a_candidate_found_at_one_level_only_makes_the_plate_detector_uncertain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ADR-056 as amended (F01): a borderline region is not taken as the plate."""
    stable = [((441, 305, 511, 356), level, 0.9) for level in (150, 160, 170)]
    monkeypatch.setattr(detectors, "_plate_finds", lambda cv2, grey: stable)
    assert PlateDetector().detect(_photo_1())["status"] == "ok"
    lone = [((40, 40, 100, 70), 200, 0.85)]
    monkeypatch.setattr(detectors, "_plate_finds", lambda cv2, grey: stable + lone)
    answer = PlateDetector().detect(_photo_1())
    assert answer["status"] == "uncertain"


def test_finds_of_the_same_region_join_whatever_their_order() -> None:
    finds = [
        ((10, 10, 50, 30), 100, 0.8),
        ((200, 200, 260, 230), 100, 0.9),
        ((12, 11, 49, 29), 110, 0.95),
        ((20, 12, 30, 20), 120, 0.81),  # a fragment inside the first plate
    ]
    for ordering in (finds, list(reversed(finds))):
        joined = sorted(detectors._candidates(ordering))
        assert [(box, sorted(levels)) for box, levels, _ in joined] == [
            ((10, 10, 50, 30), [100, 110, 120]),
            ((200, 200, 260, 230), [100]),
        ]


def test_a_transparent_layer_is_flattened_not_dropped() -> None:
    """Review F07: pixels a transparent layer hides are not what is detected and sent."""
    hidden = Image.new("RGBA", (320, 240), (0, 0, 0, 0))  # black, fully transparent
    out = io.BytesIO()
    hidden.save(out, "PNG")
    seen: list[bytes] = []

    class Recording(ScriptedDetector):
        def detect(self, image: bytes) -> dict[str, Any]:
            seen.append(image)
            return super().detect(image)

    plate = Recording(boxes=[(10, 10, 60, 40)])
    redacted = redact(out.getvalue(), plate_detector=plate, face_detector=ScriptedDetector())
    for data in (seen[0], redacted.jpeg):
        with Image.open(io.BytesIO(data)) as shown:
            assert shown.convert("RGB").getpixel((300, 220)) == (255, 255, 255)


def test_overlapping_blur_boxes_end_up_disjoint() -> None:
    """Merging may join boxes into one that overlaps a box merged earlier; the result is
    merged again until no two overlap (review agy 4-1)."""
    boxes = [((0, 0, 10, 10), 6.0), ((30, 0, 40, 10), 7.0), ((8, 0, 32, 5), 9.0)]
    merged = _merged(boxes)
    assert merged == [((0, 0, 40, 10), 9.0)]
    spread = [((0, 0, 10, 10), 6.0), ((50, 50, 60, 60), 6.0), ((5, 5, 55, 55), 8.0)]
    result = _merged(spread)
    assert len(result) == 1
    assert all(not _overlap(a[0], b[0]) for i, a in enumerate(result) for b in result[i + 1 :])


def test_the_default_face_detector_answers_the_contract() -> None:
    answer = FaceDetector().detect(_photo_1())
    assert answer["status"] == "ok"
    for item in answer["boxes"]:
        assert len(item["box"]) == 4 and item["box"][0] < item["box"][2]


# --- the gateway (ADR-046) ---


class _State:
    def __init__(self) -> None:
        self.llm_transport = FakeLLM()
        self.embedder = FakeEmbedder()


def _gateway() -> tuple[LLMGateway, FakeLLM]:
    state = _State()
    return LLMGateway(state, Tripwire.from_environment()), state.llm_transport


def _redacted() -> RedactedImage:
    return redact(_photo_1(), plate_detector=ScriptedDetector(boxes=[PLATE]), face_detector=None)


@pytest.mark.parametrize(
    "images",
    [
        b"\xff\xd8raw",
        [b"\xff\xd8raw"],
        [bytearray(b"\xff\xd8raw")],
        ["photo_1.jpg"],
        "photo_1.jpg",
        {"a": 1},
    ],
)
def test_the_gateway_refuses_anything_but_redacted_images(images: object) -> None:
    gateway, fake = _gateway()
    with pytest.raises(LLMHeld) as held:
        gateway.complete(purpose="damage", messages=MESSAGES, images=images)  # type: ignore[arg-type]
    assert held.value.reason == "image_not_redacted"
    assert fake.calls == []


def test_the_gateway_refuses_a_list_subclass_of_redacted_images() -> None:
    """Review F03: only an exact list or tuple, copied once, so what is checked is what
    is sent."""

    class Sneaky(list[Any]):
        pass

    gateway, fake = _gateway()
    with pytest.raises(LLMHeld) as held:
        gateway.complete(purpose="damage", messages=MESSAGES, images=Sneaky([_redacted()]))  # type: ignore[arg-type]
    assert held.value.reason == "image_not_redacted"
    assert fake.calls == []


def test_images_without_a_user_message_are_a_blocked_prompt() -> None:
    """Review agy 1-2: nothing to attach the images to is a malformed prompt."""
    gateway, fake = _gateway()
    system_only = [{"role": "system", "content": "Assess the damage."}]
    with pytest.raises(LLMHeld) as held:
        gateway.complete(purpose="damage", messages=system_only, images=[_redacted()])
    assert held.value.reason == "llm_prompt_blocked"
    assert fake.calls == []


def test_the_gateway_refuses_images_on_other_stages_and_too_many() -> None:
    gateway, fake = _gateway()
    image = _redacted()
    for purpose in ("extraction", "coverage", "summary", "copilot"):
        with pytest.raises(LLMHeld) as held:
            gateway.complete(purpose=purpose, messages=MESSAGES, images=[image])
        assert held.value.reason == "image_not_redacted"
    with pytest.raises(LLMHeld) as held:
        gateway.complete(purpose="damage", messages=MESSAGES, images=[image] * 11)
    assert held.value.reason == "image_not_redacted"
    assert fake.calls == []


def test_the_gateway_sends_the_redacted_jpeg_and_text_calls_pass_no_images() -> None:
    gateway, fake = _gateway()
    image = _redacted()
    gateway.complete(purpose="damage", messages=MESSAGES, images=(image,))
    gateway.complete(purpose="damage", messages=MESSAGES, images=[])
    assert fake.calls[0].images == [image.jpeg]
    assert fake.calls[1].images == []

    seen: list[dict[str, Any]] = []

    class OldTransport:
        """A transport from before ADR-046: no images keyword at all."""

        def complete(self, **kwargs: Any) -> str:
            seen.append(kwargs)
            return "{}"

    state = _State()
    state.llm_transport = OldTransport()  # type: ignore[assignment]
    LLMGateway(state, Tripwire.from_environment()).complete(purpose="extraction", messages=MESSAGES)
    assert "images" not in seen[0]


def test_the_openai_form_puts_images_after_the_text_of_the_last_user_message() -> None:
    messages = [
        {"role": "system", "content": "rules"},
        {"role": "user", "content": "Assess the damage."},
    ]
    sent = _with_images(messages, [b"\xff\xd8one", b"\xff\xd8two"])
    assert sent[0] == messages[0]
    parts = sent[1]["content"]
    assert parts[0] == {"type": "text", "text": "Assess the damage."}
    assert [p["type"] for p in parts[1:]] == ["image_url", "image_url"]
    assert parts[1]["image_url"]["url"].startswith("data:image/jpeg;base64,/9")
    assert messages[1]["content"] == "Assess the damage.", "the caller's messages are unchanged"
