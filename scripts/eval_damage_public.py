"""Damage stage measured on public labelled photos (W57, W95, W142; ADR-118, ADR-128).

    uv run --env-file .env python -m scripts.eval_damage_public --accept-no-plate  # real model
    uv run python -m scripts.eval_damage_public --fake --accept-no-plate          # no key
    uv run python -m scripts.eval_damage_public --rescore evidence/damage-public/results.json

Inputs: the `test` and `valid` splits of Roboflow's "Car Damages Kaggle v1" (CC BY 4.0,
`data/Car Damages Kaggle.v1i.coco-segmentation/`, not in git), less any source photo the
data generator used for the committed fixtures (scripts/datagen/photos.py).

Each photo goes through the code the app uses for one photo (app/damage.py): the
redactor `app.imaging.redact` (Exif removed, plates and faces blurred, the default
detectors of ADR-056) and `damage._assess` (the gateway call with purpose "damage", the
same prompt, the reply read into the stage's vocabulary). No second prompt, no direct
OpenAI call.

The redactor holds a photo in which it finds no plate (`image_plate_not_found`). The
dataset's photos are damage close-ups and most show no plate, so a strict run would send
almost none. With `--accept-no-plate` (ADR-118) a photo whose only problem is that no
plate was found is still sent, for this evaluation only: the plate detector's answer
"ok, no boxes" is replaced by one 1-pixel box in the corner, so `redact` runs every other
step unchanged (faces and any plate found blurred, Exif removed). Each image records its
strict outcome too, so the hold rate of the app as it is stays measured.

Ground truth: the set of damage types of an image's COCO annotations, mapped
Scratch->scratch, Dent->dent, Broken part->broken, Missing part->missing, Cracked->crack,
and Paint chip, Corrosion, Flaking->other. The dataset labels no part and no severity, so
neither is scored.

Predictions are scored after PREDICTED_AS (ADR-128): the stage's `deformation` counts as
the dataset's Dent, whose labels cover whole-panel deformation too (checked on the train
split, which the evaluation never uses). This is an evaluation mapping, not a model
change, so every summary also carries the scores under ADR-118's mapping (`deformation`
not scored) and a naive baseline ("dent and scratch" on every assessed photo) on the same
photos. `results.json` keeps the stage's own codes.

Outputs (`--out`, default evidence/damage-public/<prompt version>/): `results.json` (per
image: file name, split, truth types, predicted types, outcome, held reason code; never
model free text) and `summary.json` (counts, metrics, model, date, commit, calls, tokens,
cost estimate). `--rescore RESULTS` reads a `results.json` of an earlier run and writes
`rescored.json` beside it, with no model call and no photo read.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
import threading
from collections import Counter
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from app import damage
from app.imaging import Detector, RedactedImage, RedactionHeld, redact
from app.llm import gateway as llm_gateway
from scripts.datagen import photos as datagen_photos

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATASET = ROOT / "data" / "Car Damages Kaggle.v1i.coco-segmentation"
DEFAULT_OUT = ROOT / "evidence" / "damage-public" / damage.PROMPT_VERSION
SPLITS = ("test", "valid")
ANNOTATIONS = "_annotations.coco.json"

# Dataset class -> the stage's damage type (ADR-118).
TYPE_MAP: dict[str, str] = {
    "Scratch": "scratch",
    "Dent": "dent",
    "Broken part": "broken",
    "Missing part": "missing",
    "Cracked": "crack",
    "Paint chip": "other",
    "Corrosion": "other",
    "Flaking": "other",
}
SCORED = ("scratch", "dent", "broken", "missing", "crack")  # micro averages over these
UNLABELLED = ("deformation",)  # the stage names it, the dataset never does
# A stage type scored as a dataset type (ADR-128). ADR-118's mapping is the empty one.
PREDICTED_AS: dict[str, str] = {"deformation": "dent"}
ADR118_PREDICTED_AS: dict[str, str] = {}
# The naive baseline: these types answered for every assessed photo.
BASELINE_TYPES = ("dent", "scratch")

# Business case 4.1, gpt-6-luna, INR per million tokens (checked 2026-12-12).
PRICE_IN = Decimal("9.27")
PRICE_CACHED = Decimal("0.93")
PRICE_OUT = Decimal("46.35")

# What `--fake` answers for every photo: plumbing only, it says nothing about quality.
FAKE_REPLY = {
    "damages": [
        {"part": "front_bumper", "type": "dent", "severity": "minor"},
        {"part": "bonnet", "type": "scratch", "severity": "minor"},
    ]
}


@dataclass(frozen=True)
class Item:
    file_name: str
    split: str
    path: Path
    truth: frozenset[str]


@dataclass
class Result:
    file_name: str
    split: str
    truth: list[str]
    predicted: list[str] = field(default_factory=list)
    outcome: str = "held"  # assessed | held
    held_reason: str | None = None
    plate: str | None = None  # found | none_accepted (None when held before)
    strict_outcome: str = "held"  # what the app as it is would do: sent | held
    strict_reason: str | None = None

    def as_json(self) -> dict[str, Any]:
        return {
            "file_name": self.file_name,
            "split": self.split,
            "truth_types": self.truth,
            "predicted_types": self.predicted,
            "outcome": self.outcome,
            "held_reason": self.held_reason,
            "plate": self.plate,
            "strict_outcome": self.strict_outcome,
            "strict_reason": self.strict_reason,
        }


# --- the dataset ---


def _stem(file_name: str) -> str:
    """'Car-damages-645_png.rf.<digest>.jpg' -> 'Car-damages-645'."""
    return Path(file_name).name.split("_png.rf.")[0].split(".rf.")[0]


def fixture_stems() -> frozenset[str]:
    """The source photos of the committed fixtures (scripts/datagen/photos.py)."""
    return frozenset(_stem(source.path) for source in datagen_photos.SOURCES.values())


def load(dataset: Path, splits: Iterable[str] = SPLITS) -> tuple[list[Item], int]:
    """Labelled images of the splits, and how many were left out as fixture sources."""
    excluded_stems = fixture_stems()
    items: list[Item] = []
    excluded = 0
    for split in splits:
        coco = json.loads((dataset / split / ANNOTATIONS).read_text(encoding="utf-8"))
        names = {c["id"]: c["name"] for c in coco["categories"]}
        truth: dict[int, set[str]] = {image["id"]: set() for image in coco["images"]}
        for annotation in coco["annotations"]:
            mapped = TYPE_MAP.get(names.get(annotation["category_id"], ""))
            if mapped is not None and annotation["image_id"] in truth:
                truth[annotation["image_id"]].add(mapped)
        for image in sorted(coco["images"], key=lambda i: i["file_name"]):
            if _stem(image["file_name"]) in excluded_stems:
                excluded += 1
                continue
            items.append(
                Item(
                    file_name=image["file_name"],
                    split=split,
                    path=dataset / split / image["file_name"],
                    truth=frozenset(truth[image["id"]]),
                )
            )
    return items, excluded


# --- the app's path for one photo ---


class _AcceptNoPlate:
    """The plate detector, except that "ok, no plate" becomes one 1-pixel box in the
    corner, so `redact` carries on (ADR-118, evaluation only). Every other answer
    (boxes found, uncertain, failure) is passed on as it is."""

    def __init__(self, inner: Detector) -> None:
        self._inner = inner
        self.replaced = False

    def detect(self, image: bytes) -> dict[str, Any]:
        answer = self._inner.detect(image)
        if isinstance(answer, dict) and answer.get("status") == "ok" and answer.get("boxes") == []:
            self.replaced = True
            return {"status": "ok", "boxes": [{"box": [0, 0, 1, 1], "confidence": 0.0}]}
        return answer


def redacted(
    item: Item, plate: Detector, face: Detector, accept_no_plate: bool
) -> tuple[Result, RedactedImage | None]:
    """The photo through the app's redactor; the strict outcome is recorded either way."""
    result = Result(item.file_name, item.split, sorted(item.truth))
    wrapper = _AcceptNoPlate(plate)
    try:
        image = redact(item.path.read_bytes(), plate_detector=wrapper, face_detector=face)
    except RedactionHeld as held:
        result.held_reason = result.strict_reason = held.reason
        return result, None
    if wrapper.replaced:
        result.strict_reason = "image_plate_not_found"
        if not accept_no_plate:
            result.held_reason = "image_plate_not_found"
            return result, None
        result.plate = "none_accepted"
    else:
        result.strict_outcome = "sent"
        result.plate = "found"
    return result, image


def assessed(gateway: llm_gateway.LLMGateway, result: Result, image: RedactedImage) -> Result:
    """The gateway call and reply reading of app/damage.py for one redacted photo."""
    try:
        damages = damage._assess(gateway, result.file_name, image)
    except damage._PhotoHeld as held:
        result.held_reason = held.reason
        return result
    result.outcome = "assessed"
    result.predicted = sorted({d.type for d in damages})
    return result


# --- metrics ---


def _ratio(numerator: int, denominator: int) -> float | None:
    return round(numerator / denominator, 4) if denominator else None


def scored(predicted: Iterable[str], predicted_as: dict[str, str]) -> set[str]:
    """The stage's types as the dataset's, under a mapping such as PREDICTED_AS."""
    return {predicted_as.get(kind, kind) for kind in predicted}


def metrics(results: list[Result], predicted_as: dict[str, str] | None = None) -> dict[str, Any]:
    """Image-level multi-label precision and recall over the assessed photos, with the
    predictions read through `predicted_as` (default PREDICTED_AS, ADR-128). A held photo
    is neither a hit nor a miss: it is counted under `held`."""
    mapping = PREDICTED_AS if predicted_as is None else predicted_as
    done = [r for r in results if r.outcome == "assessed"]
    held = [r for r in results if r.outcome == "held"]
    guessed = {id(r): scored(r.predicted, mapping) for r in done}
    per_type: dict[str, dict[str, Any]] = {}
    for kind in (*SCORED, "other"):
        tp = sum(1 for r in done if kind in r.truth and kind in guessed[id(r)])
        fp = sum(1 for r in done if kind not in r.truth and kind in guessed[id(r)])
        fn = sum(1 for r in done if kind in r.truth and kind not in guessed[id(r)])
        per_type[kind] = {
            "true_positive": tp,
            "false_positive": fp,
            "false_negative": fn,
            "support": tp + fn,
            "precision": _ratio(tp, tp + fp),
            "recall": _ratio(tp, tp + fn),
        }
    tp = sum(per_type[k]["true_positive"] for k in SCORED)
    fp = sum(per_type[k]["false_positive"] for k in SCORED)
    fn = sum(per_type[k]["false_negative"] for k in SCORED)
    precision, recall = _ratio(tp, tp + fp), _ratio(tp, tp + fn)
    f1 = (
        round(2 * precision * recall / (precision + recall), 4)
        if precision is not None and recall is not None and precision + recall > 0
        else None
    )
    damaged = [r for r in done if r.truth]
    return {
        "predicted_as": dict(mapping),
        "photos": len(results),
        "assessed": len(done),
        "held": len(held),
        "held_reasons": dict(sorted(Counter(r.held_reason or "" for r in held).items())),
        "per_type": per_type,
        "micro_scored_types": {
            "types": list(SCORED),
            "true_positive": tp,
            "false_positive": fp,
            "false_negative": fn,
            "precision": precision,
            "recall": recall,
            "f1": f1,
        },
        "any_damage": {
            "labelled_damaged": len(damaged),
            "detected": sum(1 for r in damaged if r.predicted),
            "rate": _ratio(sum(1 for r in damaged if r.predicted), len(damaged)),
        },
        "unlabelled_types_predicted": {
            kind: sum(1 for r in done if kind in r.predicted) for kind in UNLABELLED
        },
    }


def baseline(results: list[Result]) -> list[Result]:
    """The same photos, with BASELINE_TYPES answered for every assessed one."""
    return [
        Result(
            r.file_name,
            r.split,
            r.truth,
            predicted=list(BASELINE_TYPES) if r.outcome == "assessed" else [],
            outcome=r.outcome,
            held_reason=r.held_reason,
        )
        for r in results
    ]


def scorecard(results: list[Result]) -> dict[str, Any]:
    """Before, after and baseline on the same photos: the scores under ADR-128's and
    ADR-118's mappings, and the naive baseline's."""
    return {
        "metrics": metrics(results, PREDICTED_AS),
        "metrics_adr118_mapping": metrics(results, ADR118_PREDICTED_AS),
        "baseline_dent_scratch": metrics(baseline(results), PREDICTED_AS),
    }


def read_results(path: Path) -> list[Result]:
    """The rows of an earlier run's results.json, as written by `write`."""
    rows = json.loads(path.read_text(encoding="utf-8"))
    return [
        Result(
            file_name=row["file_name"],
            split=row["split"],
            truth=list(row["truth_types"]),
            predicted=list(row["predicted_types"]),
            outcome=row["outcome"],
            held_reason=row["held_reason"],
            plate=row["plate"],
            strict_outcome=row["strict_outcome"],
            strict_reason=row["strict_reason"],
        )
        for row in rows
    ]


def rescore(path: Path) -> dict[str, Any]:
    """An earlier run's results scored again (ADR-128), with no model call."""
    results = read_results(path)
    return {
        "rescored_from": path.name,
        "type_map": TYPE_MAP,
        **scorecard(results),
        "metrics_plate_found_only": metrics([r for r in results if r.plate == "found"]),
    }


def strict_counts(results: list[Result]) -> dict[str, Any]:
    """What the app as it is would do with these photos: sent, or held and why."""
    return {
        "sent": sum(1 for r in results if r.strict_outcome == "sent"),
        "held": dict(
            sorted(Counter(r.strict_reason for r in results if r.strict_outcome == "held").items())
        ),
    }


# --- usage and cost (ADR-108's llm.usage records) ---


class UsageCounter(logging.Handler):
    """Adds up the numbers of every `llm.usage` record; nothing else is kept."""

    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.calls = 0
        self.tokens = Counter[str]()
        self._lock_counts = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        if record.getMessage() != "llm.usage":
            return
        with self._lock_counts:
            self.calls += 1
            for name in ("tokens_in", "tokens_cached", "tokens_out", "retries"):
                value = getattr(record, name, None)
                if isinstance(value, int):
                    self.tokens[name] += value

    def summary(self) -> dict[str, Any]:
        uncached = self.tokens["tokens_in"] - self.tokens["tokens_cached"]
        cost = (
            Decimal(uncached) * PRICE_IN
            + Decimal(self.tokens["tokens_cached"]) * PRICE_CACHED
            + Decimal(self.tokens["tokens_out"]) * PRICE_OUT
        ) / Decimal(1_000_000)
        return {
            "answered_calls_with_usage": self.calls,
            **{name: self.tokens[name] for name in ("tokens_in", "tokens_cached", "tokens_out")},
            "retries": self.tokens["retries"],
            "cost_inr_estimate": str(cost.quantize(Decimal("0.0001"), ROUND_HALF_UP)),
            "prices_inr_per_million": {
                "input": str(PRICE_IN),
                "cached": str(PRICE_CACHED),
                "output": str(PRICE_OUT),
                "source": "business case 4.1, gpt-6-luna, checked 2026-12-12",
            },
        }


# --- the run ---


@dataclass
class Run:
    results: list[Result]
    excluded: int
    model_calls: int


def evaluate(
    items: list[Item],
    gateway: llm_gateway.LLMGateway,
    plate: Detector,
    face: Detector,
    *,
    accept_no_plate: bool,
    concurrency: int = 4,
    excluded: int = 0,
    progress: Callable[[int, int], None] | None = None,
) -> Run:
    """Redact every photo one at a time (the detectors are not shared across threads),
    then send the released ones with at most `concurrency` calls in flight."""
    staged = [redacted(item, plate, face, accept_no_plate) for item in items]
    to_send = [(result, image) for result, image in staged if image is not None]
    done = 0
    lock = threading.Lock()

    def one(pair: tuple[Result, RedactedImage]) -> Result:
        nonlocal done
        out = assessed(gateway, *pair)
        with lock:
            done += 1
            if progress is not None:
                progress(done, len(to_send))
        return out

    with ThreadPoolExecutor(max_workers=max(1, concurrency)) as pool:
        list(pool.map(one, to_send))
    return Run([result for result, _ in staged], excluded, len(to_send))


def build_gateway(fake: bool) -> tuple[llm_gateway.LLMGateway, Any]:
    """The app's gateway on its own state; with `fake`, the tests' stand-in model."""
    state = SimpleNamespace()
    llm_gateway.install(state)
    if fake:
        from tests.support.llm import FakeLLM

        stand_in = FakeLLM()
        stand_in.respond("damage", FAKE_REPLY)
        state.llm_transport = stand_in
    return state.llm_gateway, state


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


def summary(run: Run, usage: UsageCounter, *, mode: str, accept_no_plate: bool) -> dict[str, Any]:
    return {
        "dataset": datagen_photos.DATASET,
        "dataset_url": datagen_photos.DATASET_URL,
        "splits": list(SPLITS),
        "type_map": TYPE_MAP,
        "not_scored": ["part", "severity (the dataset labels neither)"],
        "mode": mode,
        "accept_no_plate": accept_no_plate,
        "model": llm_gateway.MODEL if mode == "real" else "fake (tests.support.llm.FakeLLM)",
        "prompt_version": damage.PROMPT_VERSION,
        "date": datetime.now(UTC).date().isoformat(),
        "commit": _commit(),
        "excluded_fixture_sources": run.excluded,
        "model_calls": run.model_calls,
        "strict_app_path": strict_counts(run.results),
        **scorecard(run.results),
        "metrics_plate_found_only": metrics([r for r in run.results if r.plate == "found"]),
        "usage": usage.summary(),
    }


def write(out: Path, run: Run, summary_doc: dict[str, Any]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    rows = [r.as_json() for r in sorted(run.results, key=lambda r: (r.split, r.file_name))]
    (out / "results.json").write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summary_doc, indent=1) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fake", action="store_true", help="the tests' stand-in model")
    parser.add_argument("--accept-no-plate", action="store_true", help="ADR-118, see above")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--limit", type=int, default=None, help="first N photos only")
    parser.add_argument("--concurrency", type=int, default=4)
    parser.add_argument("--rescore", type=Path, default=None, help="an earlier results.json")
    args = parser.parse_args(argv)

    if args.rescore is not None:
        doc = rescore(args.rescore)
        out = args.rescore.parent / "rescored.json"
        out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8")
        print(_headline(doc) + f" -> {out}")  # noqa: T201
        return 0

    if not args.fake and not os.environ.get("OPENAI_API_KEY", "").strip():
        print("OPENAI_API_KEY is not set: run with --env-file .env, or use --fake.")  # noqa: T201
        return 2
    if not (args.dataset / SPLITS[0] / ANNOTATIONS).is_file():
        print(f"dataset not found under {args.dataset}")  # noqa: T201
        return 2

    items, excluded = load(args.dataset)
    if args.limit is not None:
        items = items[: args.limit]
    gateway, _state = build_gateway(args.fake)
    usage = UsageCounter()
    app_logger = logging.getLogger("app")
    app_logger.addHandler(usage)
    app_logger.setLevel(logging.INFO)

    from app.imaging.detectors import default_face_detector, default_plate_detector

    def progress(done: int, total: int) -> None:
        if done == total or done % 10 == 0:
            print(f"  sent {done}/{total}", file=sys.stderr)  # noqa: T201

    print(f"{len(items)} photos ({excluded} fixture sources left out); redacting")  # noqa: T201
    run = evaluate(
        items,
        gateway,
        default_plate_detector(),
        default_face_detector(),
        accept_no_plate=args.accept_no_plate,
        concurrency=args.concurrency,
        excluded=excluded,
        progress=progress,
    )
    app_logger.removeHandler(usage)
    doc = summary(
        run, usage, mode="fake" if args.fake else "real", accept_no_plate=args.accept_no_plate
    )
    write(args.out, run, doc)
    m = doc["metrics"]
    print(  # noqa: T201
        f"assessed {m['assessed']}, held {m['held']} {m['held_reasons']}; "
        + _headline(doc)
        + f"; any-damage rate {m['any_damage']['rate']}; "
        f"cost Rs {doc['usage']['cost_inr_estimate']} -> {args.out}"
    )
    return 0


def _headline(doc: dict[str, Any]) -> str:
    parts = []
    for key, name in (
        ("metrics", "ADR-128"),
        ("metrics_adr118_mapping", "ADR-118"),
        ("baseline_dent_scratch", "baseline"),
    ):
        micro = doc[key]["micro_scored_types"]
        parts.append(f"{name} P {micro['precision']} R {micro['recall']} F1 {micro['f1']}")
    return "; ".join(parts)


if __name__ == "__main__":
    sys.exit(main())
