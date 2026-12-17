"""OCR accuracy per degradation level, and what tokenisation leaves of the values a scan
shows (W144, W148). No key, no network.

    uv run python -m scripts.datagen.nearreal.measure_ocr [--sample data/near_real] [--per-level 40]

Every scanned document of the sample (or the first --per-level of each kind and level) is
read the way intake reads it (app.intake.readers.read: the local Tesseract), then:

- character error rate: edit distance between the page's ground-truth text and the OCR
  text, both with runs of whitespace made one space, over the ground truth's length;
- field accuracy: a printed value (garage, total, plate, FIR number, licence number ...)
  counts as read when the OCR text holds it exactly, ignoring case and spaces;
- OCR confidence as intake stores it, and the share of pages under the review threshold
  of ADR-041 (0.8), whose facts all go to a person;
- tokenisation as intake does it (the claim's declared values as known values, then the
  recognisers): refused texts (fail closed, the document keeps no text), and for each
  sensitive value printed on the page whether any of it is left in clear, allowing for
  OCR misreads (an approximate match within a fifth of the value's length).

Writes counts only (`--out`, default evidence/near-real-data/ocr.json); never a value.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import defaultdict
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet

from app.domain import IntakeKind
from app.extraction import OCR_REVIEW_THRESHOLD
from app.intake import readers
from app.privacy.free_text import RecognitionFailed, tokenise_for_measurement_only
from app.privacy.tokens import Tokenizer

ROOT = Path(__file__).resolve().parents[3]
TOKENIZER = Tokenizer("ocr-measure-pepper-not-secret", Fernet.generate_key().decode())
# The claim form's declared values (app.claims.known_values) by identity field.
DECLARED = {
    "name": "personal.name",
    "phone": "personal.phone",
    "email": "personal.email",
    "address": "personal.address",
    "licence": "personal.licence",
    "plate": "vehicle.plate",
    "vin": "vehicle.vin",
    "policy": "policy.number",
    "account": "financial.account",
    "ifsc": "financial.ifsc",
}
# Sensitive values a page of each kind prints (identity field names).
PRINTED = {
    "repair_estimate": ("name", "phone", "plate"),
    "repair_invoice": ("name", "phone", "plate"),
    "police_report": ("name", "phone", "plate"),
    "driving_licence": ("licence", "name", "address"),
}


def normal(text: str) -> str:
    return " ".join(text.split())


def compact(text: str) -> str:
    return "".join(c for c in text.casefold() if c.isalnum())


def edit_distance(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    previous = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        current = [i]
        for j, cb in enumerate(b, start=1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (ca != cb)))
        previous = current
    return previous[-1]


def approximate_in(needle: str, haystack: str) -> int:
    """The smallest edit distance between needle and any substring of haystack (Sellers)."""
    if not needle:
        return 0
    row = [0] * (len(haystack) + 1)
    for i, cn in enumerate(needle, start=1):
        new = [i]
        for j, ch in enumerate(haystack, start=1):
            new.append(min(row[j] + 1, new[j - 1] + 1, row[j - 1] + (cn != ch)))
        row = new
    return min(row)


def survives(value: str, text: str) -> bool:
    """Is the value (or an OCR misreading of it) still in the text in clear?"""
    needle = compact(value)
    if len(needle) < 4:
        return False
    return approximate_in(needle, compact(text)) <= max(1, len(needle) // 5)


def measure(sample: Path, per_level: int | None) -> dict[str, Any]:
    data = json.loads((sample / "cases.json").read_text("utf-8"))
    taken: dict[tuple[str, int], int] = defaultdict(int)
    rows: list[dict[str, Any]] = []
    for claim in data["claims"]:
        ident = claim["identity"]
        known = {
            ident[field]: TOKENIZER.token_for(cls, ident[field]) for field, cls in DECLARED.items()
        }
        for doc in claim["documents"]:
            if doc["format"] != "scan":
                continue
            key = (doc["kind"], doc["level"])
            if per_level is not None and taken[key] >= per_level:
                continue
            taken[key] += 1
            started = time.monotonic()
            reading = readers.read(
                IntakeKind.DOCUMENT, (sample / doc["file"]).read_bytes(), "application/pdf"
            )
            seconds = time.monotonic() - started
            text = "\n".join(page.text or "" for page in reading.pages)
            truth = "\n".join(doc["ground_truth_text"])
            confidences = [p.ocr_confidence for p in reading.pages if p.ocr_confidence is not None]
            fields = {
                name: compact(value) in compact(text) for name, value in doc["readable"].items()
            }
            row: dict[str, Any] = {
                "kind": doc["kind"],
                "level": doc["level"],
                "ocr_status": str(reading.ocr_status),
                "seconds": seconds,
                "cer": edit_distance(normal(truth), normal(text)) / max(1, len(normal(truth))),
                "confidence": min(confidences) if confidences else None,
                "fields": fields,
            }
            try:
                out = tokenise_for_measurement_only(TOKENIZER, text, known).text
                row["refused"] = None
                printed = PRINTED.get(doc["kind"], ())
                row["values"] = {
                    DECLARED[f]: survives(ident[f], out)
                    for f in printed
                    if survives(ident[f], text)
                }
                # Plan B (ADR-164): the medical document's own known values (patient,
                # diagnosis, UHID, ...) read by the OCR and still in clear after tokenising.
                row["medical"] = {
                    f"{item['data_class']}|{i}": survives(item["value"], out)
                    for i, item in enumerate(doc["meta"].get("sensitive", []))
                    if survives(item["value"], text)
                }
                row["other_name_left"] = (
                    survives(claim["other_name"], out)
                    if survives(claim["other_name"], text)
                    else None
                )
            except RecognitionFailed as failed:
                row["refused"] = failed.reason
                row["values"] = {}
                row["medical"] = {}
                row["other_name_left"] = None
            rows.append(row)
    return summarise(rows, plan_b=str(data.get("version", "")).startswith("near-real-plan-b/"))


def summarise(rows: list[dict[str, Any]], *, plan_b: bool = False) -> dict[str, Any]:
    by_level: dict[str, Any] = {}
    for level in sorted({r["level"] for r in rows}):
        group = [r for r in rows if r["level"] == level]
        fields = [ok for r in group for ok in r["fields"].values()]
        conf = [r["confidence"] for r in group if r["confidence"] is not None]
        values = [(cls, left) for r in group for cls, left in r["values"].items()]
        per_class: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        for cls, left in values:
            per_class[cls][0] += int(left)
            per_class[cls][1] += 1
        other = [r["other_name_left"] for r in group if r["other_name_left"] is not None]
        cers = sorted(r["cer"] for r in group)
        by_level[f"L{level}"] = {
            "documents": len(group),
            "ocr_status": _count(r["ocr_status"] for r in group),
            "cer_mean": round(sum(cers) / len(cers), 4),
            "cer_median": round(cers[len(cers) // 2], 4),
            "field_accuracy": {
                "hit": sum(fields),
                "total": len(fields),
                "value": round(sum(fields) / max(1, len(fields)), 4),
            },
            "field_accuracy_by_field": _by_field(group),
            "confidence_mean": round(sum(conf) / len(conf), 4) if conf else None,
            "pages_below_review_threshold": sum(c < OCR_REVIEW_THRESHOLD for c in conf),
            "seconds_per_document_mean": round(sum(r["seconds"] for r in group) / len(group), 2),
            "tokenisation_refused": _count(r["refused"] for r in group if r["refused"]),
            "declared_values_left_in_clear": {
                k: {"left": v[0], "read_by_ocr": v[1]} for k, v in sorted(per_class.items())
            },
            "undeclared_name_left_in_clear": {"left": sum(other), "read_by_ocr": len(other)},
        }
    by_kind = {}
    for kind in sorted({r["kind"] for r in rows}):
        group = [r for r in rows if r["kind"] == kind]
        by_kind[kind] = {
            f"L{level}": round(
                sum(r["cer"] for r in group if r["level"] == level)
                / max(1, sum(1 for r in group if r["level"] == level)),
                4,
            )
            for level in sorted({r["level"] for r in group})
        }
    fields_by_kind: dict[str, Any] = {}
    medical_left: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in rows:
        oks = list(r["fields"].values())
        cell = fields_by_kind.setdefault(r["kind"], {}).setdefault(
            f"L{r['level']}", {"documents": 0, "hit": 0, "total": 0}
        )
        cell["documents"] += 1
        cell["hit"] += sum(oks)
        cell["total"] += len(oks)
        for key, left in r.get("medical", {}).items():
            cls = key.split("|")[0]
            medical_left[cls][0] += int(left)
            medical_left[cls][1] += 1
    # The plan-B breakdowns (ADR-164) only for a plan-B sample: the default run's output
    # keeps the keys it had.
    extra: dict[str, Any] = (
        {
            "field_accuracy_by_kind_and_level": fields_by_kind,
            "field_exact_read_by_field": _by_field_and_level(rows),
            "confidence_vs_errors": _confidence_vs_errors(rows),
        }
        if plan_b
        else {}
    )
    if medical_left:
        extra["medical_values_left_in_clear"] = {
            k: {"left": v[0], "read_by_ocr": v[1]} for k, v in sorted(medical_left.items())
        }
    return {
        "statement": "Synthetic documents made realistic (ADR-135), not production scans.",
        "ocr": "tesseract via app.intake.readers",
        "documents": len(rows),
        "by_level": by_level,
        "cer_mean_by_kind_and_level": by_kind,
        "review_threshold": OCR_REVIEW_THRESHOLD,
        **extra,
    }


def _by_field_and_level(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """kind.field -> exact-read rate per level and over all levels (line items pooled)."""
    out: dict[str, dict[str, list[int]]] = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for r in rows:
        for name, ok in r["fields"].items():
            key = f"{r['kind']}.line_item" if name.startswith("line_") else f"{r['kind']}.{name}"
            for level in (f"L{r['level']}", "all"):
                out[key][level][0] += int(ok)
                out[key][level][1] += 1
    return {
        key: {
            level: {"hit": v[0], "total": v[1], "value": round(v[0] / v[1], 4)}
            for level, v in sorted(levels.items())
        }
        for key, levels in sorted(out.items())
    }


# A document with a character error rate of 0.2 or more counts as misread; one under 0.05
# as read well. Does the page confidence (ADR-139) send the misread ones to review?
MISREAD_CER = 0.2
WELL_READ_CER = 0.05


def _confidence_vs_errors(rows: list[dict[str, Any]]) -> dict[str, Any]:
    def bucket(group: list[dict[str, Any]]) -> dict[str, int]:
        return {
            "documents": len(group),
            "below_review_threshold": sum(
                1
                for r in group
                if r["confidence"] is not None and r["confidence"] < OCR_REVIEW_THRESHOLD
            ),
            "no_confidence": sum(1 for r in group if r["confidence"] is None),
        }

    return {
        "misread_cer_at_least": MISREAD_CER,
        "well_read_cer_below": WELL_READ_CER,
        "misread": bucket([r for r in rows if r["cer"] >= MISREAD_CER]),
        "in_between": bucket([r for r in rows if WELL_READ_CER <= r["cer"] < MISREAD_CER]),
        "well_read": bucket([r for r in rows if r["cer"] < WELL_READ_CER]),
    }


def _by_field(group: list[dict[str, Any]]) -> dict[str, Any]:
    out: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for r in group:
        for name, ok in r["fields"].items():
            key = "line_item" if name.startswith("line_") else f"{r['kind']}.{name}"
            out[key][0] += int(ok)
            out[key][1] += 1
    return {k: {"hit": v[0], "total": v[1]} for k, v in sorted(out.items())}


def _count(items: Any) -> dict[str, int]:
    out: dict[str, int] = defaultdict(int)
    for item in items:
        out[str(item)] += 1
    return dict(sorted(out.items()))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=Path, default=ROOT / "data" / "near_real")
    parser.add_argument("--per-level", type=int, default=None)
    parser.add_argument(
        "--out", type=Path, default=ROOT / "evidence" / "near-real-data" / "ocr.json"
    )
    args = parser.parse_args(argv)
    if readers.tesseract_path() is None:
        sys.stderr.write("tesseract is not installed: OCR cannot be measured\n")
        return 2
    result = measure(args.sample, args.per_level)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=1) + "\n", "utf-8")
    for level, row in result["by_level"].items():
        sys.stdout.write(
            f"{level}: {row['documents']} docs, CER {row['cer_mean']}, fields "
            f"{row['field_accuracy']['value']}, "
            f"confidence {row['confidence_mean']}, below 0.8: "
            f"{row['pages_below_review_threshold']}, "
            f"refused {row['tokenisation_refused']}, left {row['declared_values_left_in_clear']}\n"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
