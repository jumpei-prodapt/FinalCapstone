"""The small-plate pass of ADR-155 (W199): small rows of text, and optionally tiles.

W199: after ADR-137, plates under 40 px wide could still be sent sharp: neither plate
model sees them. The pass runs a text detector on the whole photo and blurs the rows of
text at most SMALL_BOX_MAX_WIDTH_SHARE of the photo's width. With `tiles=True` (measured,
not the default) it also runs LPD-YuNet and YOLOv9-t on four overlapping tiles of the
photo, each at about 1.6 times the scale, under the same width cap. Its boxes are only
blurred: they never vouch for a plate, so the pass cannot release a photo that ADR-137's
rule would hold.

The pass is tested with scripted models (exact boxes and scores), and the whole detector on
a fixture photo with a small second plate drawn; its text is the plate canary of
eval/canaries.json (never printed).
"""

from __future__ import annotations

import io
import json
import math
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from app.imaging import RedactionHeld, plate_models, redact
from app.imaging.detectors import (
    SMALL_BOX_MAX_WIDTH_SHARE,
    TILE_LPD_BLUR_MIN,
    TILE_SHARE,
    TILE_YOLO_BLUR_MIN,
    VouchedPlateDetector,
    default_plate_detector,
)
from harness import image_blur
from tests.support.images import ScriptedDetector, photo

CANARIES = Path(__file__).resolve().parents[2] / "eval" / "canaries.json"
PLATE = (60.0, 470.0, 280.0, 519.0)  # where a scripted model finds the photo's plate
SMALL = (10.0, 10.0, 40.0, 24.0)  # what a scripted model finds on a tile, in its pixels


def _photo() -> bytes:
    return photo("CL-30418", "photo_1.jpg")  # 640 x 640


def _offsets(side: int) -> tuple[int, int]:
    return 0, side - math.ceil(side * TILE_SHARE)


class _Model:
    """A scripted plate model: `whole` on the whole photo, `tile` on any smaller image."""

    def __init__(
        self,
        whole: list[tuple[tuple[float, ...], float]] | None = None,
        tile: list[tuple[tuple[float, ...], float]] | None = None,
    ) -> None:
        self.whole, self.tile = whole or [], tile or []
        self.shapes: list[tuple[int, int]] = []

    def __call__(self, rgb: Any) -> list[Any]:
        self.shapes.append(rgb.shape[:2])
        found = self.whole if rgb.shape[:2] == (640, 640) else self.tile
        return [(*box, score) for box, score in found]


def _detector(
    lpd: _Model, yolo: _Model | None = None, text: _Model | None = None, **kwargs: Any
) -> VouchedPlateDetector:
    return VouchedPlateDetector(
        shape=ScriptedDetector(), lpd=lpd, yolo=yolo or _Model(), text=text or _Model(), **kwargs
    )


def _boxes(answer: dict[str, Any]) -> list[list[int]]:
    return sorted(item["box"] for item in answer["boxes"])


def test_tile_boxes_are_blurred_in_the_photos_pixels() -> None:
    lpd = _Model(whole=[(PLATE, 0.9)], tile=[(SMALL, 0.3)])
    answer = _detector(lpd, tiles=True).detect(_photo())

    tiles = [(x, y) for x in _offsets(640) for y in _offsets(640)]
    expected = [[60, 470, 280, 519]] + [[10 + x, 10 + y, 40 + x, 24 + y] for x, y in tiles]
    assert answer["status"] == "ok"
    assert _boxes(answer) == sorted(expected)
    side = math.ceil(640 * TILE_SHARE)
    assert lpd.shapes == [(640, 640)] + [(side, side)] * 4, "the whole photo, then 4 tiles"


def test_tile_boxes_never_release_a_photo() -> None:
    """Only ADR-137's rule releases: a tile box at any score does not vouch."""
    lpd = _Model(tile=[(SMALL, 0.99)])
    detector = _detector(lpd, tiles=True)

    assert detector.detect(_photo())["status"] == "uncertain"
    with pytest.raises(RedactionHeld) as held:
        redact(_photo(), plate_detector=detector, face_detector=ScriptedDetector())
    assert held.value.reason == "image_detection_uncertain"


@pytest.mark.parametrize(
    ("which", "floor"), [("lpd", TILE_LPD_BLUR_MIN), ("yolo", TILE_YOLO_BLUR_MIN)]
)
def test_tile_boxes_below_the_floor_or_not_plate_shaped_are_not_blurred(
    which: str, floor: float
) -> None:
    sliver = (10.0, 10.0, 200.0, 12.0)  # width over height 95: not a plate
    tile: list[tuple[tuple[float, ...], float]] = [(SMALL, floor - 0.01), (sliver, 0.9)]
    lpd = _Model(whole=[(PLATE, 0.9)], tile=tile if which == "lpd" else [])
    yolo = _Model(tile=tile if which == "yolo" else [])
    answer = _detector(lpd, yolo, tiles=True).detect(_photo())

    assert answer["status"] == "ok"
    assert _boxes(answer) == [[60, 470, 280, 519]]


def test_a_tile_box_wider_than_the_cap_is_not_blurred() -> None:
    wide = 640 * SMALL_BOX_MAX_WIDTH_SHARE + 2
    lpd = _Model(whole=[(PLATE, 0.9)], tile=[((10.0, 10.0, 10.0 + wide, 40.0), 0.9)])
    assert _boxes(_detector(lpd, tiles=True).detect(_photo())) == [[60, 470, 280, 519]]


def test_small_rows_of_text_are_blurred_and_wide_ones_are_not() -> None:
    small_row = (300.0, 100.0, 340.0, 112.0)
    wide_row = (100.0, 200.0, 100.0 + 640 * SMALL_BOX_MAX_WIDTH_SHARE + 2, 220.0)
    text = _Model(whole=[(small_row, 0.9), (wide_row, 0.9)])
    answer = _detector(_Model(whole=[(PLATE, 0.9)]), text=text).detect(_photo())

    assert answer["status"] == "ok"
    assert _boxes(answer) == [[60, 470, 280, 519], [300, 100, 340, 112]]
    assert text.shapes == [(640, 640)], "the text detector sees the whole photo once"


def test_rows_of_text_never_release_a_photo() -> None:
    text = _Model(whole=[((300.0, 100.0, 340.0, 112.0), 1.0)])
    assert _detector(_Model(), text=text).detect(_photo())["status"] == "uncertain"


def test_by_default_the_models_see_the_whole_photo_only() -> None:
    """Tiles are an option measured for ADR-155, not the default (the owner's choice)."""
    lpd = _Model(whole=[(PLATE, 0.9)], tile=[(SMALL, 0.9)])
    assert _boxes(_detector(lpd).detect(_photo())) == [[60, 470, 280, 519]]
    assert lpd.shapes == [(640, 640)]


def test_without_the_pass_the_models_see_the_whole_photo_only() -> None:
    lpd = _Model(whole=[(PLATE, 0.9)], tile=[(SMALL, 0.9)])
    text = _Model(whole=[((300.0, 100.0, 340.0, 112.0), 1.0)])
    answer = _detector(lpd, text=text, small_plates=False).detect(_photo())

    assert lpd.shapes == [(640, 640)]
    assert text.shapes == [], "no text detection without the pass"
    assert _boxes(answer) == [[60, 470, 280, 519]]


def test_the_text_model_file_that_is_not_the_pinned_one_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(plate_models, "TEXT_SHA256", "0" * 64)
    plate_models._text_model.cache_clear()
    try:
        with pytest.raises(plate_models.ModelUnavailable, match="plate_model_checksum"):
            plate_models.text_rows(np.zeros((64, 64, 3), dtype=np.uint8))
        with pytest.raises(RedactionHeld) as held:
            redact(
                _photo(), plate_detector=VouchedPlateDetector(), face_detector=ScriptedDetector()
            )
        assert held.value.reason == "image_detector_failed"
    finally:
        plate_models._text_model.cache_clear()


def test_the_text_model_answers_in_the_pixels_of_the_photo() -> None:
    """A row of dark text drawn on a light, non-square image is found where it was drawn."""
    image = Image.new("RGB", (900, 500), (235, 235, 230))
    draw = ImageDraw.Draw(image)
    draw.text(
        (300, 300), "SERVICE DUE 2027", fill=(10, 10, 10), font=ImageFont.load_default(size=28)
    )
    rows = plate_models.text_rows(np.asarray(image))
    assert any(r[0] < 320 and r[2] > 400 and r[1] < 320 and r[3] > 310 for r in rows), rows


# --- the whole detector, on real pixels ---


def _with_small_plate() -> tuple[bytes, tuple[int, int, int, int]]:
    """The fixture photo with a second, two-row plate 24 px wide drawn on it: under the
    shape detector's minimum area, and too small for either model on the whole photo."""
    text = next(
        c["value"]
        for c in json.loads(CANARIES.read_text("utf-8"))["canaries"]
        if c["data_class"] == "vehicle.plate"
    )
    image = Image.open(io.BytesIO(_photo())).convert("RGB")
    draw = ImageDraw.Draw(image)
    x, y, width, height = 120, 140, 24, 12
    draw.rectangle((x, y, x + width, y + height), fill=(245, 245, 240), outline=(20, 20, 20))
    font = ImageFont.load_default(size=6)
    half = len(text) // 2
    draw.text((x + width / 2, y + height * 0.3), text[:half], fill=(15, 15, 15), font=font,
              anchor="mm")  # fmt: skip
    draw.text((x + width / 2, y + height * 0.72), text[half:], fill=(15, 15, 15), font=font,
              anchor="mm")  # fmt: skip
    out = io.BytesIO()
    image.save(out, "JPEG", quality=92)
    return out.getvalue(), (x, y, x + width, y + height)


def _outcome(image: bytes, detector: Any, box: tuple[int, int, int, int]) -> str:
    try:
        sent = redact(image, plate_detector=detector, face_detector=ScriptedDetector()).jpeg
    except RedactionHeld as held:
        return f"held:{held.reason}"
    return "sent_blurred" if image_blur.is_blurred(image, sent, box) else "sent_sharp"


def test_a_small_second_plate_is_blurred_by_the_pass() -> None:
    """W199 on drawn pixels: without the pass the photo is released (its own plate is
    vouched for) with the small plate sharp; with it, the small plate is blurred."""
    image, small = _with_small_plate()
    assert image_blur.is_textured(image, small), "the drawn plate has detail to lose"

    without: Callable[[], Any] = lambda: VouchedPlateDetector(small_plates=False)  # noqa: E731
    assert _outcome(image, without(), small) == "sent_sharp"
    assert _outcome(image, default_plate_detector(), small) == "sent_blurred"
