"""The default plate and face detectors (ADR-056), on OpenCV 4.14 (ADR-055).

Both follow the detector contract of ADR-047: `detect(image: bytes) -> {"status": "ok" |
"uncertain", "boxes": [{"box": [x0, y0, x1, y1], "confidence": float}]}` in the pixels of
the image given (the redactor gives them a clean, upright PNG). OpenCV is imported and the
face cascades are loaded on first use only, so importing the app, and tests that put a
scripted detector on `app.state`, load nothing.

Plates: Indian private plates are light with dark characters. The detector thresholds the
grey image at a few brightness levels, closes the gaps the characters leave, and keeps a
region whose rotated rectangle has a plate's aspect, fills that rectangle and holds a
share of dark pixels (the characters). It does not read the plate. A plate it misses
holds the photo (`image_plate_not_found`), so its blind spots (glare, night, dark plates)
cost a hold, not a leak.

Faces: OpenCV's bundled frontal and profile Haar cascades (the profile one also on the
mirrored image, as it finds faces turned one way only). A face it misses is sent (ADR-047,
W48). Stray boxes on bodywork only blur some of the car.

"uncertain" means the detector cannot judge the photo at all: too small, or almost no
contrast (black, white-out, a lens cap). Borderline candidates are reported as boxes and
blurred, never turned into "unsure".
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

# A photo whose short side is under this many pixels cannot be judged.
MIN_SIDE_PX = 64
# Nor one whose grey levels hardly vary (standard deviation, 0-255).
MIN_CONTRAST = 8.0

# Plates (ADR-056).
PLATE_THRESHOLDS = (150, 170, 190, 210)  # grey levels a plate's background is above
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
# Faces are searched on a copy scaled to at most this long side, to bound the time.
FACE_MAX_SIDE_PX = 1600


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


def _answer(status: str, boxes: list[tuple[list[int], float]]) -> dict[str, Any]:
    return {
        "status": status,
        "boxes": [{"box": box, "confidence": round(conf, 3)} for box, conf in boxes],
    }


class PlateDetector:
    """Light plate-shaped regions holding dark characters (ADR-056)."""

    def __repr__(self) -> str:
        return "PlateDetector()"

    def detect(self, image: bytes) -> dict[str, Any]:
        import cv2
        import numpy as np

        grey = _grey(image)
        if _cannot_judge(grey):
            return _answer("uncertain", [])
        height, width = grey.shape
        size = max(3, round(min(height, width) / 90))
        kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (size, size))
        found: list[tuple[list[int], float]] = []
        for threshold in PLATE_THRESHOLDS:
            _, bright = cv2.threshold(grey, threshold, 255, cv2.THRESH_BINARY)
            closed = cv2.morphologyEx(bright, cv2.MORPH_CLOSE, kernel)
            count, labels, stats, _ = cv2.connectedComponentsWithStats(closed, connectivity=8)
            for label in range(1, count):
                x, y, w, h, area = (int(v) for v in stats[label])
                if area < PLATE_MIN_AREA_PX or area > PLATE_MAX_AREA_SHARE * width * height:
                    continue
                mask = (labels[y : y + h, x : x + w] == label).astype(np.uint8)
                score = _plate_score(cv2, grey[y : y + h, x : x + w], mask, threshold)
                if score is not None:
                    found.append(([x, y, x + w, y + h], score))
        return _answer("ok", found)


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


class FaceDetector:
    """OpenCV's frontal and profile Haar cascades (ADR-056). Thread-safe: OpenCV does not
    promise that one classifier may run in two threads at once."""

    def __init__(self) -> None:
        self._lock = threading.Lock()

    def __repr__(self) -> str:
        return "FaceDetector()"

    def detect(self, image: bytes) -> dict[str, Any]:
        import cv2

        grey = _grey(image)
        if _cannot_judge(grey):
            return _answer("uncertain", [])
        height, width = grey.shape
        scale = min(1.0, FACE_MAX_SIDE_PX / max(height, width))
        searched: Any = grey
        if scale < 1.0:
            searched = cv2.resize(grey, (round(width * scale), round(height * scale)))
        equalised = cv2.equalizeHist(searched)
        mirrored = cv2.flip(equalised, 1)
        frontal, profile = _cascades()
        with self._lock:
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
