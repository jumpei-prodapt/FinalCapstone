"""How much labelled damage the redactor's blur covers (W57, W201; ADR-137, ADR-155).

    uv run python -m scripts.eval_blur_damage                          # the default detector
    uv run python -m scripts.eval_blur_damage --plate-detector adr137  # before ADR-155
    uv run python -m scripts.eval_blur_damage --plate-detector tiles-and-text  # not chosen

No call to a language model. Each photo goes to the application's default plate and face
detectors, on the same clean PNG the redactor shows them (`app.imaging.redaction`), and
the areas the redactor would blur for their boxes (ADR-057 padding, overlapping areas
merged) are compared with the photo's labelled damage polygons. This is the cost side of
the plate blur: damage inside a blurred area is hidden from the damage model.

The areas are measured whatever the redactor then decides: most of these photos are
close-ups with no plate in view, which the app holds (`image_plate_not_found`), so this
counts what would be hidden if the photo were sent (as `--accept-no-plate` does in
`scripts/eval_damage_public.py`, ADR-118). The strict outcome is counted too.

Input: the `test` and `valid` splits of Roboflow's "Car Damages Kaggle v1" (CC BY 4.0,
`data/Car Damages Kaggle.v1i.coco-segmentation/`, not in git), polygons rasterised; an
annotation without a polygon counts by its box.

Output (`--out`, default evidence/plates-real/blur-on-damage/<detector>.json): counts and
rates only. No file name, no box and no pixel is written or printed.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

from app.imaging.redaction import _decoded, _merged, _padded, _png

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATASET = ROOT / "data" / "Car Damages Kaggle.v1i.coco-segmentation"
DEFAULT_OUT = ROOT / "evidence" / "plates-real" / "blur-on-damage"
SPLITS = ("test", "valid")
ANNOTATIONS = "_annotations.coco.json"
DATASET = "Car Damages Kaggle v1 (Roboflow Universe), CC BY 4.0, test and valid splits"
# A photo counts as "damage largely hidden" when at least this share of its damage is blurred.
LARGELY_HIDDEN = 0.5


def damage_mask(annotations: list[dict[str, Any]], size: tuple[int, int]) -> Any:
    """The labelled damage of one photo as a boolean mask (polygons, else boxes)."""
    canvas = Image.new("1", size, 0)
    draw = ImageDraw.Draw(canvas)
    for annotation in annotations:
        polygons = annotation.get("segmentation")
        if isinstance(polygons, list) and polygons and isinstance(polygons[0], list):
            for polygon in polygons:
                if len(polygon) >= 6:
                    draw.polygon([float(v) for v in polygon], fill=1)
        else:
            x, y, w, h = annotation["bbox"]
            draw.rectangle([x, y, x + w, y + h], fill=1)
    return np.asarray(canvas, dtype=bool)


def blurred_mask(answers: list[Any], size: tuple[int, int]) -> Any:
    """The areas the redactor blurs for the detectors' boxes, as a boolean mask."""
    width, height = size
    boxes = []
    for answer in answers:
        for item in answer.get("boxes", []) if isinstance(answer, dict) else []:
            x0, y0, x1, y1 = (int(v) for v in item["box"])
            x0, y0, x1, y1 = max(0, x0), max(0, y0), min(width, x1), min(height, y1)
            if x1 > x0 and y1 > y0:
                boxes.append((x0, y0, x1, y1))
    mask = np.zeros((height, width), dtype=bool)
    for (x0, y0, x1, y1), _radius in _merged([_padded(box, size) for box in boxes]):
        mask[y0:y1, x0:x1] = True
    return mask


def strict_outcome(answer: Any) -> str:
    """What the redactor would decide from the plate detector's answer alone."""
    if not isinstance(answer, dict) or answer.get("status") != "ok":
        return "held:image_detection_uncertain"
    return "sent" if answer.get("boxes") else "held:image_plate_not_found"


def measure(path: Path, annotations: list[dict[str, Any]], plate: Any, face: Any) -> dict[str, Any]:
    picture = _decoded(path.read_bytes())
    shown = _png(picture)
    started = time.perf_counter()
    plate_answer = plate.detect(shown)
    seconds = time.perf_counter() - started
    face_answer = face.detect(shown)
    blurred = blurred_mask([plate_answer, face_answer], picture.size)
    damage = damage_mask(annotations, picture.size)
    return {
        "blurred_share": float(blurred.mean()),
        "damage_px": int(damage.sum()),
        "damage_blurred_px": int((damage & blurred).sum()),
        "outcome": strict_outcome(plate_answer),
        "plate_seconds": seconds,
    }


def _hidden(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Blur and hidden damage over the photos the app would send as it is (strict)."""
    damage = sum(r["damage_px"] for r in rows)
    shares = sorted(r["blurred_share"] for r in rows)
    return {
        "photos": len(rows),
        "blurred_share_median": round(statistics.median(shares), 4) if shares else None,
        "damage_pixels_blurred_share": (
            round(sum(r["damage_blurred_px"] for r in rows) / damage, 4) if damage else None
        ),
        "photos_with_damage_largely_hidden": sum(
            1
            for r in rows
            if r["damage_px"] and r["damage_blurred_px"] >= LARGELY_HIDDEN * r["damage_px"]
        ),
    }


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    damage = sum(r["damage_px"] for r in rows)
    hidden = sum(r["damage_blurred_px"] for r in rows)
    with_damage = [r for r in rows if r["damage_px"]]
    shares = sorted(r["blurred_share"] for r in rows)
    seconds = sorted(r["plate_seconds"] for r in rows)

    def at(values: list[float], q: float) -> float:
        return values[min(len(values) - 1, int(q * len(values)))]

    return {
        "photos": len(rows),
        "blurred_share": {
            "median": round(statistics.median(shares), 4),
            "mean": round(statistics.fmean(shares), 4),
            "p90": round(at(shares, 0.9), 4),
        },
        "photos_with_any_blur": sum(1 for r in rows if r["blurred_share"] > 0),
        "damage_pixels_blurred_share": round(hidden / damage, 4) if damage else None,
        "photos_with_damage_touched": sum(1 for r in with_damage if r["damage_blurred_px"]),
        "photos_with_damage_largely_hidden": sum(
            1 for r in with_damage if r["damage_blurred_px"] >= LARGELY_HIDDEN * r["damage_px"]
        ),
        "strict_outcome": dict(sorted(Counter(r["outcome"] for r in rows).items())),
        "sent_only": _hidden([r for r in rows if r["outcome"] == "sent"]),
        "plate_detector_seconds": {
            "median": round(statistics.median(seconds), 3),
            "p95": round(at(seconds, 0.95), 3),
            "max": round(seconds[-1], 3),
        },
    }


def load(dataset: Path) -> list[tuple[Path, list[dict[str, Any]]]]:
    items = []
    for split in SPLITS:
        coco = json.loads((dataset / split / ANNOTATIONS).read_text(encoding="utf-8"))
        by_image: dict[int, list[dict[str, Any]]] = {}
        for annotation in coco["annotations"]:
            by_image.setdefault(annotation["image_id"], []).append(annotation)
        for image in sorted(coco["images"], key=lambda i: i["file_name"]):
            items.append((dataset / split / image["file_name"], by_image.get(image["id"], [])))
    return items


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument(
        "--plate-detector", choices=("default", "tiles-and-text", "adr137"), default="default"
    )
    args = parser.parse_args(argv)
    if not all((args.dataset / s / ANNOTATIONS).is_file() for s in SPLITS):
        print(f"dataset not found under {args.dataset}")  # noqa: T201
        return 2
    from app.imaging.detectors import (
        VouchedPlateDetector,
        default_face_detector,
        default_plate_detector,
    )

    plate = {
        "default": default_plate_detector(),
        "tiles-and-text": VouchedPlateDetector(tiles=True),
        "adr137": VouchedPlateDetector(small_plates=False),
    }[args.plate_detector]
    items = load(args.dataset)
    print(f"{len(items)} photos; detecting", file=sys.stderr)  # noqa: T201
    rows = [
        measure(path, annotations, plate, default_face_detector()) for path, annotations in items
    ]
    doc = {
        "dataset": DATASET,
        "date": datetime.now(UTC).date().isoformat(),
        "model_calls": 0,
        "plate_detector": args.plate_detector,
        **summarise(rows),
    }
    args.out.mkdir(parents=True, exist_ok=True)
    out = args.out / f"{args.plate_detector}.json"
    out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    print(  # noqa: T201
        f"blurred share median {doc['blurred_share']['median']}, damage pixels blurred "
        f"{doc['damage_pixels_blurred_share']}, photos with damage largely hidden "
        f"{doc['photos_with_damage_largely_hidden']}/{len(rows)} -> {out}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
