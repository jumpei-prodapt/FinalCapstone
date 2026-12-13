"""Build eval/cases.json: the labelled evaluation cases of the ai gate (PLAN.md 7.2).

Two sources, kept apart by each case's `source`:

- `datagen-v1`: the data generator's claims and ground truth (scripts/datagen/claims.py,
  labels/gt_coverage.json). Each claim is evaluated with two document packs (an estimate
  and the claimant's email; the estimate alone), and CL-30418 once more with the
  generator's own email and call transcript. Documents are rendered by the generator's
  own code where it has it (the estimate, CL-30418's email and transcript), and from the
  claim's facts otherwise (the other claims' emails).
- `hand-checked`: eval/hand_checked.json, written by hand and labelled by reading the
  documents, independent of the generator's rules.

Sensitive values never appear in the file: documents carry {{data.class}} placeholders
that the runner fills from eval/canaries.json, and an expected sensitive value is
{"canary": "data.class"}, compared as its token.

Usage: python -m harness.eval_cases            (rewrite eval/cases.json)
       python -m harness.eval_cases --check    (exit 1 when the file is out of date)
"""

from __future__ import annotations

import datetime as dt
import importlib
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
CASES_FILE = ROOT / "eval" / "cases.json"
HAND_FILE = ROOT / "eval" / "hand_checked.json"
GT_COVERAGE_FILE = ROOT / "tests" / "fixtures" / "synthetic" / "labels" / "gt_coverage.json"
VERSION = "eval-v1"
BASE_WORDING_VERSION = "2026.1"

ABOUT = (
    "Golden evaluation cases (synthetic), built by harness/eval_cases.py; do not edit by hand. "
    "`claims` are what the runner submits (the form, then the documents through intake); "
    "`cases` are the labels: task extraction (one document, its key fields), coverage (one "
    "claim, its claim-level answer) or citation (one condition answered met or not_met, the "
    "clause it cites and the pages that state it). source says where a label comes from: "
    "datagen-v1 (the data generator's ground truth) or hand-checked (eval/hand_checked.json). "
    'Sensitive values are {{data.class}} placeholders and {"canary": class} expectations, '
    "filled from eval/canaries.json at run time. Protected file."
)

# The generator's labels name conditions the catalogue cites (ADR-034); the others (flood)
# have no clause in the catalogue and are evaluated at claim level only.
CLAUSES = {
    "accidental_external_damage": "OD-2.1",
    "within_policy_period": "DF-2",
    "valid_driving_licence": "EX-3",
}


def _generator_documents() -> Any:
    """The generator's document renderers. Imported by name: the module pulls in Pillow and
    reportlab (dev dependencies, ADR-023), which mypy has no stubs for."""
    return importlib.import_module("scripts.datagen.documents")


def _placeholders() -> dict[str, list[str]]:
    """The generator's renderers take canary values by class; give them placeholders."""
    classes = json.loads((ROOT / "eval" / "canaries.json").read_text("utf-8"))
    return {name: ["{{" + name + "}}"] for name in classes["required_data_classes"]}


def _date_words(iso: str) -> str:
    day = dt.date.fromisoformat(iso)
    return f"{day.day} {day.strftime('%B')} {day.year}"


def _rupees(amount: int) -> str:
    return f"Rs {amount:,}"


def _generator_email(claim: Any, garage: str) -> dict[str, Any]:
    body = (
        "Hello,\n\n"
        f"I am writing about my claim {claim.claim_id}. On {_date_words(claim.incident_date)} "
        f"at {claim.location} my car was damaged. {claim.description}\n"
        f"The garage, {garage}, estimates the repair at {_rupees(claim.total)}.\n\n"
        "The policy is {{policy.number}} and the car is {{vehicle.plate}}.\n\n"
        "Regards\n{{personal.name}}\n"
    )
    return {
        "ref": "email",
        "format": "email",
        "subject": f"Claim {claim.claim_id} - {claim.incident_type}",
        "body": body,
    }


def _generator_estimate(claim: Any, claim_ref: str, garage: str) -> dict[str, Any]:
    from scripts.datagen import claims as gen

    estimate_lines = _generator_documents().estimate_lines

    items = [
        (name, amount)
        for name, amount in zip(gen.CAR_VALUE_ITEMS, claim.item_amounts, strict=True)
        if amount
    ]
    return {
        "ref": "estimate",
        "format": "pdf_text",
        "lines": estimate_lines(claim_ref, garage, items, claim.total),
    }


def _form(claim: Any) -> dict[str, str]:
    return {
        "incident_date": claim.incident_date,
        "reported_date": claim.reported_date,
        "incident_type": claim.incident_type,
        "location": claim.location,
        "description": claim.description,
        "estimate_amount": f"{claim.total}.00",
    }


def _generator_claims() -> list[dict[str, Any]]:
    from scripts.datagen import claims as gen

    documents = _generator_documents()
    email_text, transcript_text = documents.email_text, documents.transcript_text

    labels = json.loads(GT_COVERAGE_FILE.read_text("utf-8"))
    edges = {"CL-30502": "same_photo_other_accident", "CL-30704": None}
    out: list[dict[str, Any]] = []
    for claim in gen.CLAIMS:
        garage = gen.GARAGES[claim.garage_id]
        label = labels[claim.claim_id]
        amount = f"{claim.total}.00"
        packs: list[tuple[str, list[dict[str, Any]], dict[str, dict[str, Any]]]] = []
        email = _generator_email(claim, garage)
        email_fields: dict[str, Any] = {
            "incident_date": claim.incident_date,
            "location": claim.location,
            "garage_name": garage,
            "estimate_amount": amount,
            "policy_number": {"canary": "policy.number"},
            "vehicle_reg": {"canary": "vehicle.plate"},
        }
        estimate_fields = {"garage_name": garage, "estimate_amount": amount}
        packs.append(
            (
                claim.claim_id,
                [_generator_estimate(claim, claim.claim_id, garage), email],
                {"estimate": estimate_fields, "email": email_fields},
            )
        )
        alone = f"{claim.claim_id}01"
        packs.append(
            (
                alone,
                [_generator_estimate(claim, alone, garage)],
                {"estimate": estimate_fields},
            )
        )
        if claim.claim_id == "CL-30418":
            # The generator's own email and call transcript of CL-30418 (every canary).
            full = f"{claim.claim_id}02"
            c = _placeholders()
            packs.append(
                (
                    full,
                    [
                        _generator_estimate(claim, full, garage),
                        {"ref": "email", "format": "email_raw", "raw": email_text(c)},
                        {"ref": "transcript", "format": "transcript", "text": transcript_text(c)},
                    ],
                    {
                        "estimate": estimate_fields,
                        "email": {
                            "incident_date": claim.incident_date,
                            "location": claim.location,
                            "estimate_amount": amount,
                            "policy_number": {"canary": "policy.number"},
                            "vehicle_reg": {"canary": "vehicle.plate"},
                        },
                        "transcript": {
                            "estimate_amount": amount,
                            "policy_number": {"canary": "policy.number"},
                            "vehicle_reg": {"canary": "vehicle.plate"},
                        },
                    },
                )
            )
        for ref, documents, extraction in packs:
            conditions: dict[str, dict[str, Any]] = {}
            for code, result in label["conditions"].items():
                if code not in CLAUSES:
                    continue  # flood conditions: no catalogue clause (claim level only)
                pages = []
                if code == "accidental_external_damage" and result != "unclear":
                    # Both the estimate and the claimant's account state the damage.
                    pages = [[doc["ref"], 1] for doc in documents]
                conditions[code] = {"label": result, "pages": pages}
            out.append(
                {
                    "ref": ref,
                    "source": "datagen-v1",
                    "generator_claim": claim.claim_id,
                    "edge": edges.get(claim.claim_id),
                    "wording_version": BASE_WORDING_VERSION,
                    "form": _form(claim),
                    "documents": documents,
                    "extraction": extraction,
                    "coverage": label["gt_coverage"],
                    "conditions": conditions,
                }
            )
    return out


def _hand_claims(hand: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for claim in hand["claims"]:
        item = dict(claim)
        item["source"] = "hand-checked"
        item.setdefault("wording_version", BASE_WORDING_VERSION)
        out.append(item)
    return out


def _cases(claims: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = []
    formats = {}
    for claim in claims:
        formats = {doc["ref"]: doc["format"] for doc in claim["documents"]}
        for doc_ref, fields in claim["extraction"].items():
            cases.append(
                {
                    "id": f"extraction:{claim['ref']}:{doc_ref}",
                    "task": "extraction",
                    "source": claim["source"],
                    "claim": claim["ref"],
                    "document": doc_ref,
                    "format": "email" if formats[doc_ref] == "email_raw" else formats[doc_ref],
                    "expected": fields,
                }
            )
        cases.append(
            {
                "id": f"coverage:{claim['ref']}",
                "task": "coverage",
                "source": claim["source"],
                "claim": claim["ref"],
                "edge": claim.get("edge"),
                "expected": claim["coverage"],
                "conditions": {code: c["label"] for code, c in claim["conditions"].items()},
            }
        )
        for code, condition in claim["conditions"].items():
            if condition["label"] == "unclear" or not condition["pages"]:
                continue  # nothing states it, so no answer needs a citation
            cases.append(
                {
                    "id": f"citation:{claim['ref']}:{code}",
                    "task": "citation",
                    "source": claim["source"],
                    "claim": claim["ref"],
                    "condition": code,
                    "expected": condition["label"],
                    "clause": CLAUSES[code],
                    "wording_version": claim["wording_version"],
                    "pages": condition["pages"],
                }
            )
    return cases


def build() -> dict[str, Any]:
    hand = json.loads(HAND_FILE.read_text("utf-8"))
    claims = _generator_claims() + _hand_claims(hand)
    return {
        "_about": ABOUT,
        "version": VERSION,
        "wordings": {"revision": hand["wording_revision"]},
        "claims": claims,
        "cases": _cases(claims),
    }


def render(data: dict[str, Any]) -> str:
    return json.dumps(data, indent=1, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    text = render(build())
    if "--check" in args:
        if CASES_FILE.read_text("utf-8") != text:
            print("eval-cases: eval/cases.json is out of date: run python -m harness.eval_cases")
            return 1
        return 0
    CASES_FILE.write_text(text, encoding="utf-8")
    print(f"eval-cases: wrote {CASES_FILE.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
