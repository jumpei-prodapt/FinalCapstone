"""The redactor: the only way a photo becomes something the LLM gateway will send (ADR-047).

    redacted = redact(photo_bytes, plate_detector=..., face_detector=...)  # or RedactionHeld
    gateway.complete(purpose="damage", messages=[...], images=[redacted])

Steps, each fail-closed:

1. Decode the photo (JPEG or PNG only, at most MAX_PIXELS), apply its Exif orientation,
   flatten any transparency onto a fixed background (so what is sent is what a person sees,
   not pixels a transparent layer hid) and copy the pixels into a new image, so nothing of
   the original file travels on.
2. Show both detectors the same clean PNG of those pixels; their boxes are in its
   coordinates (ADR-047). A detector that raises or answers malformed holds the photo as
   `image_detector_failed`, one that answers `uncertain` as `image_detection_uncertain`,
   and no plate box as `image_plate_not_found`. Zero detections is never proof of safety.
3. Pad every box found, whatever its confidence, and Gaussian-blur it with a radius that
   grows with the box (ADR-057): a fixed radius leaves large plates readable.
4. Scale down to MAX_SIDE_SENT when larger, encode a new JPEG without Exif, XMP, ICC or
   comments, and check the result decodes and carries none of them.

A RedactedImage can only be made here: its constructor wants a private key, so no other
code can wrap raw bytes in the type the gateway accepts (ADR-046).
"""

from __future__ import annotations

import io
import math
from collections.abc import Sequence
from typing import Any, Literal, Protocol, get_args

from PIL import Image, ImageFilter, ImageOps, UnidentifiedImageError

HeldReason = Literal[
    "image_detector_failed",
    "image_detection_uncertain",
    "image_plate_not_found",
    "image_unreadable",
]
HELD_REASONS: frozenset[str] = frozenset(get_args(HeldReason))

Box = tuple[int, int, int, int]

# A photo larger than this is not decoded (a decompression bomb, or not a photo).
MAX_PIXELS = 40_000_000
# The long side of what is sent; larger photos are scaled down after blurring.
MAX_SIDE_SENT = 2048
JPEG_QUALITY = 88
# ADR-057: pad each box by this share of its long side (at least PAD_MIN_PX), and blur it
# with radius max(RADIUS_MIN, RADIUS_SHARE x its short side).
PAD_SHARE = 0.20
PAD_MIN_PX = 4
RADIUS_SHARE = 0.25
RADIUS_MIN = 6.0
# A detector answering more boxes than this is not working as a detector.
MAX_BOXES = 64
# A box coordinate beyond this is not a pixel of any photo we decode.
MAX_COORDINATE = 1_000_000
# What transparent pixels are flattened onto.
BACKGROUND = (255, 255, 255)
_FORMATS = ("JPEG", "PNG")
# What a JPEG must not carry once redacted: Exif (with GPS) and XMP segment signatures.
_METADATA_SIGNATURES = (b"Exif\x00\x00", b"http://ns.adobe.com/xap/1.0/")
_METADATA_KEYS = frozenset({"exif", "xmp", "XML:com.adobe.xmp", "comment", "icc_profile"})


class Detector(Protocol):
    """A plate or face detector (ADR-047): `{"status": "ok" | "uncertain", "boxes":
    [{"box": [x0, y0, x1, y1], "confidence": float}]}` in the given image's pixels."""

    def detect(self, image: bytes) -> dict[str, Any]: ...


class RedactionHeld(Exception):  # noqa: N818 - the name is the spec (ADR-047)
    """The photo is not released. `reason` is one of HELD_REASONS; the exception carries
    the code only, never pixels, boxes or a detector's error."""

    def __init__(self, reason: HeldReason) -> None:
        if reason not in HELD_REASONS:
            raise ValueError("unknown held reason")
        super().__init__(reason)
        self.reason: HeldReason = reason

    def __str__(self) -> str:
        return self.reason

    def __repr__(self) -> str:
        return f"RedactionHeld({self.reason!r})"


_MINT = object()


class RedactedImage:
    """A JPEG made by `redact`: blurred, scaled and stripped. Immutable; `jpeg` is the
    bytes to send. Construct it only through `redact`."""

    __slots__ = ("_jpeg",)
    _jpeg: bytes

    def __init__(self, jpeg: bytes, *, _mint: object = None) -> None:
        if _mint is not _MINT:
            raise TypeError("a RedactedImage is made only by app.imaging.redact")
        object.__setattr__(self, "_jpeg", bytes(jpeg))

    def __setattr__(self, name: str, value: object) -> None:
        raise AttributeError("RedactedImage is immutable")

    @property
    def jpeg(self) -> bytes:
        return self._jpeg

    def __repr__(self) -> str:
        return f"RedactedImage({len(self._jpeg)} bytes)"


def redact(
    image: bytes,
    *,
    plate_detector: Detector | None = None,
    face_detector: Detector | None = None,
) -> RedactedImage:
    """The photo with every plate and face box blurred and no metadata, or RedactionHeld.
    Without detectors, the defaults of ADR-056 are used."""
    if plate_detector is None or face_detector is None:
        from app.imaging.detectors import default_face_detector, default_plate_detector

        if plate_detector is None:
            plate_detector = default_plate_detector()
        if face_detector is None:
            face_detector = default_face_detector()
    picture = _decoded(image)
    shown = _png(picture)
    plates = _boxes_from(plate_detector, shown, picture.size)
    if not plates:
        raise RedactionHeld("image_plate_not_found")
    faces = _boxes_from(face_detector, shown, picture.size)
    for box, radius in _merged([_padded(box, picture.size) for box in plates + faces]):
        region = picture.crop(box).filter(ImageFilter.GaussianBlur(radius))
        picture.paste(region, box[:2])
    if max(picture.size) > MAX_SIDE_SENT:
        picture.thumbnail((MAX_SIDE_SENT, MAX_SIDE_SENT), Image.Resampling.LANCZOS)
    return RedactedImage(_clean_jpeg(picture), _mint=_MINT)


# --- decoding and encoding ---


def _decoded(image: bytes) -> Image.Image:
    """The photo's pixels, upright, in a new RGB image with no info carried over."""
    picture: Image.Image | None = None
    if isinstance(image, bytes | bytearray | memoryview):
        # Held below, outside the handler, so no decoder error (or its text) is kept.
        try:
            picture = _open_upright(bytes(image))
        except (
            UnidentifiedImageError,
            Image.DecompressionBombError,
            OSError,
            ValueError,
            SyntaxError,  # what some Pillow decoders raise on a corrupt file
            EOFError,
        ):
            picture = None
    if picture is None:
        raise RedactionHeld("image_unreadable")
    return picture


def _open_upright(data: bytes) -> Image.Image | None:
    # The size is checked before any pixel is decoded. No warnings.catch_warnings() here: it
    # changes process-wide state and is not thread-safe (as review R17 found in intake).
    with Image.open(io.BytesIO(data), formats=_FORMATS) as opened:
        width, height = opened.size
        if width < 1 or height < 1 or width * height > MAX_PIXELS:
            return None
        opened.load()
        upright = ImageOps.exif_transpose(opened) or opened
        rgb = _flattened(upright)
    return Image.frombytes("RGB", rgb.size, rgb.tobytes())


def _flattened(picture: Image.Image) -> Image.Image:
    """RGB pixels; a transparent layer is composited onto BACKGROUND, never dropped, so the
    pixels it hid are not what is detected and sent."""
    if picture.mode in ("RGBA", "LA", "PA") or "transparency" in picture.info:
        rgba = picture.convert("RGBA")
        canvas = Image.new("RGBA", rgba.size, (*BACKGROUND, 255))
        return Image.alpha_composite(canvas, rgba).convert("RGB")
    return picture.convert("RGB")


def _png(picture: Image.Image) -> bytes:
    """What the detectors see: the upright pixels only, losslessly."""
    out = io.BytesIO()
    picture.save(out, "PNG", compress_level=1)
    return out.getvalue()


def _clean_jpeg(picture: Image.Image) -> bytes:
    """A new JPEG of the pixels; held if it does not decode or carries metadata."""
    fresh = Image.frombytes("RGB", picture.size, picture.tobytes())
    out = io.BytesIO()
    fresh.save(out, "JPEG", quality=JPEG_QUALITY)
    data = out.getvalue()
    if not _is_clean_jpeg(data):
        raise RedactionHeld("image_unreadable")
    return data


def _is_clean_jpeg(data: bytes) -> bool:
    if not data.startswith(b"\xff\xd8") or any(sig in data for sig in _METADATA_SIGNATURES):
        return False
    try:
        with Image.open(io.BytesIO(data), formats=("JPEG",)) as check:
            check.load()
            carried = set(check.info) & _METADATA_KEYS
            return not carried and len(check.getexif()) == 0
    except (UnidentifiedImageError, OSError, ValueError):
        return False


# --- detector answers ---


def _boxes_from(detector: Detector, shown: bytes, size: tuple[int, int]) -> list[Box]:
    """The boxes a detector reports, clipped to the image. A detector that raises, answers
    anything but the contract, or reports a box that is not in the image holds the photo:
    a broken answer is never read as "nothing found"."""
    answer: object = None
    failed = False
    try:
        answer = detector.detect(shown)
    except Exception:  # noqa: BLE001 - any detector failure holds, without its text
        failed = True
    if failed or not isinstance(answer, dict):
        raise RedactionHeld("image_detector_failed")
    status = answer.get("status")
    if status == "uncertain":
        raise RedactionHeld("image_detection_uncertain")
    boxes = answer.get("boxes")
    if status != "ok" or not isinstance(boxes, list) or len(boxes) > MAX_BOXES:
        raise RedactionHeld("image_detector_failed")
    checked = [_checked_box(item, size) for item in boxes]
    if any(box is None for box in checked):
        raise RedactionHeld("image_detector_failed")
    return [box for box in checked if box is not None]


def _checked_box(item: object, size: tuple[int, int]) -> Box | None:
    """The box in whole pixels, clipped to the image, or None when it is not a box: the
    corners are checked as given, before any rounding, so a reversed or empty box is never
    rounded into a valid one."""
    if not isinstance(item, dict):
        return None
    raw = item.get("box")
    if not isinstance(raw, list | tuple) or len(raw) != 4:
        return None
    if not all(isinstance(v, int | float) and not isinstance(v, bool) for v in raw):
        return None
    if not all(-MAX_COORDINATE <= v <= MAX_COORDINATE for v in raw):  # also rejects NaN
        return None
    if not (raw[0] < raw[2] and raw[1] < raw[3]):
        return None
    x0, y0, x1, y1 = (math.floor(raw[0]), math.floor(raw[1]), math.ceil(raw[2]), math.ceil(raw[3]))
    width, height = size
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(width, x1), min(height, y1)
    if x1 <= x0 or y1 <= y0:
        return None
    return (x0, y0, x1, y1)


# --- the blur (ADR-057) ---


def _padded(box: Box, size: tuple[int, int]) -> tuple[Box, float]:
    """The box padded and clipped, with the blur radius its own size calls for."""
    x0, y0, x1, y1 = box
    width, height = x1 - x0, y1 - y0
    pad = max(PAD_MIN_PX, round(PAD_SHARE * max(width, height)))
    radius = max(RADIUS_MIN, RADIUS_SHARE * min(width, height))
    padded = (max(0, x0 - pad), max(0, y0 - pad), min(size[0], x1 + pad), min(size[1], y1 + pad))
    return padded, radius


def _merged(boxes: Sequence[tuple[Box, float]]) -> list[tuple[Box, float]]:
    """Overlapping boxes joined into one, keeping the strongest radius, so each area is
    blurred once with a blur that fits the largest box inside it. Each new box absorbs
    every merged box it overlaps; the result is repeated until no two overlap."""
    merged: list[tuple[Box, float]] = []
    for box, radius in boxes:
        for other, other_radius in [m for m in merged if _overlap(box, m[0])]:
            merged.remove((other, other_radius))
            box = _union(box, other)
            radius = max(radius, other_radius)
        merged.append((box, radius))
    if len(merged) < len(boxes):
        return _merged(merged)
    return merged


def _union(a: Box, b: Box) -> Box:
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))


def _overlap(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]
