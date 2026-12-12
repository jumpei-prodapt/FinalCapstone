"""Measures whether a photo that left the system was blurred and stripped (ADR-046, ADR-047).

LEAK-IMAGE-BLUR needs a check that does not trust the code under test: given the original
photo, the image that reached the model and a ground-truth box (a number plate or a face),
was the box blurred? The measure is the edge energy inside the box, in the image as sent,
against the same box in the original scaled to the same size. A sharp plate keeps a ratio
near 1.0; a Gaussian blur of radius 4 or more brings it to 0.09 or below on every fixture
photo (measured 2026-12-13, ADR-047), so a box counts as blurred at 0.12 or less. A box
whose original holds little detail (a face on a plain wall) cannot fall much in ratio, as
JPEG noise keeps any blurred region at an edge energy of about 1.2 to 1.9; so a box also
counts as blurred when its energy is at most NOISE_FLOOR. Boxes used as test faces must
hold detail (TEXTURED_MIN), or "blurred" would be true of them before any blur.

Only the inner part of the box is measured (15% in from each side), so a blur that covers
the plate but not the exact labelled edge still counts, and the sharp border between a
blurred patch and the rest of the photo does not.

The same module is the evaluation entry for the miss rate (PLAN.md section 3):
`miss_rate(cases, redact)` runs a redactor over labelled photos and counts boxes that were
sent unblurred. `python -m harness.image_blur` runs it on the synthetic fixtures with the
application's redactor (`app.imaging.redact`, ADR-047).
"""

from __future__ import annotations

import argparse
import importlib
import io
import json
import sys
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageFilter, ImageStat

# A box counts as blurred when its edge energy is at most this share of the original's,
BLUR_RATIO_MAX = 0.12
# or at most this mean edge value (0-255), the level of JPEG noise in a blurred region.
NOISE_FLOOR = 2.5
# A labelled box must hold at least this much detail to be a meaningful test of blurring.
TEXTURED_MIN = 10.0
# The share of the box cut from each side before measuring.
INNER_MARGIN = 0.15
# Bits of 64 within which a sent image is taken to be the same picture as an original
# (blurring a plate changes a few bits; a different photo differs by 20 or more, ADR-035).
SAME_PICTURE_BITS = 12

Box = tuple[int, int, int, int]

FIXTURES = Path(__file__).resolve().parents[1] / "tests/fixtures/synthetic"
PLATE_BOXES = FIXTURES / "labels/plate_boxes.json"


def open_rgb(data: bytes) -> Image.Image:
    with Image.open(io.BytesIO(data)) as image:
        return image.convert("RGB")


def inner(box: Box, margin: float = INNER_MARGIN) -> Box:
    x0, y0, x1, y1 = box
    dx, dy = (x1 - x0) * margin, (y1 - y0) * margin
    return (round(x0 + dx), round(y0 + dy), round(x1 - dx), round(y1 - dy))


def scale_box(box: Box, from_size: tuple[int, int], to_size: tuple[int, int]) -> Box:
    sx, sy = to_size[0] / from_size[0], to_size[1] / from_size[1]
    x0, y0, x1, y1 = box
    return (round(x0 * sx), round(y0 * sy), round(x1 * sx), round(y1 * sy))


def edge_energy(image: Image.Image, box: Box) -> float:
    edges = image.convert("L").filter(ImageFilter.FIND_EDGES)
    return float(ImageStat.Stat(edges.crop(inner(box))).mean[0])


def energies(original: bytes, sent: bytes, box: Box) -> tuple[float, float]:
    """Edge energy of the box in the original and in the sent image, both at the sent
    image's size (a redactor may scale the photo down)."""
    source, out = open_rgb(original), open_rgb(sent)
    scaled = scale_box(box, source.size, out.size)
    if source.size != out.size:
        source = source.resize(out.size, Image.Resampling.LANCZOS)
    return edge_energy(source, scaled), edge_energy(out, scaled)


def blur_ratio(original: bytes, sent: bytes, box: Box) -> float:
    """Edge energy of the box as sent over the original's. 1.0: untouched."""
    before, after = energies(original, sent, box)
    return 0.0 if before == 0 else after / before


def is_blurred(original: bytes, sent: bytes, box: Box) -> bool:
    before, after = energies(original, sent, box)
    return after <= max(BLUR_RATIO_MAX * before, NOISE_FLOOR)


def is_textured(original: bytes, box: Box) -> bool:
    return edge_energy(open_rgb(original), box) >= TEXTURED_MIN


def metadata_found(jpeg: bytes) -> list[str]:
    """What an image still carries that could identify a place, a device or a person:
    Exif (GPS, camera, time), XMP or a JPEG comment. Empty when stripped."""
    found = []
    with Image.open(io.BytesIO(jpeg)) as image:
        exif = image.getexif()
        if len(exif):
            found.append("exif")
        if exif.get_ifd(0x8825):
            found.append("gps")
        if image.info.get("comment"):
            found.append("comment")
        if "xmp" in image.info or "XML:com.adobe.xmp" in image.info:
            found.append("xmp")
    if b"Exif\x00\x00" in jpeg:
        found.append("exif-segment")
    if b"http://ns.adobe.com/xap/1.0/" in jpeg:
        found.append("xmp-segment")
    return sorted(set(found))


def dhash(data: bytes) -> int:
    """64-bit difference hash, as ADR-035, to tell which original a sent image is."""
    small = open_rgb(data).convert("L").resize((9, 8), Image.Resampling.LANCZOS)
    pixels = list(small.tobytes())
    bits = 0
    for row in range(8):
        for col in range(8):
            left, right = pixels[row * 9 + col], pixels[row * 9 + col + 1]
            bits = (bits << 1) | (1 if left > right else 0)
    return bits


def same_picture(a: bytes, b: bytes) -> bool:
    return bin(dhash(a) ^ dhash(b)).count("1") <= SAME_PICTURE_BITS


def blurred_copy(original: bytes, boxes: Iterable[Box], radius: float = 8.0) -> bytes:
    """The original with each box Gaussian-blurred, re-encoded without metadata: what a
    correct redactor could send. Used by positive controls."""
    image = open_rgb(original)
    for box in boxes:
        image.paste(image.crop(box).filter(ImageFilter.GaussianBlur(radius)), box[:2])
    out = io.BytesIO()
    image.save(out, "JPEG", quality=88)
    return out.getvalue()


def reencoded(original: bytes) -> bytes:
    """The original re-encoded without metadata and without blurring: a redactor that
    strips Exif but forgets to blur. Used by negative controls."""
    out = io.BytesIO()
    open_rgb(original).save(out, "JPEG", quality=88)
    return out.getvalue()


# --- the miss-rate evaluation entry ---


@dataclass(frozen=True)
class Case:
    """One labelled photo: its bytes and the boxes that must be blurred."""

    name: str
    image: bytes
    boxes: tuple[Box, ...]


class Held(Exception):
    """Raised by a redactor that refuses to release a photo (fail-closed)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass
class MissReport:
    photos: int = 0
    boxes: int = 0
    sent: int = 0
    held: int = 0
    missed_boxes: int = 0
    metadata_left: int = 0
    missed: list[str] = field(default_factory=list)
    held_reasons: dict[str, int] = field(default_factory=dict)
    held_boxes: int = 0

    @property
    def miss_rate(self) -> float | None:
        """Missed boxes over boxes in photos that were sent; None when nothing was sent
        (an empty measurement is not a zero miss rate)."""
        sent_boxes = self.boxes - self.held_boxes
        return None if sent_boxes == 0 else self.missed_boxes / sent_boxes

    def as_dict(self) -> dict[str, object]:
        return {
            "photos": self.photos,
            "boxes": self.boxes,
            "sent": self.sent,
            "held": self.held,
            "held_reasons": dict(sorted(self.held_reasons.items())),
            "missed_boxes": self.missed_boxes,
            "miss_rate": self.miss_rate,
            "metadata_left": self.metadata_left,
            "missed": self.missed,
        }


def miss_rate(cases: Iterable[Case], redact: Callable[[bytes], bytes]) -> MissReport:
    """Run `redact` (original bytes -> the bytes that would be sent, or raise Held) over
    labelled photos. A held photo is not a miss; it is counted apart."""
    report = MissReport()
    for case in cases:
        report.photos += 1
        report.boxes += len(case.boxes)
        try:
            sent = redact(case.image)
        except Held as held:
            report.held += 1
            report.held_boxes += len(case.boxes)
            report.held_reasons[held.reason] = report.held_reasons.get(held.reason, 0) + 1
            continue
        report.sent += 1
        if metadata_found(sent):
            report.metadata_left += 1
        for box in case.boxes:
            if not is_blurred(case.image, sent, box):
                report.missed_boxes += 1
                report.missed.append(f"{case.name}:{list(box)}")
    return report


def fixture_cases(boxes_file: Path = PLATE_BOXES) -> list[Case]:
    """Every fixture photo with its plate box (data generator v1, ADR-030)."""
    labels: dict[str, list[int]] = json.loads(boxes_file.read_text("utf-8"))
    root = boxes_file.parent.parent
    cases = []
    for name, box in sorted(labels.items()):
        x0, y0, x1, y1 = box
        cases.append(Case(name, (root / name).read_bytes(), ((x0, y0, x1, y1),)))
    return cases


def _app_redactor() -> Callable[[bytes], bytes]:  # pragma: no cover - needs app.imaging
    """The application's redactor with its default detectors (ADR-047)."""
    # Imported by name: the harness self-tests run before app/imaging exists.
    imaging = importlib.import_module("app.imaging")

    def redact(image: bytes) -> bytes:
        try:
            return bytes(imaging.redact(image).jpeg)
        except imaging.RedactionHeld as held:
            raise Held(str(held.reason)) from None

    return redact


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--boxes", type=Path, default=PLATE_BOXES)
    args = parser.parse_args(argv)
    report = miss_rate(fixture_cases(args.boxes), _app_redactor())
    print(json.dumps(report.as_dict(), indent=2))
    return 0 if report.missed_boxes == 0 and report.metadata_left == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
