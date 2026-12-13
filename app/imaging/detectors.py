"""The default plate and face detectors (ADR-056), on OpenCV 4.14 (ADR-055).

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
from typing import TYPE_CHECKING, Any

from PIL import Image

if TYPE_CHECKING:
    import numpy as np
    from numpy.typing import NDArray

Box = tuple[int, int, int, int]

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


@functools.cache
def default_plate_detector() -> PlateDetector:
    return PlateDetector()


@functools.cache
def default_face_detector() -> FaceDetector:
    return FaceDetector()


def install(state: Any) -> None:
    """Put the default detectors on app.state (ADR-047). Loads nothing yet."""
    state.plate_detector = default_plate_detector()
    state.face_detector = default_face_detector()
