"""The size cap of ADR-160 against the redactor before it, photo by photo (W199, W287).

    uv run python -m scripts.eval_plate_cap --split all          # every set below
    uv run python -m scripts.eval_plate_cap --split test --before <git revision>

No call to a language model. Each photo goes through three plate detectors with the same
model answers (each model runs once a photo, its answer reused):

- `before`: `VouchedPlateDetector` as it is at the git revision `--before` (default: the
  ADR-157 redactor, 52ffd0c on task/small-plates-v2), loaded from git;
- `after`: today's default (ADR-160: unsure model boxes above 0.059 of the photo dropped,
  sure boxes kept to 0.25, a larger sure box holds the photo);
- `sure_holds`: the alternative measured for condition (a), any sure box above 0.059
  holds the photo.

Sets: `test`, `valid` (the plate set of ADR-129), `train_small` (its train photos with a
plate under 40 px wide), `damage` (the 163 damage close-ups of `eval_blur_damage`),
`lighting` (`eval_plate_lighting`'s relit and held-out variants of the 12 fixtures),
`fixtures` (the 12 fixture photos, the photos of the demo claims).

For each set: the counts of each detector, and against `before` the plates newly sent
sharp, the plates no longer sent sharp and how photos moved between sent and held.
Output: evidence/plates-real/adr160/<set>.json, counts only (no file names, no boxes).
Exit status 1 when `after` sends any plate sharp that `before` did not.
"""

from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import subprocess  # nosec B404 - one fixed git command
import sys
import tempfile
from collections import Counter
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
PLATES = ROOT / "data" / "plates-vrp"
DEFAULT_OUT = ROOT / "evidence" / "plates-real" / "adr160"
BEFORE = "52ffd0c"  # the ADR-157 redactor: the head of task/small-plates-v2 (PR #102)
SETS = ("test", "valid", "train_small", "damage", "lighting", "fixtures")
SMALL_PX = 40
VARIANTS = ("before", "after", "sure_holds")


def _key(value: Any) -> str:
    raw = value if isinstance(value, bytes) else value.tobytes() + str(value.shape).encode()
    return hashlib.sha256(raw).hexdigest()


class Reused:
    """A model or detector whose answer for the same pixels is computed once."""

    def __init__(self, fn: Callable[[Any], Any]) -> None:
        self._fn = fn
        self._seen: dict[str, Any] = {}
        self.answers: list[tuple[tuple[int, int], Any]] = []  # (width, height), answer

    def __call__(self, value: Any) -> Any:
        key = _key(value)
        if key not in self._seen:
            self._seen[key] = self._fn(value)
            if hasattr(value, "shape"):
                self.answers.append(((value.shape[1], value.shape[0]), self._seen[key]))
        return self._seen[key]

    def detect(self, image: bytes) -> Any:
        return self(image)

    def forget(self) -> None:
        self._seen.clear()
        self.answers.clear()


class _Patched:
    """A detector run with some module constants of app.imaging.detectors replaced."""

    def __init__(self, inner: Any, **constants: float) -> None:
        self._inner, self._constants = inner, constants

    def detect(self, image: bytes) -> Any:
        from app.imaging import detectors

        saved = {name: getattr(detectors, name) for name in self._constants}
        for name, value in self._constants.items():
            setattr(detectors, name, value)
        try:
            return self._inner.detect(image)
        finally:
            for name, value in saved.items():
                setattr(detectors, name, value)


def _module_at(revision: str) -> Any:
    """app/imaging/detectors.py as it is at `revision`, imported under another name."""
    source = subprocess.run(  # noqa: S603  # nosec B603 B607
        ["git", "show", f"{revision}:app/imaging/detectors.py"],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
        cwd=ROOT,
    ).stdout
    path = Path(tempfile.mkdtemp()) / "detectors_before.py"
    path.write_text(source, encoding="utf-8")
    spec = importlib.util.spec_from_file_location("detectors_before", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("cannot load the detector before")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def detectors(revision: str) -> tuple[dict[str, Any], Reused, list[Reused]]:
    """The three plate detectors on shared, reused model answers, and the face detector."""
    from app.imaging import detectors as now
    from app.imaging import plate_models

    shape = Reused(now.PlateDetector().detect)
    lpd, yolo = Reused(plate_models.lpd_yunet), Reused(plate_models.yolo_plates)
    text, face = Reused(plate_models.text_rows), Reused(now.default_face_detector().detect)
    after = now.VouchedPlateDetector(shape=shape, lpd=lpd, yolo=yolo, text=text)
    found = {
        "before": _module_at(revision).VouchedPlateDetector(
            shape=shape, lpd=lpd, yolo=yolo, text=text
        ),
        "after": after,
        "sure_holds": _Patched(after, SURE_BOX_MAX_AREA_SHARE=now.MODEL_BOX_MAX_AREA_SHARE),
    }
    return found, face, [shape, lpd, yolo, text, face]


def _moves(pairs: list[tuple[str, str]]) -> dict[str, int]:
    return dict(Counter(f"{a} -> {b}" for a, b in pairs if a != b))


def _covers(d: Any, plate: Any, scale: tuple[float, float]) -> bool:
    """A model box covers at least half of a labelled plate (model box scaled to the label's
    pixels)."""
    x0, y0, x1, y1 = d[0] * scale[0], d[1] * scale[1], d[2] * scale[0], d[3] * scale[1]
    across = max(0.0, min(x1, plate[2]) - max(x0, plate[0]))
    down = max(0.0, min(y1, plate[3]) - max(y0, plate[1]))
    return bool(across * down >= 0.5 * (plate[2] - plate[0]) * (plate[3] - plate[1]))


def large_plate_kinds(photo: Any, models: list[Reused]) -> list[str | None]:
    """For each labelled plate: None if it is at most MODEL_BOX_MAX_AREA_SHARE of the photo;
    otherwise "sure" when a plate-shaped model box from its blur floor that covers half of it
    scores VOUCH_MIN or more, "unsure_only" when such boxes all score less (ADR-160 drops
    them, and nothing but the shape detector or text rows can blur the plate), "no_model_box"
    when there is none."""
    from PIL import Image, ImageOps

    from app.imaging import detectors as now

    with Image.open(photo.path) as opened:
        width, height = (ImageOps.exif_transpose(opened) or opened).size
    floors = (now.LPD_BLUR_MIN, now.YOLO_BLUR_MIN)
    kinds: list[str | None] = []
    for plate in photo.plates:
        share = (plate[2] - plate[0]) * (plate[3] - plate[1]) / (width * height)
        if share <= now.MODEL_BOX_MAX_AREA_SHARE:
            kinds.append(None)
            continue
        scores = [
            d[4]
            for model, floor in zip(models, floors, strict=True)
            for (w, h), answer in model.answers
            for d in answer
            if d[4] >= floor and now._plate_shaped(d) and _covers(d, plate, (width / w, height / h))
        ]
        if not scores:
            kinds.append("no_model_box")
        else:
            kinds.append("sure" if max(scores) >= now.VOUCH_MIN else "unsure_only")
    return kinds


def plate_set(name: str, revision: str) -> dict[str, Any]:
    from scripts import eval_plate_real as epr

    photos = epr.load(PLATES / ("train" if name == "train_small" else name))
    if name == "train_small":
        photos = [p for p in photos if any(b[2] - b[0] < SMALL_PX for b in p.plates)]
    found, face, reused = detectors(revision)
    rows: dict[str, list[Any]] = {v: [] for v in VARIANTS}
    kinds: list[str | None] = []
    for photo in photos:
        for variant, detector in found.items():
            rows[variant].append(epr.measure(photo, detector, face))
        kinds += large_plate_kinds(photo, reused[1:3])
        for part in reused:
            part.forget()
    report: dict[str, Any] = {"large_plates": _large(kinds, rows)}
    for variant in VARIANTS:
        summary = epr.summarise(rows[variant])
        plates, shown = summary["plates"], summary["photos"]
        report[variant] = {
            "photos": shown["count"],
            "photos_held": shown["held"],
            "held_reasons": shown["held_reasons"],
            "plates": plates["plates"],
            "plates_sent_sharp": plates["sent_sharp"],
            "plates_missed": plates["missed"],
            "mean_coverage": plates["mean_coverage"],
            "blurred_share_of_sent": shown["blurred_share_of_sent"],
        }
    for variant in ("after", "sure_holds"):
        plate_pairs = [
            (a.outcome, b.outcome)
            for pa, pb in zip(rows["before"], rows[variant], strict=True)
            for a, b in zip(pa.plates, pb.plates, strict=True)
        ]
        report[variant]["against_before"] = {
            "plates_newly_sent_sharp": sum(
                1 for a, b in plate_pairs if b == "sent_sharp" and a != "sent_sharp"
            ),
            "plates_no_longer_sent_sharp": sum(
                1 for a, b in plate_pairs if a == "sent_sharp" and b != "sent_sharp"
            ),
            "photos_moved": _moves(
                [
                    (f"{a.outcome}:{a.held_reason}", f"{b.outcome}:{b.held_reason}")
                    for a, b in zip(rows["before"], rows[variant], strict=True)
                ]
            ),
        }
    return report


def _large(kinds: list[str | None], rows: dict[str, list[Any]]) -> dict[str, Any]:
    """Plates larger than the cap, by what the models gave them, with each plate's outcome
    before and after ADR-160."""
    outcomes = {v: [plate.outcome for photo in rows[v] for plate in photo.plates] for v in VARIANTS}
    report: dict[str, Any] = {}
    for kind in ("sure", "unsure_only", "no_model_box"):
        index = [i for i, k in enumerate(kinds) if k == kind]
        report[kind] = {
            "plates": len(index),
            **{v: dict(Counter(outcomes[v][i] for i in index)) for v in ("before", "after")},
        }
    return report


def damage_set(revision: str) -> dict[str, Any]:
    from scripts import eval_blur_damage as ebd

    items = ebd.load(ebd.DEFAULT_DATASET)
    found, face, reused = detectors(revision)
    rows: dict[str, list[dict[str, Any]]] = {v: [] for v in VARIANTS}
    for path, labels in items:
        for variant, detector in found.items():
            rows[variant].append(ebd.measure(path, labels, detector, face))
        for part in reused:
            part.forget()
    report: dict[str, Any] = {}
    for variant in VARIANTS:
        summary = ebd.summarise(rows[variant])
        summary.pop("plate_detector_seconds", None)
        report[variant] = summary
    for variant in ("after", "sure_holds"):
        report[variant]["against_before"] = {
            "photos_moved": _moves(
                [
                    (a["outcome"], b["outcome"])
                    for a, b in zip(rows["before"], rows[variant], strict=True)
                ]
            )
        }
    return report


class _NoFaces:
    def detect(self, image: bytes) -> Any:
        return {"status": "ok", "boxes": []}


def _redactor(detector: Any, face: Any) -> Callable[[bytes], bytes]:
    from app.imaging import redact

    def run(image: bytes) -> bytes:
        return redact(image, plate_detector=detector, face_detector=face).jpeg

    return run


def lighting_set(revision: str) -> dict[str, Any]:
    from scripts import eval_plate_lighting as epl

    found, _, _ = detectors(revision)
    report: dict[str, Any] = {}
    for which in epl.SETS:
        variants = list(epl.variants(which))
        outcomes = {
            v: [epl.outcome(x, _redactor(d, _NoFaces())) for x in variants]
            for v, d in found.items()
        }
        report[which] = {v: {"photos": len(variants), **Counter(outcomes[v])} for v in VARIANTS}
        for v in ("after", "sure_holds"):
            report[which][v]["against_before"] = {
                "photos_moved": _moves(list(zip(outcomes["before"], outcomes[v], strict=True)))
            }
    return report


def fixture_set(revision: str) -> dict[str, Any]:
    from app.imaging import RedactionHeld
    from harness import image_blur

    found, face, _ = detectors(revision)
    cases = image_blur.fixture_cases()
    report: dict[str, Any] = {}
    for variant, detector in found.items():
        outcomes: Counter[str] = Counter()
        for case in cases:
            try:
                sent = _redactor(detector, face)(case.image)
            except RedactionHeld as held:
                outcomes[f"held:{held.reason}"] += 1
                continue
            blurred = all(image_blur.is_blurred(case.image, sent, b) for b in case.boxes)
            outcomes["sent_blurred" if blurred else "sent_sharp"] += 1
        report[variant] = {"photos": len(cases), **outcomes}
    return report


def newly_sharp(report: dict[str, Any]) -> int:
    """Plates (or variants) `after` sends sharp that `before` did not, in one set's report."""
    if "after" in report and "against_before" in report["after"]:
        return int(report["after"]["against_before"].get("plates_newly_sent_sharp", 0))
    if "after" in report:  # fixtures: no per-photo pairing needed, any sharp counts
        return int(report["after"].get("sent_sharp", 0))
    return sum(
        int(moves.get("sent_blurred -> sent_sharp", 0) + moves.get("held -> sent_sharp", 0))
        for part in report.values()
        for moves in [part["after"]["against_before"]["photos_moved"]]
    )


def run(name: str, revision: str) -> dict[str, Any]:
    if name == "damage":
        return damage_set(revision)
    if name == "lighting":
        return lighting_set(revision)
    if name == "fixtures":
        return fixture_set(revision)
    return plate_set(name, revision)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--split", choices=(*SETS, "all"), default="all")
    parser.add_argument("--before", default=BEFORE, help="git revision of the redactor before")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    if not (PLATES / "test").is_dir():
        print(f"plate set not found under {PLATES}")  # noqa: T201
        return 2
    revision = subprocess.run(  # noqa: S603  # nosec B603 B607
        ["git", "rev-parse", "--short", args.before],  # noqa: S607
        check=True,
        capture_output=True,
        text=True,
        cwd=ROOT,
    ).stdout.strip()
    worst = 0
    args.out.mkdir(parents=True, exist_ok=True)
    for name in SETS if args.split == "all" else (args.split,):
        report = run(name, revision)
        doc = {
            "set": name,
            "date": datetime.now(UTC).date().isoformat(),
            "model_calls": 0,
            "detectors": {
                "before": f"VouchedPlateDetector at {revision} (ADR-157)",
                "after": "VouchedPlateDetector today (ADR-160)",
                "sure_holds": "today's, with any sure box above the cap holding the photo",
            },
            **report,
        }
        (args.out / f"{name}.json").write_text(json.dumps(doc, indent=1) + "\n", "utf-8")
        new = newly_sharp(report)
        worst = max(worst, new)
        print(f"{name}: newly sent sharp after ADR-160: {new} -> {args.out}")  # noqa: T201
    return 1 if worst else 0


if __name__ == "__main__":
    sys.exit(main())
