"""The app's OCR on public, non-generated scans (ADR-161, item 4): CORD v2 test split.

CORD (naver-clova-ix/cord-v2, CC BY 4.0, 100 test receipts photographed in Indonesia) is
read the way intake reads an image (app.intake.readers.read, local Tesseract). Counted:

- word recall: share of the annotated words (two or more letters or digits) found among
  the OCR's words, compared case- and punctuation-free; order is not used, so a layout
  Tesseract reads in another order is not penalised;
- total read: the receipt's total price (digits only) appears in the OCR text;
- item names read: each line item's name appears (compact) in the OCR text.

A receipt the OCR returns no text for stays in every denominator, as all missed.

The parquet stays under data/ (git-ignored); only counts and rates are written.
Run: uv run python -m scripts.datagen.nearreal.measure_public_ocr
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

from app.domain import IntakeKind
from app.intake import readers
from scripts.datagen.nearreal.measure_ocr import compact

DEFAULT_PARQUET = Path("data/public_ocr/cord/test.parquet")
DEFAULT_OUT = Path("evidence/near-real-data/public_ocr.json")


def words(text: str) -> list[str]:
    return [w for w in (compact(part) for part in text.split()) if len(w) >= 2]


def digits(text: str) -> str:
    return "".join(c for c in text if c.isdigit())


def items(parse: dict[str, Any]) -> list[str]:
    menu = parse.get("menu", [])
    menu = menu if isinstance(menu, list) else [menu]
    return [m["nm"] for m in menu if isinstance(m, dict) and isinstance(m.get("nm"), str)]


def score(truth: dict[str, Any], text: str) -> dict[str, Any]:
    """Counts for one receipt from its CORD ground truth and the OCR text."""
    annotated = [w["text"] for line in truth["valid_line"] for w in line["words"]]
    expected = words(" ".join(annotated))
    read = set(words(text))
    total = truth["gt_parse"].get("total", {})
    total = total.get("total_price") if isinstance(total, dict) else None
    names = [compact(n) for n in items(truth["gt_parse"]) if compact(n)]
    flat = compact(text)
    return {
        "words": len(expected),
        "words_read": sum(w in read for w in expected),
        "total": total is not None and bool(digits(total)),
        "total_read": total is not None
        and bool(digits(total))
        and digits(total) in digits(text.replace(" ", "")),
        "items": len(names),
        "items_read": sum(n in flat for n in names),
    }


def summarise(rows: list[dict[str, Any]], seconds: list[float], failed: int) -> dict[str, Any]:
    def rate(hit: int, total: int) -> dict[str, Any]:
        return {"hit": hit, "total": total, "value": round(hit / total, 4) if total else None}

    recalls = [r["words_read"] / r["words"] for r in rows if r["words"]]
    return {
        "statement": "Public photographed receipts (CORD v2 test, CC BY 4.0), not Indian "
        "claim documents; read by the app's own OCR.",
        "dataset": "naver-clova-ix/cord-v2 test split",
        "documents": len(rows),
        "ocr_returned_no_text": failed,
        "word_recall": rate(sum(r["words_read"] for r in rows), sum(r["words"] for r in rows)),
        "word_recall_median_per_receipt": round(statistics.median(recalls), 4) if recalls else None,
        "total_read": rate(sum(r["total_read"] for r in rows), sum(r["total"] for r in rows)),
        "item_names_read": rate(sum(r["items_read"] for r in rows), sum(r["items"] for r in rows)),
        "seconds_per_document_mean": round(statistics.mean(seconds), 2) if seconds else None,
    }


def measure(parquet: Path, limit: int | None) -> dict[str, Any]:
    import pyarrow.parquet as pq

    table = pq.read_table(parquet)
    rows: list[dict[str, Any]] = []
    seconds: list[float] = []
    failed = 0
    for i in range(table.num_rows if limit is None else min(limit, table.num_rows)):
        image = table.column("image")[i].as_py()["bytes"]
        truth = json.loads(table.column("ground_truth")[i].as_py())
        started = time.monotonic()
        reading = readers.read(IntakeKind.DOCUMENT, image, "image/png")
        seconds.append(time.monotonic() - started)
        text = "\n".join(page.text or "" for page in reading.pages)
        if not text.strip():
            failed += 1  # no text: every annotated word, total and item counts as missed
        rows.append(score(truth, text))
    return summarise(rows, seconds, failed)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parquet", type=Path, default=DEFAULT_PARQUET)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args(argv)
    if readers.tesseract_path() is None:
        sys.stderr.write("tesseract is not installed: OCR cannot be measured\n")
        return 2
    result = measure(args.parquet, args.limit)
    args.out.write_text(json.dumps(result, indent=1) + "\n", "utf-8")
    sys.stdout.write(json.dumps(result, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
