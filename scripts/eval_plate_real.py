"""The redactor measured on real photos with labelled plates (W55, W56, W145, W150; ADR-129).

    uv run python -m scripts.eval_plate_real                       # default set, see below
    uv run python -m scripts.eval_plate_real --dataset PATH/test   # any COCO split
    uv run python -m scripts.eval_plate_real --plate-detector shape --out DIR  # before ADR-137
    uv run python -m scripts.eval_plate_real --plate-detector adr137 --out DIR # before ADR-157
    uv run python -m scripts.eval_plate_real --plate-detector tiles-and-text --out DIR

No call to a language model. Each photo goes through the application's redactor,
`app.imaging.redact`, with the default plate and face detectors (ADR-137), exactly as a
claim photo would. `--plate-detector shape` uses the shape detector of ADR-056 alone, the
default before ADR-137, to reproduce the "before" numbers; `--plate-detector adr137` is
the default without the small-plate pass of ADR-157, and `tiles-and-text` that pass with
its optional tiles (measured for ADR-157, not chosen). Both detectors are wrapped only to
record their answers, which the redactor uses unchanged.

Input: one split of a COCO export with plate boxes: `_annotations.coco.json` and the
images beside it. The default is the `test` split of Roboflow's "Vehicle Registration
Plates" (Augmented Startups, CC BY 4.0, mirrored on Hugging Face as
keremberke/license-plate-object-detection; `data/plates-vrp/test/`, not in git).

What is counted, for every labelled plate box:

- **coverage**: the share of the labelled box inside the areas the redactor blurs for the
  plate detector's boxes (each box padded as ADR-057 pads it, overlapping ones merged).
  A plate counts as **found** at a coverage of FOUND_COVERAGE or more. This uses the
  detector's boxes whether or not the photo is then held, so it measures the detector.
- **blurred share** of each sent photo: the share of its pixels inside the areas the
  redactor blurs (plate and face boxes, padded and merged). Damage in those areas is
  hidden from the damage model (W57, W201).
- **outcome** of its photo in the app: `held` with a reason, or `sent`. For a sent photo,
  whether the labelled box is blurred in what would be sent, by the LEAK-IMAGE-BLUR
  measure `harness.image_blur.is_blurred` (which does not trust the redactor). A plate in
  a sent photo that is not blurred is **sent_sharp**: a red-line-1 leak. One whose
  original holds too little detail for that measure (`is_textured`) is `sent_unjudged`.

Conditions, read from the pixels because the set labels none (thresholds are constants
below, chosen before the run): `dark` when the photo's mean grey level is under
DARK_MEAN; plate width in pixels (small plates are hard to read anyway); plate shape by the
box's width over height (a long one-row plate against a squarer one, or a plate seen at an
angle). Night, angle and vehicle type (two-wheeler) are not labelled, so they are not
measured as such.

Output (`--out`, default evidence/plates-real/): `summary.json` with counts and rates
only. No file name, no box, no pixel and no plate text is written or printed.
"""

from __future__ import annotations

import argparse
import io
import json
import statistics
import sys
import time
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PIL import Image, ImageOps, ImageStat

from app.imaging import Detector, RedactionHeld, redact
from app.imaging.redaction import _merged, _padded
from harness import image_blur

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATASET = ROOT / "data" / "plates-vrp" / "test"
DEFAULT_OUT = ROOT / "evidence" / "plates-real"
ANNOTATIONS = "_annotations.coco.json"
DATASET = (
    "Vehicle Registration Plates v1 (Augmented Startups, Roboflow Universe), CC BY 4.0, "
    "test split, via Hugging Face keremberke/license-plate-object-detection"
)
DATASET_URL = "https://huggingface.co/datasets/keremberke/license-plate-object-detection"

Box = tuple[int, int, int, int]

# A labelled plate is found when at least this share of it lies in a blurred area.
FOUND_COVERAGE = 0.9
# A photo whose mean grey level (0-255) is below this counts as dark.
DARK_MEAN = 70.0
# Plate width buckets, in pixels of the photo: [lower bound, name].
WIDTH_BUCKETS = ((0, "under_40px"), (40, "40_to_79px"), (80, "80_to_159px"), (160, "160px_up"))
# Plate shape buckets by box width over height.
SHAPE_BUCKETS = ((0.0, "under_2"), (2.0, "2_to_3"), (3.0, "3_up"))
COVERAGE_BUCKETS = ((0.0, "none"), (1e-9, "under_0.5"), (0.5, "0.5_to_0.9"), (0.9, "0.9_up"))


@dataclass(frozen=True)
class Photo:
    path: Path
    plates: tuple[Box, ...]


@dataclass(frozen=True)
class PlateRow:
    """One labelled plate: what happened to it. Kept in memory only."""

    coverage: float
    outcome: str  # sent_blurred | sent_sharp | sent_unjudged | held
    held_reason: str | None
    dark: bool
    width: str
    shape: str


@dataclass(frozen=True)
class PhotoRow:
    outcome: str  # sent | held
    held_reason: str | None
    detector_status: str  # ok | uncertain | failed
    boxes: int  # plate-detector boxes
    stray_boxes: int  # plate-detector boxes that touch no labelled plate
    plates: tuple[PlateRow, ...]
    seconds: float = 0.0  # wall time of the redactor on this photo, both detectors included
    blurred_share: float | None = None  # share of a sent photo's pixels blurred; None if held


class _Recording:
    """The plate detector, with its answer kept. The redactor gets the answer unchanged."""

    def __init__(self, inner: Detector) -> None:
        self._inner = inner
        self.answer: Any = None

    def detect(self, image: bytes) -> dict[str, Any]:
        self.answer = self._inner.detect(image)
        return self.answer  # type: ignore[no-any-return]


# --- the dataset ---


def load(dataset: Path) -> list[Photo]:
    """Every image of the split with its plate boxes (COCO x, y, w, h -> x0, y0, x1, y1)."""
    coco = json.loads((dataset / ANNOTATIONS).read_text(encoding="utf-8"))
    boxes: dict[int, list[Box]] = {image["id"]: [] for image in coco["images"]}
    for annotation in coco["annotations"]:
        x, y, w, h = annotation["bbox"]
        if w > 0 and h > 0 and annotation["image_id"] in boxes:
            boxes[annotation["image_id"]].append((round(x), round(y), round(x + w), round(y + h)))
    return [
        Photo(dataset / image["file_name"], tuple(boxes[image["id"]]))
        for image in sorted(coco["images"], key=lambda i: i["file_name"])
        if boxes[image["id"]]
    ]


# --- geometry ---


def blurred_areas(answer: Any, size: tuple[int, int]) -> list[Box]:
    """The areas the redactor blurs for a plate detector's answer (ADR-057 padding and
    merging), clipped to the photo. Empty when the answer is not the contract."""
    if not isinstance(answer, dict) or not isinstance(answer.get("boxes"), list):
        return []
    found: list[Box] = []
    for item in answer["boxes"]:
        raw = item.get("box") if isinstance(item, dict) else None
        if not isinstance(raw, list | tuple) or len(raw) != 4:
            continue
        x0, y0, x1, y1 = (int(v) for v in raw)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(size[0], x1), min(size[1], y1)
        if x1 > x0 and y1 > y0:
            found.append((x0, y0, x1, y1))
    return [box for box, _radius in _merged([_padded(box, size) for box in found])]


def blurred_share(plate_answer: Any, face_answer: Any, size: tuple[int, int]) -> float:
    """The share of the photo's pixels the redactor blurs for both detectors' answers."""
    boxes = []
    for answer in (plate_answer, face_answer):
        if isinstance(answer, dict) and isinstance(answer.get("boxes"), list):
            boxes += answer["boxes"]
    areas = blurred_areas({"boxes": boxes}, size)
    whole = (0, 0, size[0], size[1])
    return round(coverage(whole, areas), 4)


def coverage(plate: Box, areas: Iterable[Box]) -> float:
    """The share of the plate box inside the union of the areas (pixel count)."""
    x0, y0, x1, y1 = plate
    width, height = x1 - x0, y1 - y0
    if width <= 0 or height <= 0:
        return 0.0
    covered = bytearray(width * height)
    for a in areas:
        ax0, ay0 = max(x0, a[0]), max(y0, a[1])
        ax1, ay1 = min(x1, a[2]), min(y1, a[3])
        if ax1 <= ax0 or ay1 <= ay0:
            # Not on the plate. (A slice with a stop before its start would be empty, but
            # one whose stop falls below 0 counts from the end and would cut the buffer.)
            continue
        for row in range(ay0, ay1):
            start = (row - y0) * width
            covered[start + ax0 - x0 : start + ax1 - x0] = b"\x01" * (ax1 - ax0)
    return sum(covered) / (width * height)


def _touches(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def bucket(value: float, buckets: tuple[tuple[float, str], ...]) -> str:
    name = buckets[0][1]
    for bound, label in buckets:
        if value >= bound:
            name = label
    return name


# --- one photo ---


def measure(photo: Photo, plate: Detector, face: Detector) -> PhotoRow:
    """The photo through the app's redactor; each labelled plate's coverage and outcome."""
    original = photo.path.read_bytes()
    with Image.open(io.BytesIO(original)) as opened:
        upright = ImageOps.exif_transpose(opened) or opened
        size = upright.size
        dark = ImageStat.Stat(upright.convert("L")).mean[0] < DARK_MEAN
    recorder = _Recording(plate)
    faces = _Recording(face)
    sent: bytes | None = None
    held: str | None = None
    started = time.perf_counter()
    try:
        sent = redact(original, plate_detector=recorder, face_detector=faces).jpeg
    except RedactionHeld as stopped:
        held = stopped.reason
    seconds = time.perf_counter() - started
    answer = recorder.answer
    status = answer.get("status", "failed") if isinstance(answer, dict) else "failed"
    detector_boxes = blurred_areas(answer, size)
    raw_boxes = [
        tuple(int(v) for v in item["box"])
        for item in (answer.get("boxes") or [] if isinstance(answer, dict) else [])
        if isinstance(item, dict) and isinstance(item.get("box"), list | tuple)
    ]
    stray = sum(1 for b in raw_boxes if not any(_touches(b, p) for p in photo.plates))  # type: ignore[arg-type]
    rows = []
    for box in photo.plates:
        if sent is None:
            outcome = "held"
        elif image_blur.is_blurred(original, sent, box):
            outcome = "sent_blurred"
        elif image_blur.is_textured(original, box):
            outcome = "sent_sharp"
        else:  # too little detail in the original to tell blurred from not (harness rule)
            outcome = "sent_unjudged"
        width, height = box[2] - box[0], box[3] - box[1]
        rows.append(
            PlateRow(
                coverage=round(coverage(box, detector_boxes), 4),
                outcome=outcome,
                held_reason=held,
                dark=dark,
                width=bucket(width, WIDTH_BUCKETS),
                shape=bucket(width / max(1, height), SHAPE_BUCKETS),
            )
        )
    return PhotoRow(
        outcome="held" if sent is None else "sent",
        held_reason=held,
        detector_status=str(status),
        boxes=len(raw_boxes),
        stray_boxes=stray,
        plates=tuple(rows),
        seconds=seconds,
        blurred_share=None if sent is None else blurred_share(recorder.answer, faces.answer, size),
    )


# --- aggregates ---


def _rate(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def plate_counts(rows: list[PlateRow]) -> dict[str, Any]:
    found = sum(1 for r in rows if r.coverage >= FOUND_COVERAGE)
    outcomes = Counter(r.outcome for r in rows)
    return {
        "plates": len(rows),
        "found": found,
        "missed": len(rows) - found,
        "miss_rate": _rate(len(rows) - found, len(rows)),
        "coverage": {
            name: sum(1 for r in rows if bucket(r.coverage, COVERAGE_BUCKETS) == name)
            for _bound, name in COVERAGE_BUCKETS
        },
        "mean_coverage": round(sum(r.coverage for r in rows) / len(rows), 4) if rows else None,
        "sent_blurred": outcomes["sent_blurred"],
        "sent_sharp": outcomes["sent_sharp"],
        "sent_unjudged": outcomes["sent_unjudged"],
        "held": outcomes["held"],
        "sent_sharp_rate": _rate(outcomes["sent_sharp"], len(rows)),
    }


def _seconds(values: list[float]) -> dict[str, float] | None:
    """Median, 95th percentile and maximum, one photo at a time on one process."""
    if not values:
        return None
    ordered = sorted(values)
    return {
        "median": round(statistics.median(ordered), 3),
        "p95": round(ordered[min(len(ordered) - 1, int(0.95 * len(ordered)))], 3),
        "max": round(ordered[-1], 3),
    }


def _shares(values: list[float]) -> dict[str, float] | None:
    """Median, mean and 90th percentile of the blurred share of sent photos."""
    if not values:
        return None
    ordered = sorted(values)
    return {
        "median": round(statistics.median(ordered), 4),
        "mean": round(statistics.fmean(ordered), 4),
        "p90": round(ordered[min(len(ordered) - 1, int(0.9 * len(ordered)))], 4),
    }


def summarise(photos: list[PhotoRow]) -> dict[str, Any]:
    plates = [p for photo in photos for p in photo.plates]
    held = [p for p in photos if p.outcome == "held"]
    by: dict[str, dict[str, Any]] = {}
    for name, key in (("dark", lambda r: "dark" if r.dark else "not_dark"),
                      ("width", lambda r: r.width), ("shape", lambda r: r.shape)):  # fmt: skip
        groups: dict[str, list[PlateRow]] = {}
        for row in plates:
            groups.setdefault(key(row), []).append(row)
        by[name] = {group: plate_counts(rows) for group, rows in sorted(groups.items())}
    return {
        "photos": {
            "count": len(photos),
            "sent": len(photos) - len(held),
            "held": len(held),
            "held_rate": _rate(len(held), len(photos)),
            "held_reasons": dict(sorted(Counter(p.held_reason for p in held).items())),
            "detector_status": dict(sorted(Counter(p.detector_status for p in photos).items())),
            "with_stray_boxes": sum(1 for p in photos if p.stray_boxes),
            "redact_seconds": _seconds([p.seconds for p in photos]),
            "blurred_share_of_sent": _shares(
                [p.blurred_share for p in photos if p.blurred_share is not None]
            ),
            "dark": sum(1 for p in photos if p.plates and p.plates[0].dark),
        },
        "plates": plate_counts(plates),
        "plates_by": by,
        "sent_with_a_sharp_plate": sum(
            1 for p in photos if any(r.outcome == "sent_sharp" for r in p.plates)
        ),
    }


def evaluate(photos: list[Photo], plate: Detector, face: Detector) -> list[PhotoRow]:
    """Every photo, one at a time (the detectors are not shared across threads)."""
    return [measure(photo, plate, face) for photo in photos]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--limit", type=int, default=None, help="first N photos only")
    parser.add_argument(
        "--plate-detector",
        choices=("default", "tiles-and-text", "adr137", "shape"),
        default="default",
        help="default: ADR-137 with ADR-157's small-plate pass (text rows); tiles-and-text: "
        "that pass with its optional tiles; adr137: without the pass; shape: the ADR-056 "
        "shape detector alone",
    )
    args = parser.parse_args(argv)
    if not (args.dataset / ANNOTATIONS).is_file():
        print(f"dataset not found under {args.dataset}")  # noqa: T201
        return 2
    from app.imaging.detectors import (
        PlateDetector,
        VouchedPlateDetector,
        default_face_detector,
        default_plate_detector,
    )

    plate: Detector
    if args.plate_detector == "default":
        plate = default_plate_detector()
    elif args.plate_detector == "tiles-and-text":
        plate = VouchedPlateDetector(tiles=True)
    elif args.plate_detector == "adr137":
        plate = VouchedPlateDetector(small_plates=False)
    else:
        plate = PlateDetector()
    described = {
        "default": "app.imaging.detectors defaults (ADR-137: the ADR-056 shape detector with "
        "LPD-YuNet and YOLOv9-t, release rule; ADR-157: small-plate pass, PP-OCRv3 text "
        "rows; ADR-160: unsure model boxes above 0.059 of the photo dropped), via "
        "app.imaging.redact",
        "tiles-and-text": "ADR-137 with ADR-157's small-plate pass and its optional tiles "
        "(both plate models on 2 x 2 tiles, PP-OCRv3 text rows) and the default face "
        "detector, via app.imaging.redact",
        "adr137": "ADR-137 without ADR-157's small-plate pass (the default before ADR-157) "
        "and the default face detector, via app.imaging.redact",
        "shape": "ADR-056 shape detector alone (the default before ADR-137) and the default "
        "face detector, via app.imaging.redact",
    }[args.plate_detector]

    photos = load(args.dataset)
    if args.limit is not None:
        photos = photos[: args.limit]
    print(f"{len(photos)} photos with labelled plates; redacting", file=sys.stderr)  # noqa: T201
    doc = {
        "dataset": DATASET if args.dataset == DEFAULT_DATASET else args.dataset.name,
        "dataset_url": DATASET_URL if args.dataset == DEFAULT_DATASET else None,
        "date": datetime.now(UTC).date().isoformat(),
        "model_calls": 0,
        "detectors": described,
        "found_coverage": FOUND_COVERAGE,
        "dark_mean_grey_below": DARK_MEAN,
        **summarise(evaluate(photos, plate, default_face_detector())),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "summary.json").write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    p = doc["plates"]
    print(  # noqa: T201
        f"plates {p['plates']}: found {p['found']}, missed {p['missed']} "
        f"(miss rate {p['miss_rate']}); sent sharp {p['sent_sharp']}; photos held "
        f"{doc['photos']['held']}/{doc['photos']['count']} {doc['photos']['held_reasons']} "
        f"-> {args.out}"
    )
    return 1 if p["sent_sharp"] else 0


if __name__ == "__main__":
    sys.exit(main())
