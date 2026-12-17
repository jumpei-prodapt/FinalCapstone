"""The app's OCR and recognisers on the canary licence cards (W307). No key, no network.

    uv run python -m scripts.datagen.licence_cards.generate --values canary --count 6 \\
        --out data/licence_cards/canary
    uv run python -m scripts.datagen.licence_cards.measure --cards data/licence_cards/canary

Every image of the manifest (front and back, four renders: clean, phone, small, copy) is
read the way intake reads it (app.intake.readers.read, local Tesseract). For each sensitive
value the card prints (licence number, name, address, mobile and emergency number):

- read: the OCR text holds the value exactly, ignoring case, spaces and punctuation;
- seen: the OCR text holds the value or a misreading of it (within a fifth of its length,
  as scripts/datagen/nearreal/measure_ocr.py counts it);
- licence as licence: on a side whose licence number is seen, the recognisers alone put a
  licence token (tok_lic_) in the text; a misread prefix ("TNO9Y") can make them take the
  digits for an account number instead, which hides them but under the wrong class;
- left in clear: of the values seen, those still in the text after tokenisation, (a) with
  the recognisers alone (nothing declared: a card arriving without a claim form) and (b)
  with the claim's declared values as known values, as intake tokenises.

Writes counts only (`--out`, default evidence/licence-cards/measure.json); never a value.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet

from app.domain import IntakeKind
from app.intake import readers
from app.privacy.free_text import RecognitionFailed, tokenise_for_measurement_only
from app.privacy.tokens import CLASS_PREFIX, Tokenizer
from scripts.datagen.nearreal.measure_ocr import compact, survives

TOKENIZER = Tokenizer("licence-card-measure-pepper-not-secret", Fernet.generate_key().decode())
DEFAULT_OUT = Path("evidence/licence-cards/measure.json")
SENSITIVE = {
    "licence_number": "personal.licence",
    "name": "personal.name",
    "address": "personal.address",
    "mobile_number": "personal.phone",
    "emergency_number": "personal.phone",
}


def score(values: dict[str, str], text: str, known: dict[str, str]) -> dict[str, Any]:
    """Counts for one image: per printed sensitive field, read / seen / left in clear."""
    fields: dict[str, dict[str, Any]] = {}
    outs: dict[str, str | None] = {}
    refused: dict[str, str | None] = {}
    for mode, declared in (("recognisers", {}), ("declared", known)):
        try:
            outs[mode] = tokenise_for_measurement_only(TOKENIZER, text, declared).text
            refused[mode] = None
        except RecognitionFailed as failed:
            outs[mode], refused[mode] = None, failed.reason
    for field, value in values.items():
        seen = survives(value, text)
        row: dict[str, Any] = {"read": compact(value) in compact(text), "seen": seen}
        for mode, out in outs.items():
            # A refused text keeps nothing, so nothing is left in clear.
            row[f"left_{mode}"] = seen and out is not None and survives(value, out)
        if field == "licence_number":
            out = outs["recognisers"]
            prefix = f"tok_{CLASS_PREFIX['personal.licence']}_"
            row["as_licence"] = seen and out is not None and prefix in out
        fields[field] = row
    return {"fields": fields, "refused": refused}


def measure(cards: Path) -> dict[str, Any]:
    expected = {r["case_id"]: r for r in json.loads((cards / "expected.json").read_text("utf-8"))}
    rows: list[dict[str, Any]] = []
    for line in (cards / "manifest.jsonl").read_text("utf-8").splitlines():
        image = json.loads(line)
        front = expected[image["case_id"]]["front"]
        known = {front[f]: TOKENIZER.token_for(cls, front[f]) for f, cls in SENSITIVE.items()}
        values = {
            f: v["value"] for f, v in image["fields"].items() if f in SENSITIVE and v["value"]
        }
        mime = "image/png" if image["file"].endswith(".png") else "image/jpeg"
        started = time.monotonic()
        reading = readers.read(IntakeKind.DOCUMENT, (cards / image["file"]).read_bytes(), mime)
        seconds = time.monotonic() - started
        text = "\n".join(page.text or "" for page in reading.pages)
        row = score(values, text, known)
        row.update(variant=image["variant"], side=image["side"], seconds=seconds)
        rows.append(row)
    return summarise(rows)


def _rate(hit: int, total: int) -> dict[str, Any]:
    return {"hit": hit, "total": total, "value": round(hit / total, 4) if total else None}


def _counts(rows: list[dict[str, Any]], by: str | None) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        for field, f in row["fields"].items():
            key = SENSITIVE[field] if by == "class" else row["variant"]
            groups[key].append(f)
    out: dict[str, Any] = {}
    for key, fs in sorted(groups.items()):
        seen = [f for f in fs if f["seen"]]
        out[key] = {
            "printed": len(fs),
            "read_exact": _rate(sum(f["read"] for f in fs), len(fs)),
            "seen_incl_misreads": _rate(len(seen), len(fs)),
            "left_in_clear_recognisers_only": _rate(
                sum(f["left_recognisers"] for f in seen), len(seen)
            ),
            "left_in_clear_with_declared": _rate(sum(f["left_declared"] for f in seen), len(seen)),
        }
    return out


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    refused = {
        mode: sum(r["refused"][mode] is not None for r in rows)
        for mode in ("recognisers", "declared")
    }
    every = [f for r in rows for f in r["fields"].values()]
    seen = [f for f in every if f["seen"]]
    return {
        "statement": "Synthetic Form 7-like licence cards (owner's OCR pack generator) printing "
        "the test canaries; read by the app's own OCR and tokenised by its own recognisers.",
        "images": len(rows),
        "texts_refused": refused,
        "all": {
            "printed": len(every),
            "read_exact": _rate(sum(f["read"] for f in every), len(every)),
            "seen_incl_misreads": _rate(len(seen), len(every)),
            "left_in_clear_recognisers_only": _rate(
                sum(f["left_recognisers"] for f in seen), len(seen)
            ),
            "left_in_clear_with_declared": _rate(sum(f["left_declared"] for f in seen), len(seen)),
        },
        "licence_tokenised_as_licence_recognisers_only": _rate(
            sum(f.get("as_licence", False) for f in seen),
            sum("as_licence" in f for f in seen),
        ),
        "by_variant": _counts(rows, "variant"),
        "by_class": _counts(rows, "class"),
        "seconds_per_image_mean": round(statistics.mean(r["seconds"] for r in rows), 2)
        if rows
        else None,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cards", type=Path, required=True)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    if readers.tesseract_path() is None:
        sys.stderr.write("tesseract is not installed: OCR cannot be measured\n")
        return 2
    result = measure(args.cards)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=1) + "\n", "utf-8")
    sys.stdout.write(json.dumps(result, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
