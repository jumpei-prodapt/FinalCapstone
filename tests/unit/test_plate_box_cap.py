"""The size cap of ADR-160 (option B with the owner's conditions): a plate-model box larger
than MODEL_BOX_MAX_AREA_SHARE of the photo that the model is unsure of is neither blurred
nor counted, so it no longer hides the damage on close-ups (W287).

The owner's conditions, tested here:

- (a) a box at VOUCH_MIN or more is never dropped for its size while something else
  releases the photo: up to SURE_BOX_MAX_AREA_SHARE it stays blurred and vouching, above
  that the photo is held. A large plate the model is sure of, next to a small confident box
  elsewhere, is never sent sharp;
- (b) a photo whose only candidates the cap dropped is "uncertain", not "no plate", so
  ADR-118's `--accept-no-plate` evaluation does not send it.

Scripted models give exact scores; the photos are fixture photos with a large plate drawn
on them, whose text is the plate canary of eval/canaries.json (never printed).
"""

from __future__ import annotations

import io
import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from PIL import Image, ImageDraw, ImageFont

from app.imaging import RedactionHeld, redact
from app.imaging.detectors import (
    LPD_BLUR_MIN,
    MODEL_BOX_MAX_AREA_SHARE,
    SURE_BOX_MAX_AREA_SHARE,
    VOUCH_MIN,
    YOLO_BLUR_MIN,
    VouchedPlateDetector,
)
from harness import image_blur
from scripts import eval_damage_public as ev
from tests.support.images import ScriptedDetector, photo, plate_box

CANARIES = Path(__file__).resolve().parents[2] / "eval" / "canaries.json"
SIDE = 640  # the fixture photos are 640 x 640
BADGE = (40.0, 40.0, 100.0, 70.0)  # a small box a model is sure of, away from the plate
FLOOR = {"lpd": LPD_BLUR_MIN, "yolo": YOLO_BLUR_MIN}

Box = tuple[float, float, float, float]


def _box(share: float, aspect: float = 2.0, x0: float = 120.0, y0: float = 260.0) -> Box:
    """A box of `share` of the photo's area, `aspect` times as wide as high."""
    height = (share * SIDE * SIDE / aspect) ** 0.5
    return (x0, y0, x0 + aspect * height, y0 + height)


def _models(found: list[tuple[Box, float]]) -> Callable[[Any], list[Any]]:
    def answer(rgb: Any) -> list[Any]:
        return [(*box, score) for box, score in found]

    return answer


def _detector(**found: list[tuple[Box, float]]) -> VouchedPlateDetector:
    """The release rule with scripted models; no shape box, no small-plate pass."""
    return VouchedPlateDetector(
        shape=ScriptedDetector(),
        lpd=_models(found.get("lpd", [])),
        yolo=_models(found.get("yolo", [])),
        small_plates=False,
    )


def _drawn(plate: Box) -> bytes:
    """CL-30612's photo with its own plate painted out and a large plate drawn at `plate`."""
    plate_text = next(
        c["value"]
        for c in json.loads(CANARIES.read_text("utf-8"))["canaries"]
        if c["data_class"] == "vehicle.plate"
    )
    image = Image.open(io.BytesIO(photo("CL-30612", "photo_1.jpg"))).convert("RGB")
    draw = ImageDraw.Draw(image)
    x0, y0, x1, y1 = plate_box("CL-30612", "photo_1.jpg")
    draw.rectangle((x0 - 12, y0 - 12, x1 + 12, y1 + 12), fill=image.getpixel((max(0, x0 - 15), y0)))
    px0, py0, px1, py1 = (round(v) for v in plate)
    draw.rectangle((px0, py0, px1, py1), fill=(245, 245, 240), outline=(20, 20, 20), width=3)
    font = ImageFont.load_default(size=round((py1 - py0) * 0.45))
    draw.text(
        ((px0 + px1) / 2, (py0 + py1) / 2), plate_text, fill=(15, 15, 15), font=font, anchor="mm"
    )
    out = io.BytesIO()
    image.save(out, "JPEG", quality=92)
    return out.getvalue()


def _outcome(image: bytes, detector: Any, box: Box) -> str:
    whole = tuple(round(v) for v in box)
    try:
        sent = redact(image, plate_detector=detector, face_detector=ScriptedDetector()).jpeg
    except RedactionHeld as held:
        return f"held:{held.reason}"
    return "sent_blurred" if image_blur.is_blurred(image, sent, whole) else "sent_sharp"  # type: ignore[arg-type]


def _photo() -> bytes:
    return photo("CL-30418", "photo_1.jpg")


# --- the cap ---


def test_the_cap_is_below_the_old_one_and_a_sure_box_keeps_the_old_one() -> None:
    assert MODEL_BOX_MAX_AREA_SHARE == 0.059
    assert SURE_BOX_MAX_AREA_SHARE == 0.25


@pytest.mark.parametrize("which", ["lpd", "yolo"])
def test_an_unsure_box_above_the_cap_is_neither_blurred_nor_counted(which: str) -> None:
    large = (_box(0.10), VOUCH_MIN - 0.01)
    answer = _detector(**{which: [large, (BADGE, VOUCH_MIN)]}).detect(_photo())

    assert answer["status"] == "ok", "the badge vouches"
    assert [b["box"] for b in answer["boxes"]] == [[40, 40, 100, 70]], "the large box is gone"


@pytest.mark.parametrize("which", ["lpd", "yolo"])
def test_an_unsure_box_at_the_cap_is_still_blurred(which: str) -> None:
    at_cap = (_box(MODEL_BOX_MAX_AREA_SHARE * 0.99), FLOOR[which])
    answer = _detector(**{which: [at_cap, (BADGE, VOUCH_MIN)]}).detect(_photo())

    assert len(answer["boxes"]) == 2


# --- (a) a box the model is sure of is never dropped while the photo is released ---


@pytest.mark.parametrize("which", ["lpd", "yolo"])
@pytest.mark.parametrize("share", [0.10, 0.20])
def test_a_large_sure_plate_beside_a_small_sure_box_is_sent_blurred(
    which: str, share: float
) -> None:
    plate = _box(share)
    image = _drawn(plate)
    detector = _detector(**{which: [(plate, VOUCH_MIN), (BADGE, VOUCH_MIN)]})

    assert _outcome(image, detector, plate) == "sent_blurred"


@pytest.mark.parametrize("which", ["lpd", "yolo"])
def test_a_sure_plate_larger_than_the_old_cap_holds_the_photo(which: str) -> None:
    plate = _box(0.30, aspect=1.5, x0=40.0, y0=200.0)
    image = _drawn(plate)
    detector = _detector(**{which: [(plate, VOUCH_MIN), (BADGE, 0.99)]})

    assert detector.detect(image)["status"] == "uncertain"
    assert _outcome(image, detector, plate) == "held:image_detection_uncertain"


def test_a_sure_box_without_a_plate_shape_is_dropped_as_before() -> None:
    """A sliver is not a plate at any score (MODEL_BOX_ASPECT); unchanged by ADR-160."""
    sliver = ((0.0, 300.0, 640.0, 330.0), 0.95)  # aspect 21
    answer = _detector(lpd=[sliver, (BADGE, VOUCH_MIN)]).detect(_photo())

    assert answer["status"] == "ok"
    assert len(answer["boxes"]) == 1


# --- (b) a photo whose only candidates the cap dropped is not "no plate" ---


@pytest.mark.parametrize("which", ["lpd", "yolo"])
def test_a_photo_whose_only_boxes_the_cap_dropped_is_uncertain(which: str) -> None:
    detector = _detector(**{which: [(_box(0.15), FLOOR[which])]})

    answer = detector.detect(_photo())

    assert answer == {"status": "uncertain", "boxes": []}
    with pytest.raises(RedactionHeld) as held:
        redact(_photo(), plate_detector=detector, face_detector=ScriptedDetector())
    assert held.value.reason == "image_detection_uncertain"


def test_a_photo_with_no_candidate_at_all_is_still_no_plate() -> None:
    below_floor = (_box(0.15), LPD_BLUR_MIN / 2)
    assert _detector(lpd=[below_floor]).detect(_photo()) == {"status": "ok", "boxes": []}


def test_accept_no_plate_does_not_send_a_photo_whose_only_boxes_the_cap_dropped(
    tmp_path: Path,
) -> None:
    """ADR-118's evaluation sends a photo held only because no plate was found; a photo
    whose only candidates the cap dropped is held as uncertain, so it is not sent."""
    path = tmp_path / "close-up.jpg"
    path.write_bytes(_photo())
    item = ev.Item("close-up.jpg", "test", path, frozenset({"dent"}))
    capped = _detector(lpd=[(_box(0.15), 0.3)])
    empty = _detector()

    held, image = ev.redacted(item, capped, ScriptedDetector(), accept_no_plate=True)
    accepted, sent = ev.redacted(item, empty, ScriptedDetector(), accept_no_plate=True)

    assert image is None
    assert held.held_reason == "image_detection_uncertain"
    assert sent is not None and accepted.plate == "none_accepted", "a photo with no candidate"
