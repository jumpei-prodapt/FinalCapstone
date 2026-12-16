"""The plate release rule of ADR-137 (W174): a photo leaves only when a plate is vouched for.

W174 measured the leak: the shape detector of ADR-056 took a sticker or a sign for the
plate, missed the real one, and the photo was released with the plate sharp. The default
plate detector is now `VouchedPlateDetector`: the shape detector plus two trained plate
detectors (LPD-YuNet, YOLOv9-t). Every candidate is blurred; the photo is released only
when a model is confident of a plate (VOUCH_MIN) or a model agrees with a shape box
(AGREE_MIN); candidates nobody vouches for hold the photo as uncertain.

The rule is tested with scripted parts (exact scores), and the whole detector on drawn
photos: the plate text drawn is the plate canary of eval/canaries.json (never printed).
"""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from app.imaging import RedactionHeld, plate_models, redact
from app.imaging.detectors import (
    AGREE_MIN,
    LPD_BLUR_MIN,
    VOUCH_MIN,
    YOLO_BLUR_MIN,
    PlateDetector,
    VouchedPlateDetector,
    default_plate_detector,
)
from harness import image_blur
from tests.support.images import ScriptedDetector, photo, photos_of, plate_box

CANARIES = Path(__file__).resolve().parents[2] / "eval" / "canaries.json"
FIXTURE_CLAIMS = ("CL-30418", "CL-30431", "CL-30502", "CL-30611", "CL-30612", "CL-30613",
                  "CL-30701", "CL-30702")  # fmt: skip
STICKER = (200, 60, 300, 120)  # where a scripted shape detector "finds" a sticker
PLATE = (60, 470, 280, 519)  # where a scripted model finds the real plate


def _models(
    scores: list[tuple[tuple[float, float, float, float], float]],
) -> Callable[[Any], list[Any]]:
    def answer(rgb: Any) -> list[Any]:
        assert rgb.ndim == 3 and rgb.shape[2] == 3, "a model gets the photo as RGB pixels"
        return [(*box, score) for box, score in scores]

    return answer


def _detector(
    shape: list[tuple[int, int, int, int]] | None = None,
    lpd: list[tuple[tuple[float, float, float, float], float]] | None = None,
    yolo: list[tuple[tuple[float, float, float, float], float]] | None = None,
    shape_status: str = "ok",
) -> VouchedPlateDetector:
    """The rule of ADR-137 alone. The scripted models answer the same boxes for any image
    they get, tiles included, so ADR-155's small-plate pass is tested apart
    (tests/unit/test_small_plate_pass.py)."""
    return VouchedPlateDetector(
        shape=ScriptedDetector(boxes=list(shape or []), status=shape_status),
        lpd=_models(lpd or []),
        yolo=_models(yolo or []),
        small_plates=False,
    )


def _photo() -> bytes:
    return photo("CL-30418", "photo_1.jpg")  # 640 x 640


def _outcome(image: bytes, detector: Any, box: tuple[int, int, int, int]) -> str:
    try:
        sent = redact(image, plate_detector=detector, face_detector=ScriptedDetector()).jpeg
    except RedactionHeld as held:
        return f"held:{held.reason}"
    return "sent_blurred" if image_blur.is_blurred(image, sent, box) else "sent_sharp"


# --- the rule, with scripted parts ---


def test_a_stray_shape_box_alone_no_longer_releases_the_photo() -> None:
    """W174's leak: the shape detector boxes a sticker, the plate is missed. The shape
    detector alone releases the photo; the default detector holds it."""
    alone = ScriptedDetector(boxes=[STICKER])
    assert redact(_photo(), plate_detector=alone, face_detector=ScriptedDetector())

    answer = _detector(shape=[STICKER]).detect(_photo())

    assert answer["status"] == "uncertain"
    assert [b["box"] for b in answer["boxes"]] == [list(STICKER)], "the sticker is still blurred"
    with pytest.raises(RedactionHeld) as held:
        redact(
            _photo(), plate_detector=_detector(shape=[STICKER]), face_detector=ScriptedDetector()
        )
    assert held.value.reason == "image_detection_uncertain"


def test_a_model_that_misses_the_plate_does_not_vouch_for_a_sticker_below_agreement() -> None:
    weak = (tuple(float(v) for v in STICKER), AGREE_MIN - 0.01)
    assert _detector(shape=[STICKER], lpd=[weak]).detect(_photo())["status"] == "uncertain"


def test_a_shape_box_a_model_agrees_with_is_vouched_for() -> None:
    agree = (tuple(float(v) for v in STICKER), AGREE_MIN)
    for parts in ({"lpd": [agree]}, {"yolo": [agree]}):
        answer = _detector(shape=[STICKER], **parts).detect(_photo())
        assert answer["status"] == "ok"


@pytest.mark.parametrize("which", ["lpd", "yolo"])
def test_a_confident_model_vouches_on_its_own_and_its_box_is_blurred(which: str) -> None:
    detector = _detector(**{which: [(tuple(float(v) for v in PLATE), VOUCH_MIN)]})
    answer = detector.detect(_photo())
    assert answer["status"] == "ok"
    assert [b["box"] for b in answer["boxes"]] == [list(PLATE)]
    assert _outcome(_photo(), detector, PLATE) == "sent_blurred"


@pytest.mark.parametrize("which", ["lpd", "yolo"])
def test_a_model_below_the_vouch_score_alone_holds_the_photo(which: str) -> None:
    detector = _detector(**{which: [(tuple(float(v) for v in PLATE), VOUCH_MIN - 0.01)]})
    assert detector.detect(_photo())["status"] == "uncertain"
    assert _outcome(_photo(), detector, PLATE) == "held:image_detection_uncertain"


def test_every_candidate_is_blurred_from_its_models_blur_score() -> None:
    lpd = [
        ((10.0, 10.0, 60.0, 30.0), LPD_BLUR_MIN),
        ((100.0, 10.0, 150.0, 30.0), LPD_BLUR_MIN - 0.01),
    ]
    yolo = [
        ((10.0, 200.0, 60.0, 220.0), YOLO_BLUR_MIN),
        ((100.0, 200.0, 150.0, 220.0), YOLO_BLUR_MIN - 0.01),
    ]
    answer = _detector(
        shape=[STICKER], lpd=lpd, yolo=yolo + [((60.0, 470.0, 280.0, 519.0), 0.9)]
    ).detect(_photo())
    boxes = sorted(tuple(b["box"]) for b in answer["boxes"])
    assert boxes == sorted([STICKER, (10, 10, 60, 30), (10, 200, 60, 220), PLATE])


def test_a_model_box_without_a_plates_geometry_neither_blurs_nor_vouches() -> None:
    huge = ((0.0, 0.0, 400.0, 400.0), 0.99)  # 39% of the photo
    sliver = ((10.0, 10.0, 400.0, 20.0), 0.99)  # 39 to 1
    tall = ((10.0, 10.0, 20.0, 100.0), 0.99)  # 1 to 9
    answer = _detector(shape=[STICKER], yolo=[huge, sliver, tall]).detect(_photo())
    assert answer["status"] == "uncertain"
    assert [b["box"] for b in answer["boxes"]] == [list(STICKER)]


def test_a_box_partly_outside_the_photo_is_clipped() -> None:
    answer = _detector(yolo=[((-20.0, 600.0, 100.0, 660.0), 0.9)]).detect(_photo())
    assert [b["box"] for b in answer["boxes"]] == [[0, 600, 100, 640]]


def test_the_shape_detector_unsure_holds_whatever_the_models_say() -> None:
    detector = _detector(
        shape=[STICKER], yolo=[(tuple(float(v) for v in PLATE), 0.99)], shape_status="uncertain"
    )
    assert detector.detect(_photo())["status"] == "uncertain"


def test_no_candidate_at_all_holds_as_plate_not_found() -> None:
    assert _detector().detect(_photo()) == {"status": "ok", "boxes": []}
    assert _outcome(_photo(), _detector(), PLATE) == "held:image_plate_not_found"


def test_a_model_that_fails_holds_the_photo_as_a_detector_failure() -> None:
    def broken(rgb: Any) -> list[Any]:
        raise plate_models.ModelUnavailable("plate_model_output")

    detector = VouchedPlateDetector(
        shape=ScriptedDetector(boxes=[STICKER]), lpd=broken, yolo=_models([])
    )
    assert _outcome(_photo(), detector, PLATE) == "held:image_detector_failed"


def test_a_model_file_that_is_not_the_pinned_one_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(plate_models, "YOLO_SHA256", "0" * 64)
    plate_models._yolo_session.cache_clear()
    try:
        with pytest.raises(plate_models.ModelUnavailable, match="plate_model_checksum"):
            plate_models.yolo_plates(np.zeros((64, 64, 3), dtype=np.uint8))
        held = _outcome(_photo(), VouchedPlateDetector(), plate_box("CL-30418", "photo_1.jpg"))
        assert held == "held:image_detector_failed"
    finally:
        plate_models._yolo_session.cache_clear()


def test_a_missing_model_file_is_refused(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(plate_models, "MODELS", tmp_path)
    plate_models._lpd_net.cache_clear()
    try:
        with pytest.raises(plate_models.ModelUnavailable, match="plate_model_missing"):
            plate_models.lpd_yunet(np.zeros((64, 64, 3), dtype=np.uint8))
    finally:
        plate_models._lpd_net.cache_clear()


# --- the whole detector, on real pixels ---


def test_the_default_plate_detector_is_the_vouched_one() -> None:
    assert isinstance(default_plate_detector(), VouchedPlateDetector)


@pytest.mark.parametrize("claim", FIXTURE_CLAIMS)
def test_every_fixture_photo_is_still_released_with_its_plate_blurred(claim: str) -> None:
    """The demo flows release these photos today; the new rule must not hold them."""
    for name in photos_of(claim):
        image = photo(claim, name)
        outcome = _outcome(image, default_plate_detector(), plate_box(claim, name))
        assert outcome == "sent_blurred", f"{claim}/{name}: {outcome}"


@pytest.mark.parametrize("model", [plate_models.lpd_yunet, plate_models.yolo_plates])
def test_each_model_answers_in_the_pixels_of_the_photo(model: Callable[[Any], list[Any]]) -> None:
    """Boxes are mapped back from the model's scaled (and, for YOLO, letterboxed) input."""
    with Image.open(io.BytesIO(photo("CL-30418", "photo_3.jpg"))) as opened:
        wide = opened.convert("RGB").resize((960, 640))  # not square, so the letterbox matters
    truth = plate_box("CL-30418", "photo_3.jpg")
    truth = (truth[0] * 1.5, truth[1], truth[2] * 1.5, truth[3])
    best = max(model(np.asarray(wide)), key=lambda d: d[4])
    across = max(0.0, min(best[2], truth[2]) - max(best[0], truth[0]))
    down = max(0.0, min(best[3], truth[3]) - max(best[1], truth[1]))
    union = (best[2] - best[0]) * (best[3] - best[1]) + (truth[2] - truth[0]) * (
        truth[3] - truth[1]
    )
    assert across * down / (union - across * down) > 0.5


def _drawn(cover_fixture_plate: bool) -> tuple[bytes, tuple[int, int, int, int]]:
    """A fixture photo with a long one-row plate drawn low on the left (aspect 4.5, outside
    the shape detector's 1.2 to 2.6) and a white service sticker with dark text top left.
    With the fixture's own plate painted out, the sticker is the only thing the shape
    detector finds: W174's stray box."""
    claim = "CL-30612" if cover_fixture_plate else "CL-30418"
    plate_text = next(
        c["value"]
        for c in json.loads(CANARIES.read_text("utf-8"))["canaries"]
        if c["data_class"] == "vehicle.plate"
    )
    image = Image.open(io.BytesIO(photo(claim, "photo_1.jpg"))).convert("RGB")
    draw = ImageDraw.Draw(image)
    if cover_fixture_plate:
        x0, y0, x1, y1 = plate_box(claim, "photo_1.jpg")
        draw.rectangle(
            (x0 - 12, y0 - 12, x1 + 12, y1 + 12), fill=image.getpixel((max(0, x0 - 15), y0))
        )
    x, y, width = 60, 470, 220
    height = round(width / 4.5)
    draw.rectangle(
        (x, y, x + width, y + height), fill=(245, 245, 240), outline=(20, 20, 20), width=2
    )
    font = ImageFont.load_default(size=round(height * 0.7))
    draw.text(
        (x + width / 2, y + height / 2), plate_text, fill=(15, 15, 15), font=font, anchor="mm"
    )
    sx, sy, sw, sh = 80, 80, 100, 60
    draw.rectangle((sx, sy, sx + sw, sy + sh), fill=(250, 250, 250))
    small = ImageFont.load_default(size=round(sh * 0.22))
    for i, line in enumerate(("SERVICE", "DUE 2027", "AT 45000")):
        draw.text(
            (sx + sw / 2, sy + sh * (0.25 + 0.27 * i)),
            line,
            fill=(20, 20, 20),
            font=small,
            anchor="mm",
        )
    out = io.BytesIO()
    image.save(out, "JPEG", quality=92)
    return out.getvalue(), (x, y, x + width, y + height)


def test_a_sticker_found_and_a_plate_missed_is_held_not_sent_sharp() -> None:
    """The stray-box case on real pixels: the old default (shape detector alone) sends the
    drawn plate sharp; the new default holds the photo."""
    image, plate = _drawn(cover_fixture_plate=True)
    shape_boxes = [b["box"] for b in PlateDetector().detect(image)["boxes"]]
    assert shape_boxes and not any(b[1] >= plate[1] - 20 for b in shape_boxes), "only the sticker"

    assert _outcome(image, PlateDetector(), plate) == "sent_sharp"
    assert _outcome(image, default_plate_detector(), plate) == "held:image_detection_uncertain"


def test_a_second_plate_the_shape_detector_misses_is_blurred_by_the_models() -> None:
    image, plate = _drawn(cover_fixture_plate=False)

    assert _outcome(image, PlateDetector(), plate) == "sent_sharp"
    assert _outcome(image, default_plate_detector(), plate) == "sent_blurred"
