"""Recogniser and tokeniser recall on realistic synthetic values, per data class (W148,
red line 1). No key, no network.

    uv run python -m scripts.datagen.nearreal.measure_recall [--per-class 300]

The values come from values.py (realistic shapes, written in the ways people write them),
not from the recognisers' rules, and the sentences around them below were written for
this measurement, apart from the recognisers' own measurement
(tests/integration/recogniser_measure.py). Each value is put in one sentence and passed
through the real pipeline (tokenise_for_measurement_only: declared values, recognisers,
self-check), in two settings:

- undeclared: the value is not on the claim form (a relative, a third party, a value the
  claimant did not declare); only the recognisers can find it;
- declared: the claim's own canonical value is a known value, written differently in the
  text, as intake tokenises a claim's documents (app.claims.known_values).

and in three spellings: as written by a person (values.written), and with one or two
OCR-like misreads (values.ocr_noised), as a poor scan gives it; and, from a separate
random stream so the three above are unchanged, a fourth: one character dropped
(`drop_1`), a misread outside the look-alike table the recognisers fold (ADR-138). Each
value counts once as:

    refused        the pipeline refused the whole text (fail closed: nothing stored or sent);
    leaked         half or more of its letters and digits are left in clear: what would
                   reach a prompt; the shape of the missed value (letters as A, digits as
                   9) is kept;
    partly_masked  some, but under half, are left in clear (an OCR-split piece, a stray
                   letter): counted apart, not as caught;
    masked         every letter and digit is inside a span the pipeline replaces.

The gateway checks a prompt with the same recognisers before any call (ADR-003), so a
value left here is not caught there either; only the canary tripwire is added, and it
knows planted values only.

Over-masking is counted on text with no personal data: garage names, estimate lines with
workshop spellings, the dense wording, and claim numbers of five and six digits.

Writes counts and shapes only (`--out`, default evidence/near-real-data/recall.json).
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet

from app.privacy.free_text import (
    RecognitionFailed,
    ranges_for_measurement_only,
    tokenise_for_measurement_only,
)
from app.privacy.recognisers import find_spans
from app.privacy.tokens import Tokenizer
from scripts.datagen.nearreal import documents, estimates, values, wording

ROOT = Path(__file__).resolve().parents[3]
SEED = 20261217
TOKENIZER = Tokenizer("recall-measure-pepper-not-secret", Fernet.generate_key().decode())
FIELD = {
    "personal.name": "name",
    "personal.phone": "phone",
    "personal.email": "email",
    "personal.address": "address",
    "personal.licence": "licence",
    "personal.pan": "pan",
    "personal.aadhaar": "aadhaar",
    "financial.upi": "upi",
    "vehicle.plate": "plate",
    "vehicle.vin": "vin",
    "vehicle.engine": "engine",
    "financial.account": "account",
    "financial.ifsc": "ifsc",
    "policy.number": "policy",
}
# Classes a claim form declares (app.claims.known_values); the others are never known.
DECLARABLE = {
    "personal.name",
    "personal.phone",
    "personal.email",
    "personal.address",
    "personal.licence",
    "vehicle.plate",
    "vehicle.vin",
    "policy.number",
    "financial.account",
    "financial.ifsc",
}

CONTEXTS: dict[str, tuple[str, ...]] = {
    "personal.name": (
        "This is {v}, the owner of the car.",
        "Insured: {v}",
        "Regards,\n{v}",
        "My brother {v} was driving.",
        "Customer {v} Mobile not given",
        "S/o {v}, resident of the same village.",
        "{v} called twice today.",
        "Kindly contact {v} for the survey.",
    ),
    "personal.phone": (
        "Mobile: {v}",
        "You can reach me on {v} after 6 pm.",
        "Ph {v}",
        "Call me at {v} pls",
        "Contact No. {v}",
        "Cell - {v}",
        "{v} is my whatsapp number",
        "Alternate number {v} (wife)",
    ),
    "personal.email": ("Email: {v}", "write to {v} please", "From: Claimant {v}", "cc {v}"),
    "personal.address": (
        "Address: {v}",
        "I live at {v}.",
        "Please send the surveyor to {v}",
        "Communication address -\n{v}",
        "Resident of {v}",
        "Pick up the car from {v} tomorrow.",
    ),
    "personal.licence": (
        "DL No. {v}",
        "Driving licence {v} valid till 2031",
        "Licence number: {v}",
        "my DL is {v}",
        "D.L. {v} issued by RTO",
    ),
    "personal.pan": (
        "PAN: {v}",
        "PAN card no {v}",
        "For KYC my PAN is {v}.",
        "Income tax PAN {v} attached",
    ),
    "personal.aadhaar": (
        "Aadhaar: {v}",
        "Aadhaar no. {v}",
        "UID {v} copy attached",
        "my aadhar {v}",
    ),
    "financial.upi": ("UPI: {v}", "Send by UPI to {v}", "GPay {v}", "upi id {v}"),
    "vehicle.plate": (
        "Vehicle No: {v}",
        "My car {v} was hit.",
        "Regn No {v} Model Swift",
        "the vehicle {v} is at the garage",
        "Car no. {v}",
        "{v} parked outside",
        "TW {v} came from the wrong side",
    ),
    "vehicle.vin": (
        "Chassis No: {v}",
        "chassis number {v}",
        "VIN {v}",
        "Frame no {v}",
        "Chassis: {v} Engine: see RC",
    ),
    "vehicle.engine": ("Engine No: {v}", "engine number {v}", "Engine {v} as per RC"),
    "financial.account": (
        "Account No: {v}",
        "Please pay into A/c {v}",
        "a/c no {v} SBI",
        "Bank account {v}",
        "Acct {v}",
        "Credit the amount to {v}",
    ),
    "financial.ifsc": ("IFSC: {v}", "IFSC code {v}", "branch code {v}", "Bank IFSC {v}"),
    "policy.number": (
        "Policy No: {v}",
        "my policy {v}",
        "Policy number {v} expires next year",
        "Pol. {v}",
        "Insurance policy {v} renewed",
        "Ref policy {v}",
    ),
}


def _value(rng: random.Random, data_class: str) -> str:
    ident = values.identity(rng)
    if data_class == "personal.name" and rng.random() < 0.3:
        return values.name(rng)[0]  # also the names a claimant writes for others
    return getattr(ident, FIELD[data_class])


def shape(text: str) -> str:
    return re.sub(r"[0-9]", "9", re.sub(r"[A-Za-z]", "A", text))


def classify(text: str, start: int, value: str, known: dict[str, str]) -> str:
    try:
        ranges = ranges_for_measurement_only(TOKENIZER, text, known)
    except RecognitionFailed:
        return "refused"
    covered = {i for r in ranges for i in range(r.start, r.end)}
    alnum = [start + i for i, c in enumerate(value) if c.isalnum()]
    left = sum(1 for i in alnum if i not in covered)
    if left == 0:
        return "masked"
    return "leaked" if left * 2 >= len(alnum) else "partly_masked"


def dropped(text: str, rng: random.Random) -> str:
    """The value with one letter or digit left out, as a poor scan or a hurried typist
    does. Not in the look-alike table the recognisers fold (ADR-138), so it shows how the
    fix does on a misread it was not written for."""
    places = [i for i, c in enumerate(text) if c.isalnum()]
    i = rng.choice(places)
    return text[:i] + text[i + 1 :]


def measure(per_class: int, seed: int) -> dict[str, Any]:
    rng = random.Random(seed)  # noqa: S311 - repeatable synthetic data
    # A separate stream for the dropped-character spelling, so the draws above are the
    # same as before it was added (the before and after numbers stay comparable).
    drop_rng = random.Random(seed + 1)  # noqa: S311
    tally: dict[str, Counter[str]] = defaultdict(Counter)
    variants: dict[str, Counter[str]] = defaultdict(Counter)
    shapes: dict[str, Counter[str]] = defaultdict(Counter)
    for data_class, contexts in CONTEXTS.items():
        for _ in range(per_class):
            canonical = _value(rng, data_class)
            written, variant = values.written(data_class, canonical, rng)
            for spelling in ("as_written", "ocr_1", "ocr_2"):
                shown = (
                    written
                    if spelling == "as_written"
                    else values.ocr_noised(written, rng, int(spelling[-1]))
                )
                context = rng.choice(contexts)
                text = context.replace("{v}", shown)
                start = text.index(shown)
                settings = ["undeclared"] + (["declared"] if data_class in DECLARABLE else [])
                for setting in settings:
                    known = (
                        {canonical: TOKENIZER.token_for(data_class, canonical)}
                        if setting == "declared"
                        else {}
                    )
                    outcome = classify(text, start, shown, known)
                    tally[f"{data_class}|{setting}|{spelling}"][outcome] += 1
                    if spelling == "as_written":
                        variants[f"{data_class}|{setting}|{variant}"][outcome] += 1
                    if outcome == "leaked":
                        shapes[f"{data_class}|{setting}|{spelling}"][shape(shown)] += 1
            shown = dropped(written, drop_rng)
            text = drop_rng.choice(contexts).replace("{v}", shown)
            start = text.index(shown)
            for setting in ["undeclared"] + (["declared"] if data_class in DECLARABLE else []):
                known = (
                    {canonical: TOKENIZER.token_for(data_class, canonical)}
                    if setting == "declared"
                    else {}
                )
                outcome = classify(text, start, shown, known)
                tally[f"{data_class}|{setting}|drop_1"][outcome] += 1
    return {
        "per_class": per_class,
        "outcomes": {k: dict(v) for k, v in sorted(tally.items())},
        "as_written_by_variant": {k: dict(v) for k, v in sorted(variants.items())},
        "missed_shapes_top5": {k: dict(v.most_common(5)) for k, v in sorted(shapes.items())},
        "overmasking": overmasking(rng),
    }


def overmasking(rng: random.Random) -> dict[str, Any]:
    """Masked spans in text with no personal data."""
    out: dict[str, Any] = {}

    def count(texts: list[str]) -> dict[str, Any]:
        masked = Counter()
        refused = 0
        for text in texts:
            try:
                tokenise_for_measurement_only(TOKENIZER, text)
            except RecognitionFailed:
                refused += 1
                continue
            for span in find_spans(text):
                masked[span.data_class] += 1
        return {
            "texts": len(texts),
            "refused": refused,
            "spans_by_class": dict(sorted(masked.items())),
            "texts_with_any_span": sum(1 for t in texts if find_spans(t)),
        }

    out["garage_names"] = count(
        [f"For {g}" for g in documents.GARAGES] + [f"{g}, Kothrud" for g in documents.GARAGES]
    )
    lines = []
    for peril in sorted(estimates.MARKET_RATES):
        for item in estimates.MARKET_RATES[peril]:
            lines.append(
                f"{estimates.misspell(item, rng, 0.8)} 1 No. Rs "
                f"{estimates.indian_grouping(estimates.MARKET_RATES[peril][item])}"
            )
    out["estimate_lines"] = count(lines)
    out["dense_wording_clauses"] = count([f"{c[0]} {c[2]}. {c[3]}" for c in wording.CLAUSES])
    out["claim_numbers_five_digits"] = count(
        [f"Claim reference: CL-{rng.randint(10000, 99999)}" for _ in range(100)]
    )
    out["claim_numbers_six_digits"] = count(
        [f"Claim reference: CL-{rng.randint(100000, 999999)}" for _ in range(100)]
    )
    return out


def rates(result: dict[str, Any]) -> dict[str, Any]:
    """Leak and refusal rates per class and setting, for the evidence table."""
    table: dict[str, Any] = {}
    for key, counts in result["outcomes"].items():
        total = sum(counts.values())
        table[key] = {
            "total": total,
            **counts,
            "leak_rate": round(counts.get("leaked", 0) / total, 4),
            "any_left_rate": round(
                (counts.get("leaked", 0) + counts.get("partly_masked", 0)) / total, 4
            ),
            "refused_rate": round(counts.get("refused", 0) / total, 4),
        }
    return table


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--per-class", type=int, default=300)
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument(
        "--out", type=Path, default=ROOT / "evidence" / "near-real-data" / "recall.json"
    )
    args = parser.parse_args(argv)
    result = measure(args.per_class, args.seed)
    result["rates"] = rates(result)
    result["statement"] = "Synthetic values made realistic (ADR-135); not real people."
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=1) + "\n", "utf-8")
    for key, row in result["rates"].items():
        sys.stdout.write(
            f"{key:50} n={row['total']:4} leaked={row.get('leaked', 0):4} "
            f"refused={row.get('refused', 0):4} "
            f"partly={row.get('partly_masked', 0):4} leak_rate={row['leak_rate']}\n"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
