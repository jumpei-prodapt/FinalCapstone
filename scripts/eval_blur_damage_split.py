"""Where the redactor's blur on damage photos comes from, by detector (W201; ADR-137, ADR-157).

    uv run python -m scripts.eval_blur_damage_split

No call to a language model. Same photos and masks as `scripts/eval_blur_damage.py` (the
test and valid splits of Car Damages Kaggle v1, polygons rasterised), with the plate
detector of ADR-137 (no small-plate pass). The blur areas are computed for each source on
its own: the shape detector of ADR-056, the two plate models (every box the ADR-137
detector reports that is not a shape box), the face detector, and all together.

Output: evidence/plates-real/blur-on-damage/by-detector.json, counts and rates only.
"""

from __future__ import annotations

import json
import statistics
import sys
from datetime import UTC, datetime
from typing import Any

from app.imaging.redaction import _decoded, _png
from scripts import eval_blur_damage as ev

OUT = ev.DEFAULT_OUT / "by-detector.json"
SOURCES = ("shape", "plate_models", "face", "all")


def main() -> int:
    from app.imaging.detectors import PlateDetector, VouchedPlateDetector, default_face_detector

    items = ev.load(ev.DEFAULT_DATASET)
    shape, plate, face = (
        PlateDetector(),
        VouchedPlateDetector(small_plates=False),
        default_face_detector(),
    )
    shares: dict[str, list[float]] = {k: [] for k in SOURCES}
    hidden = {k: 0 for k in SOURCES}
    damage_total = 0
    for path, labels in items:
        picture = _decoded(path.read_bytes())
        shown, size = _png(picture), picture.size
        a_shape, a_plate, a_face = shape.detect(shown), plate.detect(shown), face.detect(shown)
        shape_boxes = {tuple(b["box"]) for b in a_shape["boxes"]}
        a_models = {"boxes": [b for b in a_plate["boxes"] if tuple(b["box"]) not in shape_boxes]}
        answers: dict[str, list[Any]] = {
            "shape": [a_shape],
            "plate_models": [a_models],
            "face": [a_face],
            "all": [a_plate, a_face],
        }
        damage = ev.damage_mask(labels, size)
        damage_total += int(damage.sum())
        for key in SOURCES:
            mask = ev.blurred_mask(answers[key], size)
            shares[key].append(float(mask.mean()))
            hidden[key] += int((mask & damage).sum())
    doc = {
        "dataset": ev.DATASET,
        "date": datetime.now(UTC).date().isoformat(),
        "model_calls": 0,
        "plate_detector": "adr137 (no small-plate pass)",
        "photos": len(items),
        "by_source": {
            key: {
                "blurred_share_median": round(statistics.median(shares[key]), 4),
                "blurred_share_mean": round(statistics.fmean(shares[key]), 4),
                "damage_pixels_blurred_share": round(hidden[key] / damage_total, 4),
            }
            for key in SOURCES
        },
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(doc["by_source"]))  # noqa: T201
    return 0


if __name__ == "__main__":
    sys.exit(main())
