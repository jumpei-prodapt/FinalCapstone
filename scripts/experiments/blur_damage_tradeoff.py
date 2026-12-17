"""How each way of blurring trades damage judgment against plates sent sharp (W201, W287).

    python -m scripts.experiments.blur_damage_tradeoff offline     no model: blur, holds, plates
    python -m scripts.experiments.blur_damage_tradeoff send --pattern P1 --rep 1 [--fake]
    python -m scripts.experiments.blur_damage_tradeoff report      the tables of evidence

Run from the root of a checkout that has the redactor under test (in the sandbox, the
read-only worktree of `task/small-plates`, ADR-137 plus the text-row pass of PR #100, now PR #102).
The app's code is not changed: each pattern is a set of experiment parameters, applied in
this process only (`applied`) by setting the detector module's thresholds and, for
pattern P3, the redactor's box merge. Everything else is the app's own image path:
`app.imaging.redact` (decode, detect, pad, blur, scale, a new JPEG without Exif), then
`app.damage._assess` through the LLM gateway (purpose `damage`), as
`scripts/eval_damage_public.py` runs it.

Patterns (the thresholds of P2 and the caps of P4 were fixed before any model call):

- P1  as it is: ADR-137 (blur LPD-YuNet boxes from 0.1, YOLOv9-t from 0.05) and the
      text-row pass of PR #100 (now PR #102).
- P2a higher blur thresholds for the plate-model boxes: LPD 0.3, YOLO 0.2.
- P2b higher still: LPD 0.5, YOLO 0.4.
- P3  overlapping boxes blurred one by one, each with its own radius, not merged into
      their bounding box.
- P4a a cap on a plate-model box's area: the 99th percentile of the labelled plates' area
      share on the plate set's valid split (the test split is not used to choose it).
- P4b the same at the 95th percentile.
- P6  P2a, P3 and P4a together.
- "No blur" (pattern 5) is not sent: no unblurred photo goes to a model. Its upper bound is
  read on the photos where no detector finds any candidate at any threshold (the plate
  models' own floors, every text row, every shape candidate, every face), which every
  pattern sends unblurred anyway.

Which photos are sent: the photos pattern P1 releases under ADR-118's evaluation rule
(`--accept-no-plate`: sent as the app sends them, or held only because no plate was
found), each blurred as the pattern blurs it, when the pattern releases it too. A photo
the app holds as uncertain is never sent, by any pattern. So every pattern is scored on
the same photos, and the photos a pattern alone would release are counted, not sent.

Plates sent sharp: `scripts.eval_plate_real` on the plate set's test split under each
pattern (no model). Any plate sent sharp is a red-line-1 failure of that pattern.

Damage judgment: `scripts.eval_damage_public.metrics` (ADR-128 mapping, micro precision
and recall over five types), on the photos every pattern sent.

Outputs (--out, default runs/ beside this file's checkout, or BD_OUT): numbers, codes and
photo positions in the sorted list only; no file name, box, pixel, plate text or model
text. The ledger adds up rupees from the gateway's `llm.usage` records across runs and
refuses a call past the cap.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import logging
import os
import statistics
import subprocess
import sys
import threading
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

ROOT = Path.cwd()
DEFAULT_OUT = Path(os.environ.get("BD_OUT", str(ROOT / "runs")))
DAMAGE_SET = ROOT / "data" / "Car Damages Kaggle.v1i.coco-segmentation"
PLATE_SET = ROOT / "data" / "plates-vrp"
ANNOTATIONS = "_annotations.coco.json"
DAMAGE_SPLITS = ("test", "valid")

# --- price and cap (as scripts/eval_damage_public.py and the ADR-001 comparison) ---

USD_INR = Decimal("92.7024")  # docs/business-case.md, RBI reference rate of 2026-12-11
PRICE_USD_PER_M = {"in": Decimal("0.10"), "cached": Decimal("0.01"), "out": Decimal("0.50")}
CAP_INR = Decimal("300")  # the owner's cap for this experiment, every run included
ESTIMATE_MARGIN = Decimal("1.5")

# --- the patterns ---

# Percentiles of the labelled plates' area share (valid split) that P4a and P4b cap at.
CAP_PERCENTILES = {"P4a": 0.99, "P4b": 0.95}


@dataclass(frozen=True)
class Pattern:
    name: str
    lpd_blur_min: float | None = None  # None: the app's value
    yolo_blur_min: float | None = None
    merge: bool = True  # False: each padded box blurred on its own (P3)
    cap_percentile: float | None = None  # P4: cap a model box's area at this percentile
    note: str = ""


PATTERNS: dict[str, Pattern] = {
    p.name: p
    for p in (
        Pattern("P1", note="ADR-137 + text rows (PR #100), as it is"),
        Pattern("P2a", 0.3, 0.2, note="plate-model blur from LPD 0.3 / YOLO 0.2"),
        Pattern("P2b", 0.5, 0.4, note="plate-model blur from LPD 0.5 / YOLO 0.4"),
        Pattern("P3", merge=False, note="overlapping boxes blurred one by one"),
        Pattern("P4a", cap_percentile=0.99, note="model box area cap, valid p99"),
        Pattern("P4b", cap_percentile=0.95, note="model box area cap, valid p95"),
        Pattern("P6", 0.3, 0.2, False, 0.99, note="P2a + P3 + P4a"),
    )
}


def separate(boxes: Sequence[tuple[Any, float]]) -> list[tuple[Any, float]]:
    """The redactor's boxes left as they are: each blurred on its own (P3)."""
    return list(boxes)


def percentile(values: Sequence[float], q: float) -> float:
    """The value at share q of the sorted values (nearest rank below, as the plate eval)."""
    ordered = sorted(values)
    if not ordered:
        raise ValueError("no values")
    return ordered[min(len(ordered) - 1, int(q * (len(ordered) - 1)))]


def plate_area_shares(split: Path) -> list[float]:
    """Each labelled plate's area over its photo's, from the COCO file alone."""
    coco = json.loads((split / ANNOTATIONS).read_text(encoding="utf-8"))
    sizes = {i["id"]: i["width"] * i["height"] for i in coco["images"]}
    return [
        a["bbox"][2] * a["bbox"][3] / sizes[a["image_id"]]
        for a in coco["annotations"]
        if a["bbox"][2] > 0 and a["bbox"][3] > 0 and sizes.get(a["image_id"])
    ]


def caps_from_valid(shares: Sequence[float]) -> dict[str, float]:
    """P4's caps: the percentiles of the valid split's plate area shares, rounded up to
    the next 0.001 so a plate at the percentile itself stays under the cap."""
    return {
        name: float(Decimal(str(percentile(shares, q))).quantize(Decimal("0.001"), "ROUND_UP"))
        for name, q in CAP_PERCENTILES.items()
    }


@contextmanager
def applied(pattern: Pattern, caps: dict[str, float] | None = None) -> Iterator[None]:
    """The pattern's parameters set on the app's modules for this process, then put back.
    Only module attributes the redactor reads at call time are set; no code is changed."""
    from app.imaging import detectors, redaction

    plate_eval = sys.modules.get("scripts.eval_plate_real")
    saved: list[tuple[Any, str, Any]] = []

    def put(module: Any, name: str, value: Any) -> None:
        saved.append((module, name, getattr(module, name)))
        setattr(module, name, value)

    try:
        if pattern.lpd_blur_min is not None:
            put(detectors, "LPD_BLUR_MIN", pattern.lpd_blur_min)
        if pattern.yolo_blur_min is not None:
            put(detectors, "YOLO_BLUR_MIN", pattern.yolo_blur_min)
        if pattern.cap_percentile is not None:
            name = next(k for k, q in CAP_PERCENTILES.items() if q == pattern.cap_percentile)
            if not caps or name not in caps:
                raise ValueError("pattern needs the caps from the valid split")
            put(detectors, "MODEL_BOX_MAX_AREA_SHARE", caps[name])
        if not pattern.merge:
            put(redaction, "_merged", separate)
            if plate_eval is not None:
                put(plate_eval, "_merged", separate)
        yield
    finally:
        for module, name, value in reversed(saved):
            setattr(module, name, value)


# --- the detectors, with their raw answers kept per photo ---


def _key(data: Any) -> bytes:
    if isinstance(data, bytes | bytearray):
        return hashlib.sha256(bytes(data)).digest()
    return hashlib.sha256(data.tobytes() + repr(data.shape).encode()).digest()


class Cached:
    """A detector or model function whose answer for the same input is computed once.
    The models are deterministic, so the answer is the one the app would get; the cache
    only saves time when the same photo is redacted under several patterns."""

    def __init__(self, inner: Callable[[Any], Any], keep: bool = True) -> None:
        self._inner = inner
        self._keep = keep  # False: every call runs the model (for timing)
        self._answers: dict[bytes, Any] = {}
        self.last: Any = None

    def __call__(self, data: Any) -> Any:
        if not self._keep:
            self.last = self._inner(data)
            return self.last
        key = _key(data)
        if key not in self._answers:
            self._answers[key] = self._inner(data)
        self.last = self._answers[key]
        return self.last

    def detect(self, data: bytes) -> Any:  # the detector contract (ADR-047)
        return self(data)


@dataclass
class Detectors:
    plate: Any
    face: Any
    shape: Cached
    lpd: Cached
    yolo: Cached
    text: Cached
    face_cache: Cached


def build_detectors(keep: bool = True) -> Detectors:
    import inspect

    from app.imaging import plate_models
    from app.imaging.detectors import PlateDetector, VouchedPlateDetector, default_face_detector

    shape = Cached(PlateDetector().detect, keep)
    lpd, yolo = Cached(plate_models.lpd_yunet, keep), Cached(plate_models.yolo_plates, keep)
    # The text-row pass (PR #100, now PR #102) exists only where the redactor under test has it.
    rows = getattr(plate_models, "text_rows", None)
    text = Cached(rows if rows is not None else lambda _rgb: [], keep)
    face = Cached(default_face_detector().detect, keep)
    kwargs: dict[str, Any] = {"shape": shape, "lpd": lpd, "yolo": yolo}
    if "text" in inspect.signature(VouchedPlateDetector).parameters:
        kwargs["text"] = text
    plate = VouchedPlateDetector(**kwargs)
    return Detectors(plate, face, shape, lpd, yolo, text, face)


# --- single detectors against the stack (owner's request, 2026-12-17) ---

# Each arm is one plate detector alone, or the stack, under one rule fixed before measuring:
# blur every box at or above the detector's existing blur threshold (ADR-137; text rows
# with ADR-157's width limit), and release the photo only when that detector itself vouches
# (its existing vouch threshold; the shape detector's own "ok"). Otherwise held, as the
# redactor holds: "uncertain" when it found something but did not vouch, "no plate" when it
# found nothing. Faces stay on in every arm (they are not plate detectors).
# The text rows never vouch in the app; alone, a row they blur counts as their vouch (as a
# stable candidate does for the shape detector). "Never vouches" would hold every photo.
# The leave-one-out arms (PM's request, 2026-12-17): the stack itself, with one of its four
# parts answering nothing (the shape detector "ok" with no box, a model or the text rows no
# box). Same release rule as the stack; what is left of it decides.
ABLATIONS = ("no_shape", "no_lpd", "no_yolo", "no_text")
SINGLE_ARMS = ("shape", "lpd", "yolo", "text", "lpd_yolo", "stack")
ARMS = (*SINGLE_ARMS, *ABLATIONS)


def _nothing(_rgb: Any) -> list[Any]:
    return []


def _shape_nothing(_image: bytes) -> dict[str, Any]:
    return {"status": "ok", "boxes": []}


class _ShapeNothing:
    detect = staticmethod(_shape_nothing)


def ablated(name: str, det: Detectors) -> Any:
    """The stack without one part: VouchedPlateDetector on the same cached models, with the
    named part replaced by one that finds nothing."""
    from app.imaging.detectors import VouchedPlateDetector

    if name not in ABLATIONS:
        raise ValueError("unknown ablation")
    parts: dict[str, Any] = {"shape": det.shape, "lpd": det.lpd, "yolo": det.yolo, "text": det.text}
    parts[name.removeprefix("no_")] = _ShapeNothing() if name == "no_shape" else _nothing
    if not has_text_rows():
        del parts["text"]  # a redactor without the text-row pass: no_text is the stack
    return VouchedPlateDetector(**parts)


def has_text_rows() -> bool:
    """Whether the redactor under test has the text-row pass (PR #102)."""
    import inspect

    from app.imaging.detectors import VouchedPlateDetector

    return "text" in inspect.signature(VouchedPlateDetector).parameters


def arm_answer(
    parts: Sequence[tuple[Sequence[Any], float]],
    width: int,
    height: int,
    vouch_min: float | None,
    plate_like: bool = True,
) -> dict[str, Any]:
    """One model arm's answer in the detector contract: the boxes of each part (found,
    blur floor) at or above its floor, and "ok" only when a box vouches. With plate_like,
    the boxes are first kept to a plate's geometry, as the stack keeps them; vouch_min
    None means any blurred box vouches (the text rows alone)."""
    from app.imaging.detectors import _answer, _plate_like, _whole

    kept: list[Any] = []
    boxes: list[tuple[list[int], float]] = []
    for found, floor in parts:
        like = _plate_like(list(found), width, height) if plate_like else list(found)
        kept += like
        boxes += [(_whole(d, width, height), float(d[4])) for d in like if d[4] >= floor]
    boxes = [(b, c) for b, c in boxes if b[0] < b[2] and b[1] < b[3]]
    if not boxes:
        return _answer("ok", [])
    if vouch_min is None:
        return _answer("ok", boxes)
    vouched = any(d[4] >= vouch_min for d in kept)
    return _answer("ok" if vouched else "uncertain", boxes)


class Arm:
    """A plate detector for one arm, on the same cached models as the stack."""

    def __init__(self, name: str, det: Detectors) -> None:
        if name not in ARMS:
            raise ValueError("unknown arm")
        self.name, self._det = name, det
        self._ablated = ablated(name, det) if name in ABLATIONS else None

    def detect(self, image: bytes) -> Any:
        import numpy as np
        from PIL import Image

        from app.imaging import detectors as d

        if self.name == "stack":
            return self._det.plate.detect(image)
        if self._ablated is not None:
            return self._ablated.detect(image)
        if self.name == "shape":
            return self._det.shape.detect(image)
        with Image.open(io.BytesIO(image)) as opened:
            rgb = np.asarray(opened.convert("RGB"), dtype=np.uint8)
        height, width = rgb.shape[:2]
        if self.name == "text":
            rows = [
                r
                for r in self._det.text(rgb)
                if r[2] > r[0] and r[3] > r[1]
                and r[2] - r[0] <= d.SMALL_BOX_MAX_WIDTH_SHARE * width
            ]  # fmt: skip
            return arm_answer([(rows, 0.0)], width, height, None, plate_like=False)
        parts = []
        if self.name in ("lpd", "lpd_yolo"):
            parts.append((self._det.lpd(rgb), d.LPD_BLUR_MIN))
        if self.name in ("yolo", "lpd_yolo"):
            parts.append((self._det.yolo(rgb), d.YOLO_BLUR_MIN))
        return arm_answer(parts, width, height, d.VOUCH_MIN)


class Recording:
    """A detector whose last answer is kept; the redactor gets it unchanged."""

    def __init__(self, inner: Any) -> None:
        self._inner = inner
        self.answer: Any = None

    def detect(self, image: bytes) -> Any:
        self.answer = self._inner.detect(image)
        return self.answer


def no_candidate(det: Detectors) -> bool:
    """After a photo was detected: no detector found anything at any threshold (the plate
    models down to their own floors, every text row whatever its width, every shape
    candidate including one-level ones, every face)."""
    return not (
        det.lpd.last
        or det.yolo.last
        or det.text.last
        or (det.shape.last or {}).get("boxes")
        or (det.face_cache.last or {}).get("boxes")
    )


# --- the damage photos ---


@dataclass(frozen=True)
class DamagePhoto:
    index: int  # position in the sorted list: the only id that leaves this process
    split: str
    path: Path
    annotations: tuple[dict[str, Any], ...]
    truth: frozenset[str]
    fixture_source: bool  # left out of the damage-public definition (157 of 163)


def load_damage(dataset: Path) -> list[DamagePhoto]:
    from scripts import eval_damage_public as edp

    excluded = edp.fixture_stems()
    photos: list[DamagePhoto] = []
    for split in DAMAGE_SPLITS:
        coco = json.loads((dataset / split / ANNOTATIONS).read_text(encoding="utf-8"))
        names = {c["id"]: c["name"] for c in coco["categories"]}
        by_image: dict[int, list[dict[str, Any]]] = {}
        for annotation in coco["annotations"]:
            by_image.setdefault(annotation["image_id"], []).append(annotation)
        for image in sorted(coco["images"], key=lambda i: i["file_name"]):
            annotations = tuple(by_image.get(image["id"], []))
            truth = {edp.TYPE_MAP.get(names.get(a["category_id"], "")) for a in annotations}
            photos.append(
                DamagePhoto(
                    index=len(photos),
                    split=split,
                    path=dataset / split / image["file_name"],
                    annotations=annotations,
                    truth=frozenset(t for t in truth if t is not None),
                    fixture_source=edp._stem(image["file_name"]) in excluded,
                )
            )
    return photos


def damage_mask(annotations: Sequence[dict[str, Any]], size: tuple[int, int]) -> Any:
    """The labelled damage of one photo as a boolean mask (polygons, else boxes)."""
    import numpy as np
    from PIL import Image, ImageDraw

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


def blurred_mask(answers: Sequence[Any], size: tuple[int, int], merge: bool) -> Any:
    """The areas the redactor blurs for the detectors' boxes (ADR-057 padding; merged into
    bounding boxes unless the pattern blurs them one by one)."""
    import numpy as np

    from app.imaging.redaction import _merged, _padded

    width, height = size
    boxes = []
    for answer in answers:
        for item in answer.get("boxes", []) if isinstance(answer, dict) else []:
            x0, y0, x1, y1 = (int(v) for v in item["box"])
            x0, y0, x1, y1 = max(0, x0), max(0, y0), min(width, x1), min(height, y1)
            if x1 > x0 and y1 > y0:
                boxes.append((x0, y0, x1, y1))
    padded = [_padded(box, size) for box in boxes]
    mask = np.zeros((height, width), dtype=bool)
    for (x0, y0, x1, y1), _radius in _merged(padded) if merge else padded:
        mask[y0:y1, x0:x1] = True
    return mask


@dataclass
class Offline:
    """One damage photo under one pattern, no model."""

    index: int
    strict: str  # sent | held:<reason>
    released: bool  # under ADR-118's evaluation rule
    blurred_share: float
    damage_px: int
    damage_blurred_px: int
    no_candidate: bool


def redact_one(
    photo: DamagePhoto, det: Detectors, pattern: Pattern, plate_detector: Any = None
) -> tuple[Offline, Any, Any]:
    """The photo through the app's redactor under the pattern (already applied): the
    numbers, the eval's Result and the RedactedImage (None when held)."""
    from app.imaging.redaction import _decoded, _png
    from scripts import eval_damage_public as edp

    for cache in (det.shape, det.lpd, det.yolo, det.text, det.face_cache):
        cache.last = None
    item = edp.Item(photo.path.name, photo.split, photo.path, photo.truth)
    plate = Recording(plate_detector if plate_detector is not None else det.plate)
    face = Recording(det.face)
    result, image = edp.redacted(item, plate, face, accept_no_plate=True)
    picture = _decoded(photo.path.read_bytes())  # upright, as the detectors saw it
    size = picture.size
    if face.answer is None:  # held before the face detector ran: its boxes still count
        face.answer = det.face.detect(_png(picture))
    blurred = blurred_mask([plate.answer, face.answer], size, pattern.merge)
    damage = damage_mask(photo.annotations, size)
    strict = "sent" if result.strict_outcome == "sent" else f"held:{result.strict_reason or ''}"
    row = Offline(
        index=photo.index,
        strict=strict,
        released=image is not None,
        blurred_share=float(blurred.mean()),
        damage_px=int(damage.sum()),
        damage_blurred_px=int((damage & blurred).sum()),
        no_candidate=no_candidate(det),
    )
    return row, result, image


def blur_summary(rows: Sequence[Offline]) -> dict[str, Any]:
    """Blur and hidden damage over a set of photos, and their strict outcomes."""
    shares = [r.blurred_share for r in rows]
    damage = sum(r.damage_px for r in rows)
    return {
        "photos": len(rows),
        "blurred_share_median": round(statistics.median(shares), 4) if shares else None,
        "blurred_share_mean": round(statistics.fmean(shares), 4) if shares else None,
        "damage_pixels_blurred_share": (
            round(sum(r.damage_blurred_px for r in rows) / damage, 4) if damage else None
        ),
        "photos_with_damage_largely_hidden": sum(
            1 for r in rows if r.damage_px and r.damage_blurred_px >= 0.5 * r.damage_px
        ),
        "strict": dict(sorted(Counter(r.strict for r in rows).items())),
        "released_adr118": sum(1 for r in rows if r.released),
    }


# --- cost ---

_local = threading.local()


class CapReached(RuntimeError):
    """The cost cap would be crossed: the call is not sent. Carries no data."""


def rupees(tokens_in: int, tokens_cached: int, tokens_out: int) -> Decimal:
    uncached = max(tokens_in - tokens_cached, 0)
    usd = (
        Decimal(uncached) * PRICE_USD_PER_M["in"]
        + Decimal(tokens_cached) * PRICE_USD_PER_M["cached"]
        + Decimal(tokens_out) * PRICE_USD_PER_M["out"]
    ) / Decimal(1_000_000)
    return usd * USD_INR


class Ledger:
    """Rupees spent on real calls, across every run (a file), and the cap."""

    def __init__(self, path: Path, cap: Decimal, real: bool) -> None:
        self.path, self.cap, self.real = path, cap, real
        self._lock = threading.Lock()
        self.before = (
            Decimal(json.loads(path.read_text("utf-8"))["spent_inr"])
            if path.exists()
            else Decimal(0)
        )
        self.this_run = Decimal(0)

    @property
    def spent(self) -> Decimal:
        return self.before + self.this_run

    def check(self) -> None:
        if self.real and self.spent >= self.cap:
            raise CapReached("cap")

    def add(self, inr: Decimal) -> None:
        if not self.real:
            return
        with self._lock:
            self.this_run += inr
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(
                json.dumps({"spent_inr": str(self.spent), "cap_inr": str(self.cap)}) + "\n",
                encoding="utf-8",
            )


class UsageCapture(logging.Handler):
    """Takes the gateway's `llm.usage` counts (ADR-108) into the slot of the call the
    current thread is making. Nothing else is kept."""

    def __init__(self) -> None:
        super().__init__(level=logging.INFO)

    def emit(self, record: logging.LogRecord) -> None:
        fields = getattr(record, "fields", None)
        slot = getattr(_local, "slot", None)
        if (
            getattr(record, "event", None) == "llm.usage"
            and isinstance(fields, dict)
            and (slot is not None)
        ):
            slot.update(fields)


@dataclass
class Meter:
    calls: int = 0
    tokens_in: int = 0
    tokens_cached: int = 0
    tokens_out: int = 0
    inr: Decimal = Decimal(0)
    errors: Counter[str] = field(default_factory=Counter)


class MeteredTransport:
    """Behind the gateway: refuses a call past the cap, adds each call's rupees (from the
    provider's token counts) to the ledger. Keeps no prompt, image or reply."""

    def __init__(self, inner: Any, ledger: Ledger, fake: bool) -> None:
        self.inner, self.ledger, self.fake = inner, ledger, fake
        self.meter = Meter()
        self._lock = threading.Lock()

    def complete(self, **kwargs: Any) -> Any:
        self.ledger.check()
        slot: dict[str, Any] = {}
        _local.slot = slot
        try:
            return self.inner.complete(**kwargs)
        except Exception as raised:
            with self._lock:
                self.meter.errors[type(raised).__name__] += 1
            raise
        finally:
            _local.slot = None
            t_in, t_cached, t_out = (
                int(slot.get(k, 0) or 0) for k in ("tokens_in", "tokens_cached", "tokens_out")
            )
            inr = Decimal(0) if self.fake else rupees(t_in, t_cached, t_out)
            self.ledger.add(inr)
            with self._lock:
                m = self.meter
                m.calls += 1
                m.tokens_in += t_in
                m.tokens_cached += t_cached
                m.tokens_out += t_out
                m.inr += inr


# --- the runs ---


def _commit() -> str:
    try:
        out = subprocess.run(  # noqa: S603 - fixed arguments
            ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        )
        return out.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _write(path: Path, doc: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")


def offline(args: argparse.Namespace) -> int:
    """No model: each pattern on the damage photos (blur, hidden damage, holds) and on the
    plate test split (found, missed, sent sharp)."""
    from scripts import eval_plate_real as epr

    names = args.patterns or list(PATTERNS)
    valid_shares = plate_area_shares(args.plates / "valid")
    caps = caps_from_valid(valid_shares)
    det = build_detectors()
    photos = load_damage(args.damage)
    if args.limit:
        photos = photos[: args.limit]
    doc: dict[str, Any] = {
        "date": datetime.now(UTC).date().isoformat(),
        "app_commit": _commit(),
        "model_calls": 0,
        "caps_from_valid": caps,
        "valid_plate_area_share": {
            "plates": len(valid_shares),
            **{
                f"p{int(q * 1000) / 10:g}": round(percentile(valid_shares, q), 4)
                for q in (0.5, 0.9, 0.95, 0.99, 1.0)
            },
        },
        "patterns": {},
    }
    rows: dict[str, list[Offline]] = {}
    for name in names:
        pattern = PATTERNS[name]
        with applied(pattern, caps):
            rows[name] = [redact_one(p, det, pattern)[0] for p in photos]
        print(f"damage photos done: {name}", file=sys.stderr)  # noqa: T201
    scored = {p.index for p in photos if not p.fixture_source}
    base = {r.index for r in rows.get("P1", []) if r.released and r.index in scored}
    common = sorted(base.intersection(*({r.index for r in rows[n] if r.released} for n in rows)))
    no_cand = sorted(i for i in base if next(r for r in rows["P1"] if r.index == i).no_candidate)
    plate_photos = epr.load(args.plates / "test")
    if args.plate_limit:
        plate_photos = plate_photos[: args.plate_limit]
    for name in names:
        pattern = PATTERNS[name]
        mine = rows[name]
        entry: dict[str, Any] = {
            "pattern": asdict(pattern),
            "all_163": blur_summary(mine),
            "scored_157": blur_summary([r for r in mine if r.index in scored]),
            "sent_set": blur_summary([r for r in mine if r.index in common]),
            "strict_sent_in_sent_set": blur_summary(
                [r for r in mine if r.index in common and r.strict == "sent"]
            ),
            "released_beyond_P1_not_sent": sum(
                1 for r in mine if r.released and r.index in scored and r.index not in base
            ),
        }
        if not args.skip_plates:
            with applied(pattern, caps):
                plate_rows = epr.evaluate(plate_photos, det.plate, det.face)
            entry["plates_test"] = epr.summarise(plate_rows)
            p = entry["plates_test"]["plates"]
            print(  # noqa: T201
                f"plates done: {name}: sharp {p['sent_sharp']} missed {p['missed']}",
                file=sys.stderr,
            )
        doc["patterns"][name] = entry
    doc["sets"] = {
        "P1_released_scored": len(base),
        "sent_set": len(common),
        "sent_set_strict_sent": sum(
            1 for r in rows["P1"] if r.index in common and r.strict == "sent"
        ),
        "no_candidate_any_threshold": len(no_cand),
    }
    # Positions only, for the send runs (sandbox runs/, not the repository).
    doc["_send_positions"] = common
    doc["_strict_sent_positions"] = sorted(
        r.index for r in rows["P1"] if r.index in common and r.strict == "sent"
    )
    doc["_no_candidate_positions"] = no_cand
    _write(args.out / "offline.json", doc)
    print(json.dumps(doc["sets"]))  # noqa: T201
    return 0


def build_gateway(fake: bool, ledger: Ledger) -> tuple[Any, MeteredTransport]:
    from scripts import eval_damage_public as edp

    gateway, state = edp.build_gateway(fake)
    if not fake:
        from app.llm.gateway import OpenAITransport

        if not isinstance(state.llm_transport, OpenAITransport):
            raise RuntimeError("no model configured: set OPENAI_API_KEY or use --fake")
    metered = MeteredTransport(state.llm_transport, ledger, fake)
    state.llm_transport = metered
    return gateway, metered


def send(args: argparse.Namespace) -> int:
    """One pattern, one repeat: the sent set redacted under the pattern and assessed by
    the model through the gateway. Refuses to start when the estimate crosses the cap."""
    from scripts import eval_damage_public as edp

    pattern = PATTERNS[args.pattern]
    plan = json.loads((args.out / "offline.json").read_text(encoding="utf-8"))
    caps = plan["caps_from_valid"]
    positions = set(plan["_send_positions"])
    photos = [p for p in load_damage(args.damage) if p.index in positions]
    if args.limit:
        photos = photos[: args.limit]
    cap = Decimal(str(args.cap_inr)) if getattr(args, "cap_inr", None) is not None else CAP_INR
    ledger = Ledger(args.out / "ledger.json", cap, real=not args.fake)
    if not args.fake:
        need = Decimal(str(args.inr_per_photo)) * len(photos) * ESTIMATE_MARGIN
        print(f"spent so far Rs {ledger.spent:.4f}; this run estimated Rs {need:.2f}")  # noqa: T201
        if ledger.spent + need > cap:
            print("refused: the estimate would cross the cap")  # noqa: T201
            return 3
    app_logger = logging.getLogger("app")
    for handler in app_logger.handlers:
        handler.setLevel(logging.WARNING)
    capture = UsageCapture()
    app_logger.addHandler(capture)
    app_logger.setLevel(logging.INFO)
    gateway, metered = build_gateway(args.fake, ledger)
    det = build_detectors()
    arm = (
        Arm(args.arm, det) if getattr(args, "arm", None) else None
    )  # an arm's own blur, not the stack's
    staged = []
    with applied(pattern, caps):
        for photo in photos:
            row, result, image = redact_one(photo, det, pattern, arm)
            staged.append((photo, row, result, image))
    to_send = [(result, image) for _p, _r, result, image in staged if image is not None]
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        list(pool.map(lambda pair: edp.assessed(gateway, *pair), to_send))
    app_logger.removeHandler(capture)
    m = metered.meter
    doc = {
        "pattern": args.pattern,
        "arm": getattr(args, "arm", None),
        "rep": args.rep,
        "mode": "fake" if args.fake else "real",
        "model": "fake" if args.fake else _model(),
        "prompt_version": _prompt_version(),
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "app_commit": _commit(),
        "photos": len(staged),
        "calls": m.calls,
        "errors": dict(m.errors),
        "tokens": {"in": m.tokens_in, "cached": m.tokens_cached, "out": m.tokens_out},
        "inr": str(m.inr.quantize(Decimal("0.0001"))),
        "ledger_spent_inr_after": str(ledger.spent.quantize(Decimal("0.0001"))),
        "rows": [
            {
                "i": photo.index,
                "truth": sorted(photo.truth),
                "predicted": result.predicted,
                "outcome": result.outcome,
                "held": result.held_reason,
                "strict": row.strict,
            }
            for photo, row, result, _image in staged
        ],
    }
    tag = "fake" if args.fake else "real"
    name = getattr(args, "arm", None) or args.pattern
    _write(args.out / tag / f"{name}-r{args.rep}.json", doc)
    print(  # noqa: T201
        f"{args.pattern} r{args.rep}: {m.calls} calls, Rs {doc['inr']}, ledger "
        f"Rs {doc['ledger_spent_inr_after']}; errors {dict(m.errors)}"
    )
    return 0


def _model() -> str:
    from app.llm.gateway import MODEL

    return MODEL


def _prompt_version() -> str:
    from app import damage

    return damage.PROMPT_VERSION


# --- the report ---


def results_from(rows: Sequence[dict[str, Any]], keep: set[int] | None = None) -> list[Any]:
    """A run's rows as the damage eval's Results, optionally only some positions."""
    from scripts import eval_damage_public as edp

    return [
        edp.Result(
            file_name=str(r["i"]),
            split="",
            truth=list(r["truth"]),
            predicted=list(r["predicted"]),
            outcome=r["outcome"],
            held_reason=r["held"],
        )
        for r in rows
        if keep is None or r["i"] in keep
    ]


def scores(rows: Sequence[dict[str, Any]], keep: set[int] | None = None) -> dict[str, Any]:
    from scripts import eval_damage_public as edp

    m = edp.metrics(results_from(rows, keep))
    micro = m["micro_scored_types"]
    return {
        "photos": m["photos"],
        "assessed": m["assessed"],
        "held": m["held"],
        "tp": micro["true_positive"],
        "fp": micro["false_positive"],
        "fn": micro["false_negative"],
        "precision": micro["precision"],
        "recall": micro["recall"],
        "f1": micro["f1"],
        "recall_by_type": {k: v["recall"] for k, v in m["per_type"].items() if k != "other"},
    }


def span(values: Sequence[float | None]) -> list[float] | None:
    present = [v for v in values if v is not None]
    return [min(present), max(present)] if present else None


def report(args: argparse.Namespace) -> int:
    """The evidence: offline numbers per pattern, and each real run's scores on the sent
    set (common to every pattern), its strict-sent part and the no-candidate part."""
    plan = json.loads((args.out / "offline.json").read_text(encoding="utf-8"))
    runs: dict[str, list[dict[str, Any]]] = {}
    for path in sorted((args.out / "real").glob("*.json")):
        doc = json.loads(path.read_text(encoding="utf-8"))
        if doc.get("photos") == len(plan["_send_positions"]):
            runs.setdefault(doc["pattern"], []).append(doc)
    # Score every pattern on the photos every run assessed (none held by the gateway).
    common = set(plan["_send_positions"])
    for docs in runs.values():
        for doc in docs:
            common &= {r["i"] for r in doc["rows"] if r["outcome"] == "assessed"}
    strict = set(plan["_strict_sent_positions"]) & common
    none_found = set(plan["_no_candidate_positions"]) & common
    out: dict[str, Any] = {
        "date": datetime.now(UTC).date().isoformat(),
        "app_commit": plan["app_commit"],
        "caps_from_valid": plan["caps_from_valid"],
        "valid_plate_area_share": plan["valid_plate_area_share"],
        "sets": {
            **plan["sets"],
            "scored_common": len(common),
            "scored_strict_sent": len(strict),
            "scored_no_candidate": len(none_found),
        },
        "patterns": {},
        "cost": {},
    }
    total = Decimal(0)
    for name, entry in plan["patterns"].items():
        docs = sorted(runs.get(name, []), key=lambda d: d["rep"])
        per_run = [
            {
                "rep": d["rep"],
                "sent_set": scores(d["rows"], common),
                "strict_sent": scores(d["rows"], strict),
                "no_candidate": scores(d["rows"], none_found),
                "calls": d["calls"],
                "inr": d["inr"],
                "errors": d["errors"],
            }
            for d in docs
        ]
        total += sum((Decimal(d["inr"]) for d in docs), Decimal(0))
        plates = entry.get("plates_test", {})
        out["patterns"][name] = {
            "note": entry["pattern"]["note"],
            "offline": {
                k: entry[k]
                for k in (
                    "all_163",
                    "scored_157",
                    "sent_set",
                    "strict_sent_in_sent_set",
                    "released_beyond_P1_not_sent",
                )
            },
            "plates_test": {
                "photos": plates.get("photos", {}).get("count"),
                "sent": plates.get("photos", {}).get("sent"),
                "held": plates.get("photos", {}).get("held"),
                "held_reasons": plates.get("photos", {}).get("held_reasons"),
                **{
                    k: plates.get("plates", {}).get(k)
                    for k in ("plates", "found", "missed", "sent_sharp", "sent_unjudged")
                },
                "photos_sent_with_a_sharp_plate": plates.get("sent_with_a_sharp_plate"),
                "blurred_share_of_sent": plates.get("photos", {}).get("blurred_share_of_sent"),
            },
            "runs": per_run,
            "recall_range": span([r["sent_set"]["recall"] for r in per_run]),
            "precision_range": span([r["sent_set"]["precision"] for r in per_run]),
            "strict_sent_recall_range": span([r["strict_sent"]["recall"] for r in per_run]),
        }
    out["cost"] = {
        "runs_inr": str(total.quantize(Decimal("0.01"))),
        "ledger_inr": json.loads((args.out / "ledger.json").read_text("utf-8"))["spent_inr"]
        if (args.out / "ledger.json").exists()
        else "0",
        "cap_inr": str(CAP_INR),
    }
    _write(args.report, out)
    print(f"-> {args.report}")  # noqa: T201
    return 0


# --- the single-detector arms (no model call) ---

SMALL_PLATE_PX = 40  # train's small plates: labelled box narrower than this (W199)
ARM_SPLITS = ("test", "valid", "train-small", "damage")


def plate_summary(summary: dict[str, Any]) -> dict[str, Any]:
    """The plate evaluation's summary without its timings (cached models time nothing)."""
    photos = summary["photos"]
    return {
        "photos": {k: photos[k] for k in ("count", "sent", "held", "held_reasons")},
        "plates": {
            k: summary["plates"][k]
            for k in ("plates", "found", "missed", "sent_sharp", "sent_unjudged", "held")
        },
        "photos_sent_with_a_sharp_plate": summary["sent_with_a_sharp_plate"],
        "blurred_share_of_sent": photos.get("blurred_share_of_sent"),
        "by_width": {
            w: {k: v[k] for k in ("plates", "missed", "sent_sharp", "held")}
            for w, v in summary["plates_by"]["width"].items()
        },
    }


def small_plate_photos(photos: Sequence[Any]) -> list[Any]:
    """The photos with at least one labelled plate narrower than SMALL_PLATE_PX."""
    return [p for p in photos if any(b[2] - b[0] < SMALL_PLATE_PX for b in p.plates)]


def arms(args: argparse.Namespace) -> int:
    """Every arm on one split: plates (found, missed, sent sharp, held) or, for `damage`,
    blur and holds on the 163 damage close-ups. No model call."""
    from scripts import eval_plate_real as epr

    det = build_detectors()
    names = args.arms or list(SINGLE_ARMS)
    doc: dict[str, Any] = {
        "date": datetime.now(UTC).date().isoformat(),
        "app_commit": _commit(),
        "model_calls": 0,
        "split": args.split,
        "arms": {},
    }
    if args.split == "damage":
        photos = load_damage(args.damage)
        for name in names:
            arm = Arm(name, det)
            rows = [redact_one(p, det, PATTERNS["P1"], arm)[0] for p in photos]
            doc["arms"][name] = {"all_163": blur_summary(rows)}
            print(f"damage done: {name}", file=sys.stderr)  # noqa: T201
    else:
        split = "train" if args.split == "train-small" else args.split
        plate_photos = epr.load(args.plates / split)
        if args.split == "train-small":
            plate_photos = small_plate_photos(plate_photos)
        doc["photos_in_split"] = len(plate_photos)
        for name in names:
            summary = epr.summarise(epr.evaluate(plate_photos, Arm(name, det), det.face))
            doc["arms"][name] = plate_summary(summary)
            p = doc["arms"][name]["plates"]
            print(  # noqa: T201
                f"{args.split} {name}: sharp {p['sent_sharp']} missed {p['missed']}",
                file=sys.stderr,
            )
    _write(args.out / f"{args.prefix}-{args.split}.json", doc)
    return 0


def arms_photos(args: argparse.Namespace) -> int:
    """Per photo (ADR-160 condition (c)): which photos each arm sends with a labelled plate
    sharp, as positions in the split's sorted photo list and the first 12 hex characters of
    the file's SHA-256. No file name, box, pixel or plate text. No model call."""
    import hashlib

    from scripts import eval_plate_real as epr

    det = build_detectors()
    split = "train" if args.split == "train-small" else args.split
    photos = epr.load(args.plates / split)
    positions = list(range(len(photos)))
    if args.split == "train-small":
        small = {id(p) for p in small_plate_photos(photos)}
        positions = [i for i in positions if id(photos[i]) in small]
    doc: dict[str, Any] = {
        "date": datetime.now(UTC).date().isoformat(),
        "app_commit": _commit(),
        "model_calls": 0,
        "split": args.split,
        "photos": len(positions),
        "arms": {},
    }
    for name in args.arms:
        arm = Arm(name, det)
        rows = epr.evaluate([photos[i] for i in positions], arm, det.face)
        sharp = [
            {"i": i, "sha256_12": hashlib.sha256(photos[i].path.read_bytes()).hexdigest()[:12]}
            for i, row in zip(positions, rows, strict=True)
            if row.outcome == "sent" and any(p.outcome == "sent_sharp" for p in row.plates)
        ]
        doc["arms"][name] = {"photos_sent_with_a_sharp_plate": sharp}
        print(f"{args.split} {name}: {len(sharp)} photos sharp", file=sys.stderr)  # noqa: T201
    if len(args.arms) == 2:
        a, b = (
            set(x["i"] for x in doc["arms"][n]["photos_sent_with_a_sharp_plate"]) for n in args.arms
        )
        doc[f"sharp_in_{args.arms[1]}_not_{args.arms[0]}"] = sorted(b - a)
        doc[f"sharp_in_{args.arms[0]}_not_{args.arms[1]}"] = sorted(a - b)
    _write(args.out / f"{args.prefix}-{args.split}.json", doc)
    return 0


def arms_time(args: argparse.Namespace) -> int:
    """Redaction seconds per photo for every arm: the app's `redact` (plate arm and face
    detector) timed on the first --limit photos of the plate test split, one photo at a
    time, in this process, with no answer cached and one warm-up photo per arm first."""
    from scripts import eval_plate_real as epr

    det = build_detectors(keep=False)
    photos = epr.load(args.plates / "test")[: args.limit]
    doc: dict[str, Any] = {
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "app_commit": _commit(),
        "photos": len(photos),
        "how": "app.imaging.redact wall time per photo (plate arm + face detector), one "
        "process, sequential, no cache, one warm-up photo per arm",
        "seconds": {},
    }
    for name in args.arms or list(SINGLE_ARMS):
        arm = Arm(name, det)
        epr.evaluate(photos[:1], arm, det.face)  # warm-up: models load on first use
        rows = epr.evaluate(photos, arm, det.face)
        seconds = sorted(r.seconds for r in rows)
        doc["seconds"][name] = {
            "median": round(statistics.median(seconds), 3),
            "p95": round(percentile(seconds, 0.95), 3),
        }
        print(f"time {name}: {doc['seconds'][name]}", file=sys.stderr)  # noqa: T201
    _write(args.out / f"{args.prefix}-time.json", doc)
    return 0


# What each arm loads: file size and licence, from app/imaging/models/README.md (the
# shape detector is our own OpenCV code; the face cascades ship with OpenCV, Apache-2.0).
ARM_MODELS: dict[str, list[dict[str, Any]]] = {
    "shape": [],
    "lpd": [{"file": "license_plate_detection_lpd_yunet_2023mar.onnx", "bytes": 4_146_213,
             "licence": "Apache-2.0"}],
    "yolo": [{"file": "yolo-v9-t-640-license-plates-end2end.onnx", "bytes": 7_835_770,
              "licence": "MIT (weights; trained with GPL-3.0 code, W200)"}],
    "text": [{"file": "text_detection_en_ppocrv3_2023may.onnx", "bytes": 2_423_490,
              "licence": "Apache-2.0"}],
}  # fmt: skip
ARM_MODELS["lpd_yolo"] = ARM_MODELS["lpd"] + ARM_MODELS["yolo"]
ARM_MODELS["stack"] = ARM_MODELS["lpd_yolo"] + ARM_MODELS["text"]
ARM_MODELS["no_shape"] = ARM_MODELS["stack"]
ARM_MODELS["no_lpd"] = ARM_MODELS["yolo"] + ARM_MODELS["text"]
ARM_MODELS["no_yolo"] = ARM_MODELS["lpd"] + ARM_MODELS["text"]
ARM_MODELS["no_text"] = ARM_MODELS["lpd_yolo"]


def arms_report(args: argparse.Namespace) -> int:
    """The arm runs of every split, the timings and each arm's model files, in one file."""
    doc: dict[str, Any] = {
        "rule": "each arm blurs its own boxes from the app's blur thresholds (ADR-137; text "
        "rows with ADR-157's width limit) and releases a photo only on its own vouch (the "
        "app's vouch threshold; the shape detector's own ok; text rows alone: any row they "
        "blur). The no_* arms are the stack with that part finding nothing, under the "
        "stack's own rule. Faces on in every arm.",
        "model_calls": 0,
        "splits": {},
    }
    for split in ARM_SPLITS:
        path = args.out / f"{args.prefix}-{split}.json"
        doc["splits"][split] = json.loads(path.read_text("utf-8"))
    doc["seconds"] = json.loads((args.out / f"{args.prefix}-time.json").read_text("utf-8"))
    names = set(doc["seconds"]["seconds"])
    doc["models"] = {
        name: {"files": files, "bytes": sum(f["bytes"] for f in files)}
        for name, files in ARM_MODELS.items()
        if name in names
    }
    _write(args.report, doc)
    print(f"-> {args.report}")  # noqa: T201
    return 0


# --- a redactor variant against the measured patterns (ADR-160 condition (d)) ---


def real_runs(out: Path, pattern: str, photos: int) -> list[dict[str, Any]]:
    """The real runs of one pattern in a results folder, on the full sent set, by repeat."""
    docs = [json.loads(p.read_text(encoding="utf-8")) for p in (out / "real").glob("*.json")]
    return sorted(
        (d for d in docs if (d.get("arm") or d["pattern"]) == pattern and d["photos"] == photos),
        key=lambda d: d["rep"],
    )


def assessed_in_all(runs: Sequence[dict[str, Any]]) -> set[int]:
    """The photos every run assessed (a held photo is neither a hit nor a miss)."""
    sets = [{r["i"] for r in d["rows"] if r["outcome"] == "assessed"} for d in runs]
    return set.intersection(*sets) if sets else set()


def variant_report(args: argparse.Namespace) -> int:
    """A redactor variant's real runs (P1 run from another checkout, in --variant-out)
    against the patterns measured on the base redactor (--out), on the same sent set:
    scores on the photos every run of both assessed, and on the variant's strictly sent
    part of them. Counts only."""
    plan = json.loads((args.out / "offline.json").read_text(encoding="utf-8"))
    n = len(plan["_send_positions"])
    variant = real_runs(args.variant_out, getattr(args, "variant_name", "P1"), n)
    base = {name: real_runs(args.out, name, n) for name in args.compare}
    common = assessed_in_all([*variant, *(d for docs in base.values() for d in docs)])
    first = variant[0]["rows"] if variant else []
    strict = {r["i"] for r in first if r["strict"] == "sent"} & common

    def runs_of(docs: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
        return [
            {
                "rep": d["rep"],
                "app_commit": d["app_commit"],
                "common": scores(d["rows"], common),
                "variant_strict_sent": scores(d["rows"], strict),
                "inr": d["inr"],
                "errors": d["errors"],
            }
            for d in docs
        ]

    def outcomes(docs: Sequence[dict[str, Any]]) -> dict[str, int]:
        rows = docs[0]["rows"] if docs else []
        return dict(sorted(Counter(r["strict"] for r in rows).items()))

    doc: dict[str, Any] = {
        "date": datetime.now(UTC).date().isoformat(),
        "label": args.label,
        "sent_set": n,
        "scored_common": len(common),
        "scored_variant_strict_sent": len(strict),
        "variant": {
            "app_commit": variant[0]["app_commit"] if variant else None,
            "strict_outcomes": outcomes(variant),
            "held_by_redactor": sum(1 for r in first if r["outcome"] == "held"),
            "runs": runs_of(variant),
            "inr": str(sum((Decimal(d["inr"]) for d in variant), Decimal(0))),
        },
        "base": {
            name: {"strict_outcomes": outcomes(docs), "runs": runs_of(docs)}
            for name, docs in base.items()
        },
    }
    for part in (doc["variant"], *doc["base"].values()):
        for key in ("common", "variant_strict_sent"):
            part[f"{key}_recall"] = span([r[key]["recall"] for r in part["runs"]])
            part[f"{key}_precision"] = span([r[key]["precision"] for r in part["runs"]])
    _write(args.report, doc)
    print(f"-> {args.report}")  # noqa: T201
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--damage", type=Path, default=DAMAGE_SET)
    parser.add_argument("--plates", type=Path, default=PLATE_SET)
    sub = parser.add_subparsers(dest="command", required=True)
    off = sub.add_parser("offline")
    off.add_argument("--patterns", nargs="*", choices=list(PATTERNS))
    off.add_argument("--limit", type=int, default=None)
    off.add_argument("--plate-limit", type=int, default=None)
    off.add_argument("--skip-plates", action="store_true")
    snd = sub.add_parser("send")
    snd.add_argument("--pattern", choices=list(PATTERNS), required=True)
    snd.add_argument("--rep", type=int, default=1)
    snd.add_argument("--limit", type=int, default=None)
    snd.add_argument("--fake", action="store_true")
    snd.add_argument("--concurrency", type=int, default=4)
    snd.add_argument("--inr-per-photo", type=float, default=0.10)
    snd.add_argument("--arm", choices=ARMS, default=None, help="blur with this arm, not the stack")
    snd.add_argument("--cap-inr", type=float, default=None, help="cap for this ledger")
    aph = sub.add_parser("arms-photos")
    aph.add_argument("--split", choices=[s for s in ARM_SPLITS if s != "damage"], required=True)
    aph.add_argument("--arms", nargs="*", choices=ARMS, default=["stack", "no_lpd"])
    aph.add_argument("--prefix", default="photos")
    arm = sub.add_parser("arms")
    arm.add_argument("--split", choices=ARM_SPLITS, required=True)
    arm.add_argument("--arms", nargs="*", choices=ARMS)
    arm.add_argument("--prefix", default="arms")
    tim = sub.add_parser("arms-time")
    tim.add_argument("--arms", nargs="*", choices=ARMS)
    tim.add_argument("--prefix", default="arms")
    tim.add_argument("--limit", type=int, default=150)
    arp = sub.add_parser("arms-report")
    arp.add_argument("--report", type=Path, default=ROOT / "detectors-single-vs-stack.json")
    arp.add_argument("--prefix", default="arms")
    var = sub.add_parser("variant-report")
    var.add_argument("--variant-out", type=Path, required=True)
    var.add_argument("--label", required=True)
    var.add_argument("--variant-name", default="P1", help="the run files' name (a pattern or arm)")
    var.add_argument("--compare", nargs="*", default=["P1", "P4b"], choices=list(PATTERNS))
    var.add_argument("--report", type=Path, required=True)
    rep = sub.add_parser("report")
    rep.add_argument("--report", type=Path, default=ROOT / "blur-damage-tradeoff.json")
    args = parser.parse_args(argv)
    if args.command == "offline":
        if "P1" not in (args.patterns or PATTERNS):
            parser.error("offline needs P1: the sent set is P1's")
        return offline(args)
    if args.command == "arms":
        return arms(args)
    if args.command == "arms-report":
        return arms_report(args)
    if args.command == "variant-report":
        return variant_report(args)
    if args.command == "arms-photos":
        return arms_photos(args)
    if args.command == "arms-time":
        return arms_time(args)
    if args.command == "send":
        if not args.fake and not os.environ.get("OPENAI_API_KEY", "").strip():
            print("OPENAI_API_KEY is not set: run with --env-file, or use --fake.")  # noqa: T201
            return 2
        return send(args)
    return report(args)


if __name__ == "__main__":
    sys.exit(main())
