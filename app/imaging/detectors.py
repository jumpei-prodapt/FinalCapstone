"""The default plate and face detectors (ADR-056, ADR-137), on OpenCV 4.14 (ADR-055).

The default plate detector is `VouchedPlateDetector` (ADR-137, end of this module): the
shape detector described below, plus two trained plate detectors, and a rule that releases
a photo only when a plate is vouched for. Since ADR-157 a text detector runs as well and
small rows of text are blurred, so small plates no plate model sees are blurred (W199).
The shape detector alone (`PlateDetector`) took stickers for plates and let real plates go
sharp on real photos (W174).

Both follow the detector contract of ADR-047: `detect(image: bytes) -> {"status": "ok" |
"uncertain", "boxes": [{"box": [x0, y0, x1, y1], "confidence": float}]}` in the pixels of
the image given (the redactor gives them a clean, upright PNG). OpenCV is imported and the
face cascades are loaded on first use only, so importing the app, and tests that put a
scripted detector on `app.state`, load nothing.

Plates: Indian private plates are light with dark characters. The detector stretches the
grey image's levels (1st to 99th percentile to 0-255, so a darker or brighter photo looks
the same), thresholds it at fifteen levels, and at each level looks at two masks: one with
the gaps the characters leave closed, and one with every region's holes filled (which
keeps a plate with a thin dark border apart from bright bodywork around it). It keeps a
region whose rotated rectangle has a plate's aspect, fills that rectangle and holds a
share of dark pixels (the characters). It does not read the plate.

The same region found at several levels is one candidate, reported as one box (the union).
A candidate found at only one level is borderline: the photo is "uncertain" and held
(ADR-056 as amended after review F01). A plate it misses while finding some other region
would otherwise be sent sharp; requiring every candidate to be stable makes that rarer but
does not rule it out (W55).

Faces: OpenCV's bundled frontal and profile Haar cascades (the profile one also on the
mirrored image, as it finds faces turned one way only). A face it misses is sent (ADR-047,
W48). Stray boxes on bodywork only blur some of the car.

"uncertain" also means the detector cannot judge the photo at all: too small, or almost no
contrast (black, white-out, a lens cap). Both detectors look at a copy scaled to at most
DETECT_MAX_SIDE_PX, to bound the time on large photos, and report boxes in the pixels of
the image they were given.
"""

from __future__ import annotations

import functools
import io
import math
import threading
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from PIL import Image

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray

Box = tuple[int, int, int, int]
Detection = tuple[float, float, float, float, float]  # x0, y0, x1, y1, score

# A photo whose short side is under this many pixels cannot be judged.
MIN_SIDE_PX = 64
# Nor one whose grey levels hardly vary (standard deviation, 0-255).
MIN_CONTRAST = 8.0

# Both detectors search a copy scaled to at most this long side.
DETECT_MAX_SIDE_PX = 1600

# Plates (ADR-056).
PLATE_LEVELS_PERCENTILES = (1, 99)  # stretched to 0-255 before thresholding
PLATE_THRESHOLDS = tuple(range(90, 236, 10))  # grey levels a plate's background is above
PLATE_MIN_LEVELS = 2  # a candidate found at fewer levels holds the photo as "uncertain"
PLATE_SAME_IOU = 0.5  # two finds are the same candidate at this overlap,
PLATE_SAME_INSIDE = 0.8  # or when this share of one lies inside the other
PLATE_DARK_MARGIN = 60  # characters are this much darker than the threshold
PLATE_ASPECT = (1.2, 2.6)  # long side over short side of the rotated rectangle
PLATE_FILL_MIN = 0.80  # region area over its rotated rectangle's area
PLATE_DARK_SHARE = (0.08, 0.50)  # share of dark (character) pixels inside the region
PLATE_MIN_AREA_PX = 400
PLATE_MAX_AREA_SHARE = 0.25  # of the image: a close-up of a plate still counts
PLATE_MIN_SIDE_PX = 12

# The release rule (ADR-137), tuned on the valid split of ADR-129's set.
LPD_BLUR_MIN = 0.1  # LPD-YuNet boxes from this score are blurred
YOLO_BLUR_MIN = 0.05  # YOLOv9-t boxes from this score are blurred
VOUCH_MIN = 0.7  # a model box from this score vouches for a plate on its own
AGREE_MIN = 0.2  # a model box from this score vouches for a shape box it overlaps
MODEL_BOX_ASPECT = (0.5, 10.0)  # width over height of a model box that can be a plate
# The size cap of ADR-160 (option B, the owner's choice with conditions): a model box larger
# than MODEL_BOX_MAX_AREA_SHARE of the photo (the 95th percentile of labelled plate area on
# the valid split, rounded up) is neither blurred nor counted, unless it scores VOUCH_MIN or
# more: such a box stays, blurred and vouching, up to SURE_BOX_MAX_AREA_SHARE (the cap before
# ADR-160), and a larger one holds the photo. Large low-score boxes were what hid the damage
# on close-ups (W287); a sure box is never dropped silently, so a large plate the model is
# sure of cannot be sent sharp because another box released the photo.
MODEL_BOX_MAX_AREA_SHARE = 0.059  # of the photo
SURE_BOX_MAX_AREA_SHARE = 0.25  # of the photo, for a box scoring VOUCH_MIN or more

# The small-plate pass (ADR-157, W199), chosen on the train and valid splits. Its boxes
# are only blurred; they never vouch for a plate.
# (1) Optional (`tiles=True`, off by default, ADR-157): both plate models again on a
# 2 x 2 grid of overlapping tiles, each TILE_SHARE of the photo's width and height, so
# each tile reaches the model about 1.6 times larger. The floors are the whole photo's.
TILE_SHARE = 0.625  # tiles overlap by a quarter of the photo: a plate narrower fits one
TILE_LPD_BLUR_MIN = LPD_BLUR_MIN
TILE_YOLO_BLUR_MIN = YOLO_BLUR_MIN
# (2) On by default: rows of text a text detector finds (any text: plates no plate model
# sees, such as a light-on-red one, and badges or stickers too).
# Boxes of either part wider than this share of the photo are not blurred: the pass is for
# small plates (under 40 px on the evaluation set's usual 472 px photos), and wide boxes
# would hide damage (W201).
SMALL_BOX_MAX_WIDTH_SHARE = 0.08

# Faces (ADR-056).
FACE_CASCADES = ("haarcascade_frontalface_default.xml", "haarcascade_profileface.xml")
FACE_SCALE_STEP = 1.1
FACE_MIN_NEIGHBOURS = 3
FACE_MIN_SIZE_PX = 24

# OpenCV does not promise that one classifier may run in two threads at once, and the
# cascades are shared by the whole process (functools.cache), so the lock is too.
_CASCADE_LOCK = threading.Lock()


class DetectorUnavailable(RuntimeError):
    """A detector's model could not be loaded. Carries no data."""


def _grey(image: bytes) -> NDArray[np.uint8]:
    import numpy as np

    with Image.open(io.BytesIO(image)) as opened:
        grey = opened.convert("L")
    return np.asarray(grey, dtype=np.uint8)


def _cannot_judge(grey: NDArray[np.uint8]) -> bool:
    height, width = grey.shape
    return min(height, width) < MIN_SIDE_PX or float(grey.std()) < MIN_CONTRAST


def _scaled(cv2: Any, grey: NDArray[np.uint8]) -> tuple[Any, float]:
    """A copy at most DETECT_MAX_SIDE_PX long, and the scale it was made at."""
    height, width = grey.shape
    scale = min(1.0, DETECT_MAX_SIDE_PX / max(height, width))
    if scale >= 1.0:
        return grey, 1.0
    size = (max(1, round(width * scale)), max(1, round(height * scale)))
    return cv2.resize(grey, size, interpolation=cv2.INTER_AREA), scale


def _answer(status: str, boxes: list[tuple[list[int], float]]) -> dict[str, Any]:
    return {
        "status": status,
        "boxes": [{"box": box, "confidence": round(conf, 3)} for box, conf in boxes],
    }


class PlateDetector:
    """Light plate-shaped regions holding dark characters, stable across levels (ADR-056)."""

    def __repr__(self) -> str:
        return "PlateDetector()"

    def detect(self, image: bytes) -> dict[str, Any]:
        import cv2

        grey = _grey(image)
        if _cannot_judge(grey):
            return _answer("uncertain", [])
        searched, scale = _scaled(cv2, grey)
        found = _plate_finds(cv2, _stretched(searched))
        candidates = _candidates(found)
        status = "ok"
        boxes: list[tuple[list[int], float]] = []
        for box, levels, score in candidates:
            if len(levels) < PLATE_MIN_LEVELS:
                status = "uncertain"
            x0, y0, x1, y1 = box
            boxes.append((_box((x0, y0, x1 - x0, y1 - y0), scale), score))
        return _answer(status, boxes)


def _stretched(grey: NDArray[np.uint8]) -> NDArray[np.uint8]:
    """Grey levels from the 1st to the 99th percentile stretched to 0-255."""
    import numpy as np

    low, high = (float(v) for v in np.percentile(grey, PLATE_LEVELS_PERCENTILES))
    if high - low < 1:
        return grey
    stretched = (grey.astype(np.float32) - low) * (255.0 / (high - low))
    result: NDArray[np.uint8] = np.clip(stretched, 0, 255).astype(np.uint8)
    return result


def _plate_finds(cv2: Any, grey: NDArray[np.uint8]) -> list[tuple[Box, int, float]]:
    """Every plate-like region at every level: (box, level, score)."""
    import numpy as np

    height, width = grey.shape
    size = max(3, round(min(height, width) / 90))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (size, size))
    found: list[tuple[Box, int, float]] = []
    for threshold in PLATE_THRESHOLDS:
        _, bright = cv2.threshold(grey, threshold, 255, cv2.THRESH_BINARY)
        closed = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, kernel)
        filled = np.zeros_like(bright)
        outlines, _ = cv2.findContours(bright, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        cv2.drawContours(filled, outlines, -1, 255, thickness=-1)
        for mask in (closed, filled):
            count, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
            for label in range(1, count):
                x, y, w, h, area = (int(v) for v in stats[label])
                if area < PLATE_MIN_AREA_PX or area > PLATE_MAX_AREA_SHARE * width * height:
                    continue
                region = (labels[y : y + h, x : x + w] == label).astype(np.uint8)
                score = _plate_score(cv2, grey[y : y + h, x : x + w], region, threshold)
                if score is not None:
                    found.append(((x, y, x + w, y + h), threshold, score))
    return found


def _plate_score(
    cv2: Any, region: NDArray[np.uint8], mask: NDArray[np.uint8], threshold: int
) -> float | None:
    """The region's fill when it looks like a plate (shape, fill, characters), else None."""
    import numpy as np

    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if not contours:
        return None
    contour = max(contours, key=cv2.contourArea)
    (_cx, _cy), (rw, rh), _angle = cv2.minAreaRect(contour)
    if min(rw, rh) < PLATE_MIN_SIDE_PX:
        return None
    aspect = max(rw, rh) / min(rw, rh)
    fill = float(cv2.contourArea(contour)) / (rw * rh)
    if not (PLATE_ASPECT[0] <= aspect <= PLATE_ASPECT[1]) or fill < PLATE_FILL_MIN:
        return None
    hull = np.zeros_like(mask)
    cv2.drawContours(hull, [cv2.convexHull(contour)], -1, 1, thickness=-1)
    inside = int(hull.sum())
    dark = int(((region < threshold - PLATE_DARK_MARGIN) & (hull > 0)).sum())
    share = dark / max(1, inside)
    if not (PLATE_DARK_SHARE[0] <= share <= PLATE_DARK_SHARE[1]):
        return None
    return float(min(1.0, fill))


def _candidates(found: list[tuple[Box, int, float]]) -> list[tuple[Box, set[int], float]]:
    """Finds of the same region joined into one candidate: its union box, the levels it
    was found at and its best score. Order-independent (union-find over all pairs)."""
    parent = list(range(len(found)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(found)):
        for j in range(i + 1, len(found)):
            if _same_region(found[i][0], found[j][0]):
                parent[root(j)] = root(i)
    joined: dict[int, tuple[Box, set[int], float]] = {}
    for i, (box, level, score) in enumerate(found):
        key = root(i)
        if key not in joined:
            joined[key] = (box, {level}, score)
            continue
        other, levels, best = joined[key]
        union = (
            min(box[0], other[0]),
            min(box[1], other[1]),
            max(box[2], other[2]),
            max(box[3], other[3]),
        )
        joined[key] = (union, levels | {level}, max(best, score))
    return list(joined.values())


def _same_region(a: Box, b: Box) -> bool:
    across = max(0, min(a[2], b[2]) - max(a[0], b[0]))
    down = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    shared = across * down
    area_a = (a[2] - a[0]) * (a[3] - a[1])
    area_b = (b[2] - b[0]) * (b[3] - b[1])
    if shared >= PLATE_SAME_INSIDE * min(area_a, area_b):
        return True
    return shared >= PLATE_SAME_IOU * (area_a + area_b - shared)


class FaceDetector:
    """OpenCV's frontal and profile Haar cascades (ADR-056). Thread-safe through the
    module's _CASCADE_LOCK."""

    def __repr__(self) -> str:
        return "FaceDetector()"

    def detect(self, image: bytes) -> dict[str, Any]:
        import cv2

        grey = _grey(image)
        if _cannot_judge(grey):
            return _answer("uncertain", [])
        searched, scale = _scaled(cv2, grey)
        equalised = cv2.equalizeHist(searched)
        mirrored = cv2.flip(equalised, 1)
        frontal, profile = _cascades()
        with _CASCADE_LOCK:
            found = [_box(b, scale) for b in _faces(frontal, equalised)]
            found += [_box(b, scale) for b in _faces(profile, equalised)]
            mirror_width = equalised.shape[1]
            for x, y, w, h in _faces(profile, mirrored):
                found.append(_box((mirror_width - x - w, y, w, h), scale))
        return _answer("ok", [(box, 1.0) for box in found])


def _faces(cascade: Any, grey: Any) -> list[tuple[int, int, int, int]]:
    boxes = cascade.detectMultiScale(
        grey,
        scaleFactor=FACE_SCALE_STEP,
        minNeighbors=FACE_MIN_NEIGHBOURS,
        minSize=(FACE_MIN_SIZE_PX, FACE_MIN_SIZE_PX),
    )
    return [(int(x), int(y), int(w), int(h)) for x, y, w, h in boxes]


def _box(found: tuple[int, int, int, int], scale: float) -> list[int]:
    x, y, w, h = found
    return [
        math.floor(x / scale),
        math.floor(y / scale),
        math.ceil((x + w) / scale),
        math.ceil((y + h) / scale),
    ]


@functools.cache
def _cascades() -> tuple[Any, Any]:
    import cv2

    loaded = []
    for name in FACE_CASCADES:
        # cv2.data ships with the wheel but not in its type stubs.
        folder: str = cv2.data.haarcascades  # type: ignore[attr-defined]
        cascade = cv2.CascadeClassifier(folder + name)
        if cascade.empty():
            raise DetectorUnavailable("face_model_missing")
        loaded.append(cascade)
    return loaded[0], loaded[1]


class VouchedPlateDetector:
    """The default plate detector (ADR-137): the shape detector above and two trained plate
    detectors (`app.imaging.plate_models`), with a release rule.

    Every candidate of any of the three is reported, so every one is blurred: the shape
    detector's boxes, LPD-YuNet's from LPD_BLUR_MIN and YOLOv9-t's from YOLO_BLUR_MIN, the
    models' only when the box has a plate's geometry (MODEL_BOX_ASPECT, at most
    MODEL_BOX_MAX_AREA_SHARE of the photo, or SURE_BOX_MAX_AREA_SHARE for a box at
    VOUCH_MIN or more; ADR-160). The answer is "ok" only when a plate is vouched for: a
    model box at VOUCH_MIN or more, or a shape box that a model box at AGREE_MIN or more
    overlaps (two independent detectors agree). Otherwise:

    - candidates but none vouched for: "uncertain", so the photo is held
      (`image_detection_uncertain`). This is what stops W174's leak: a sticker the shape
      detector takes for a plate no longer releases a photo whose real plate was missed;
    - no candidate at all: "ok" with no box, held as `image_plate_not_found` (ADR-047). A
      model box the size cap dropped is still a candidate: with no other box the photo is
      "uncertain", not "no plate" (ADR-160), so nothing that releases a no-plate photo
      (such as ADR-118's evaluation rule) sends it;
    - the shape detector unsure (one-level candidate, or a photo it cannot judge):
      "uncertain", as before (ADR-056);
    - a model box at VOUCH_MIN or more with a plate's shape but larger than
      SURE_BOX_MAX_AREA_SHARE: "uncertain" (ADR-160). A box the model is sure of is never
      dropped while another box releases the photo.

    The small-plate pass (ADR-157, W199; `small_plates=False` turns it off) blurs the rows
    of text the text detector finds that are at most SMALL_BOX_MAX_WIDTH_SHARE of the
    photo's width. With `tiles=True` it also blurs plate-like boxes both models find on a
    2 x 2 grid of overlapping tiles (from TILE_LPD_BLUR_MIN / TILE_YOLO_BLUR_MIN): measured
    for ADR-157 (fewer misses, about 0.5 s more a photo) and not the default, the owner's
    choice. These boxes never vouch for a plate: the pass adds blur, and cannot release a
    photo the rule above would hold.

    A model that cannot be loaded or answers out of contract raises; the redactor holds the
    photo as `image_detector_failed`.
    """

    def __init__(
        self,
        shape: Any = None,
        lpd: Callable[[Any], list[Detection]] | None = None,
        yolo: Callable[[Any], list[Detection]] | None = None,
        text: Callable[[Any], list[Detection]] | None = None,
        *,
        small_plates: bool = True,
        tiles: bool = False,
    ) -> None:
        from app.imaging import plate_models

        self._shape = shape if shape is not None else PlateDetector()
        self._lpd = lpd if lpd is not None else plate_models.lpd_yunet
        self._yolo = yolo if yolo is not None else plate_models.yolo_plates
        self._text = text if text is not None else plate_models.text_rows
        self._small_plates = small_plates
        self._tiles = tiles

    def __repr__(self) -> str:
        return "VouchedPlateDetector()"

    def detect(self, image: bytes) -> dict[str, Any]:
        import numpy as np

        shape = self._shape.detect(image)
        shape_boxes = [(tuple(item["box"]), float(item["confidence"])) for item in shape["boxes"]]
        with Image.open(io.BytesIO(image)) as opened:
            rgb = np.asarray(opened.convert("RGB"), dtype=np.uint8)
        height, width = rgb.shape[:2]
        found = self._lpd(rgb), self._yolo(rgb)
        lpd, yolo = (_plate_like(f, width, height) for f in found)
        blurred = [d for d in lpd if d[4] >= LPD_BLUR_MIN]
        blurred += [d for d in yolo if d[4] >= YOLO_BLUR_MIN]
        boxes = [(list(box), conf) for box, conf in shape_boxes]
        boxes += [(_whole(d, width, height), d[4]) for d in blurred]
        if self._small_plates:
            boxes += [(_whole(d, width, height), d[4]) for d in self._small(rgb)]
        boxes = [(box, conf) for box, conf in boxes if box[0] < box[2] and box[1] < box[3]]
        if shape["status"] != "ok" or _sure_too_large(found[0] + found[1], width, height):
            return _answer("uncertain", boxes)
        if not boxes:
            dropped = [d for d in found[0] if d[4] >= LPD_BLUR_MIN and d not in lpd]
            dropped += [d for d in found[1] if d[4] >= YOLO_BLUR_MIN and d not in yolo]
            return _answer("uncertain" if any(map(_plate_shaped, dropped)) else "ok", [])
        models = lpd + yolo
        vouched = any(d[4] >= VOUCH_MIN for d in models) or any(
            _overlap(box, d) for box, _ in shape_boxes for d in models if d[4] >= AGREE_MIN
        )
        return _answer("ok" if vouched else "uncertain", boxes)

    def _small(self, rgb: NDArray[np.uint8]) -> list[Detection]:
        """The small-plate pass (ADR-157, W199), in the photo's pixels: rows of text, and
        plate-like boxes both models find on a 2 x 2 grid of overlapping tiles. They are
        blurred only; the release rule above never counts them."""
        import numpy as np

        height, width = rgb.shape[:2]
        found = [d for d in self._text(rgb) if d[2] > d[0] and d[3] > d[1]]
        tiled: list[Detection] = []
        tile_w, tile_h = math.ceil(width * TILE_SHARE), math.ceil(height * TILE_SHARE)
        for x0 in (0, width - tile_w) if self._tiles else ():
            for y0 in (0, height - tile_h):
                tile = np.ascontiguousarray(rgb[y0 : y0 + tile_h, x0 : x0 + tile_w])
                for model, floor in (
                    (self._lpd, TILE_LPD_BLUR_MIN),
                    (self._yolo, TILE_YOLO_BLUR_MIN),
                ):
                    tiled += [
                        (d[0] + x0, d[1] + y0, d[2] + x0, d[3] + y0, d[4])
                        for d in model(tile)
                        if d[4] >= floor
                    ]
        found += _plate_like(tiled, width, height)
        return [d for d in found if d[2] - d[0] <= SMALL_BOX_MAX_WIDTH_SHARE * width]


def _plate_shaped(d: Detection) -> bool:
    w, h = d[2] - d[0], d[3] - d[1]
    return w > 0 and h > 0 and MODEL_BOX_ASPECT[0] <= w / h <= MODEL_BOX_ASPECT[1]


def _area_share(d: Detection, width: int, height: int) -> float:
    return (d[2] - d[0]) * (d[3] - d[1]) / (width * height)


def _plate_like(found: list[Detection], width: int, height: int) -> list[Detection]:
    """Model boxes with a plate's geometry: a sliver is not a plate, and a large box the
    model is unsure of is more often a dent or a panel than a plate; merged into the blur it
    would hide the damage (ADR-160, W287). A box at VOUCH_MIN or more is kept larger."""
    return [
        d
        for d in found
        if _plate_shaped(d)
        and _area_share(d, width, height)
        <= (SURE_BOX_MAX_AREA_SHARE if d[4] >= VOUCH_MIN else MODEL_BOX_MAX_AREA_SHARE)
    ]


def _sure_too_large(found: list[Detection], width: int, height: int) -> bool:
    """A plate-shaped model box at VOUCH_MIN or more that is too large to keep (ADR-160):
    the photo is held rather than the box dropped."""
    return any(
        d[4] >= VOUCH_MIN
        and _plate_shaped(d)
        and _area_share(d, width, height) > SURE_BOX_MAX_AREA_SHARE
        for d in found
    )


def _whole(d: Detection, width: int, height: int) -> list[int]:
    """A model box in whole pixels, clipped to the image."""
    return [
        max(0, math.floor(d[0])),
        max(0, math.floor(d[1])),
        min(width, math.ceil(d[2])),
        min(height, math.ceil(d[3])),
    ]


def _overlap(box: tuple[int, ...], d: Detection) -> bool:
    return box[0] < d[2] and d[0] < box[2] and box[1] < d[3] and d[1] < box[3]


@functools.cache
def default_plate_detector() -> VouchedPlateDetector:
    return VouchedPlateDetector()


@functools.cache
def default_face_detector() -> FaceDetector:
    return FaceDetector()


def install(state: Any) -> None:
    """Put the default detectors on app.state (ADR-047). Loads nothing yet."""
    state.plate_detector = default_plate_detector()
    state.face_detector = default_face_detector()
