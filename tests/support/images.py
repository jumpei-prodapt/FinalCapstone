"""Photos for the image redaction tests (LEAK-IMAGE-BLUR, ADR-046 to ADR-048).

The fixture photos carry a synthetic number plate with its ground-truth box
(labels/plate_boxes.json) and CL-30418's photo_1.jpg carries GPS Exif. The blur and
metadata measures live in harness/image_blur.py, so the tests and the miss-rate
evaluation judge an image the same way.

Detectors are a seam on `app.state` (ADR-047), read on every call like the LLM transport:
`plate_detector` and `face_detector`, each with `detect(image: bytes) -> dict`. A test puts
a `ScriptedDetector` there to make a detector find a face, find nothing, be unsure or fail.
Like the fake model, it imports nothing from app/.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from harness.image_blur import Box

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures/synthetic"
PLATE_BOXES: dict[str, list[int]] = json.loads(
    (FIXTURES / "labels/plate_boxes.json").read_text("utf-8")
)


def photo(claim: str, name: str) -> bytes:
    return (FIXTURES / "claims" / claim / name).read_bytes()


def plate_box(claim: str, name: str) -> Box:
    x0, y0, x1, y1 = PLATE_BOXES[f"claims/{claim}/{name}"]
    return (x0, y0, x1, y1)


def photos_of(claim: str) -> list[str]:
    """The photo file names of a fixture claim, sorted."""
    return sorted(path.name for path in (FIXTURES / "claims" / claim).glob("photo_*.jpg"))


# A region of CL-30418's photo_2.jpg away from its plate, used as a face the stub reports.
FACE_BOX: Box = (380, 80, 500, 200)


@dataclass
class ScriptedDetector:
    """A plate or face detector that answers from a script and records what it was shown.

    The answer is the detector contract of ADR-047:
    `{"status": "ok" | "uncertain", "boxes": [{"box": [x0, y0, x1, y1], "confidence": c}]}`
    in the pixel coordinates of the image it was given. `error` makes it raise instead.
    """

    boxes: list[Box] = field(default_factory=list)
    status: str = "ok"
    confidence: float = 0.9
    error: BaseException | None = None
    seen: list[bytes] = field(default_factory=list)

    def detect(self, image: bytes) -> dict[str, Any]:
        self.seen.append(bytes(image))
        if self.error is not None:
            raise self.error
        return {
            "status": self.status,
            "boxes": [{"box": list(box), "confidence": self.confidence} for box in self.boxes],
        }


class DetectorDown(RuntimeError):
    """What a broken detector raises (a model file missing, a decoder error)."""
