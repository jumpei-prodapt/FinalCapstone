"""Write the v2 set: same seed and same public files give the same bytes."""

from __future__ import annotations

import hashlib
import json
import random
import shutil
from collections import Counter
from pathlib import Path
from typing import Any

from scripts.datagen.common import load_canaries, write_json, write_text
from scripts.datagen.v2 import identity, media, records, scenarios, sources
from scripts.datagen.v2.records import Claim

DEFAULT_SEED = 20261215
MANIFEST = "manifest.json"
SAMPLE_PER_SCENARIO = 2


def _rng(seed: int, part: str) -> random.Random:
    """One generator per part, so changing one part leaves the others' values alone."""
    return random.Random(f"{seed}:{part}")  # noqa: S311  # nosec B311 - reproducible test data


def _canary_claims(claims: list[Claim], c: dict[str, list[str]]) -> list[Claim]:
    """Two claims per scenario and two plain ones carry the canary identity and policy
    numbers 2 to 13 (eval/canaries.json): the committed sample is made of them only, so
    no other personal value is committed."""
    picked: list[Claim] = []
    for name in (
        "photo_reuse_ring",
        "garage_inflation",
        "payee_change",
        "flood_surge",
        "staged_accident",
    ):
        tagged = [x for x in claims if x.scenario == name]
        picked += [x for x in tagged if x.scenario_role != "honest_same_garage"][
            :SAMPLE_PER_SCENARIO
        ]
    picked += [x for x in claims if x.scenario is None and x.source == "kaggle"][:2]
    for number, claim in enumerate(picked, start=2):
        claim.person = identity.canary_person(c)
        claim.vehicle = identity.canary_vehicle(c)
        claim.payee = identity.canary_account(c, 0)
        claim.policy.policy_number = c["policy.number"][number - 1]
        if claim.payee_change is not None:
            claim.payee_change = identity.canary_account(c, 1)
    return picked


def _record(claim: Claim, garages: dict[str, str]) -> dict[str, Any]:
    """One line of claims.jsonl: what the loader sends, in order. No label here."""
    return {
        "claim_id": claim.claim_id,
        "source": claim.source,
        "form": claim.form(),
        "estimate": claim.estimate(garages),
        "photos": claim.photos,
        "documents": claim.documents,
        "emails": claim.emails,
        "payee_change": (records.payee_body(claim.payee_change) if claim.payee_change else None),
    }


def _label(claim: Claim) -> dict[str, Any]:
    return {
        "claim_id": claim.claim_id,
        "source": claim.source,
        "source_row": claim.source_row,
        "gt_fraud": claim.gt_fraud,
        "scenario": claim.scenario,
        "scenario_role": claim.scenario_role,
        "incident_type": claim.incident_type,
        "attributes": claim.attributes,
    }


def _jsonl(out: Path, name: str, rows: list[dict[str, Any]]) -> None:
    write_text(out, name, "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))


def _digest(paths: list[Path]) -> str:
    h = hashlib.sha256()
    for path in paths:
        h.update(path.name.encode() + b"\0" + hashlib.sha256(path.read_bytes()).digest())
    return h.hexdigest()


def build(
    out: Path,
    seed: int = DEFAULT_SEED,
    kaggle_rows: list[dict[str, str]] | None = None,
    mendeley_rows: list[dict[str, str]] | None = None,
    photos_dir: Path = sources.PHOTOS_DIR,
    sample_out: Path | None = None,
) -> dict[str, Any]:
    """Generate everything under out (emptied first) and return the manifest."""
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    c = load_canaries()
    krows = sources.kaggle() if kaggle_rows is None else kaggle_rows
    mrows = sources.mendeley() if mendeley_rows is None else mendeley_rows
    numbers = records.Numbers(_rng(seed, "numbers"))
    rng = _rng(seed, "kaggle")
    kaggle = [records.from_kaggle(i, row, rng, numbers) for i, row in enumerate(krows)]
    rng, scale = _rng(seed, "mendeley"), records.mendeley_scale(mrows)
    mendeley = [records.from_mendeley(i, r, rng, numbers, scale) for i, r in enumerate(mrows)]
    flood = scenarios.flood_claims(_rng(seed, "flood"), numbers)
    expected = scenarios.inject(_rng(seed, "scenarios"), kaggle, flood, numbers, c)
    canary = _canary_claims([*kaggle, *flood], c)
    claims = sorted([*kaggle, *mendeley, *flood], key=lambda x: (x.reported_date, x.claim_id))
    photo_stats = media.assign_photos(out, claims, photos_dir, _rng(seed, "photos"))
    doc_stats = media.make_documents(out, claims, _rng(seed, "documents"))
    email_stats = media.make_emails(out, claims, _rng(seed, "emails"))

    garages = numbers.garages
    _jsonl(out, "claims.jsonl", [_record(x, garages) for x in claims])
    _jsonl(out, "policies.jsonl", [x.policy.schedule() | {"source": x.source} for x in claims])
    _jsonl(
        out,
        "customers.jsonl",
        [
            {
                "policy_number": x.policy.policy_number,
                **x.policy.customer,
                "name": x.person.name,
                "city": x.person.city,
            }
            for x in mendeley
        ],
    )
    write_json(out, "reference/market_rates.json", media.reference_rates())
    write_json(out, "reference/garages.json", garages)
    _jsonl(out, "labels/gt_claims.jsonl", [_label(x) for x in claims])
    write_json(out, "labels/gt_scenarios.json", expected)
    known = sorted(
        {
            v
            for x in claims
            for v in identity.sensitive_values(
                x.person, x.vehicle, x.payee, *([x.payee_change] if x.payee_change else [])
            )
        }
        | {x.policy.policy_number for x in claims}
    )
    write_text(out, "labels/known_values.txt", "\n".join(known) + "\n")
    write_text(out, "ATTRIBUTION.md", ATTRIBUTION)

    files = sorted(p for p in out.rglob("*") if p.is_file() and p.name != MANIFEST)
    folders: dict[str, list[Path]] = {}
    for path in files:
        folders.setdefault(path.relative_to(out).parts[0], []).append(path)
    scenario_counts = Counter(x.scenario for x in claims if x.scenario)
    manifest: dict[str, Any] = {
        "generator": "scripts.datagen.v2",
        "seed": seed,
        "inputs": {
            "fraud_oracle.csv": {"rows": len(krows), "sha256": sources.KAGGLE_SHA256},
            "insurance_claims.csv": {"rows": len(mrows), "sha256": sources.MENDELEY_SHA256},
            "roboflow_sources": photo_stats["sources_available"],
        },
        "counts": {
            "claims": {
                "kaggle": len(kaggle),
                "mendeley": len(mendeley),
                "flood": len(flood),
                "total": len(claims),
            },
            "claims_with_public_fraud_label": sum(x.gt_fraud is not None for x in claims),
            "public_fraud_positive": sum(bool(x.gt_fraud) for x in claims),
            "policies": {
                "detailed_with_customer": len(mendeley),
                "claim_level": len(kaggle) + len(flood),
                "total": len(claims),
            },
            "customers_detailed": len(mendeley),
            "estimates": len(claims),
            "estimate_lines": sum(len(x.items) for x in claims),
            "photos": photo_stats,
            "documents": doc_stats,
            "emails": email_stats,
            "scenarios": {
                name: {"claims": scenario_counts[name], "expected_alerts": len(ids)}
                for name, ids in expected.items()
            },
            "payee_changes": sum(x.payee_change is not None for x in claims),
            "known_values": len(known),
        },
        "mendeley_rupees_per_dollar": round(scale, 3),
        "folders": {
            name: {"files": len(paths), "sha256_of_files": _digest(paths)}
            for name, paths in sorted(folders.items())
        },
        "canary_claims": [x.claim_id for x in canary],
    }
    write_json(out, MANIFEST, manifest)
    write_text(
        out,
        "files.sha256",
        "".join(
            f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(out).as_posix()}\n"
            for p in files
        ),
    )
    if sample_out is not None:
        write_sample(out, sample_out, [x.claim_id for x in canary], manifest)
    return manifest


def write_sample(out: Path, sample: Path, claim_ids: list[str], manifest: dict[str, Any]) -> None:
    """The canary claims with their photos, documents, emails and labels; the manifest goes
    next to the sample folder."""
    if sample.exists():
        shutil.rmtree(sample)
    wanted = set(claim_ids)
    lines = [
        json.loads(line)
        for line in (out / "claims.jsonl").read_text("utf-8").splitlines()
        if json.loads(line)["claim_id"] in wanted
    ]
    labels = [
        json.loads(line)
        for line in (out / "labels/gt_claims.jsonl").read_text("utf-8").splitlines()
        if json.loads(line)["claim_id"] in wanted
    ]
    _jsonl(sample, "claims.jsonl", lines)
    _jsonl(sample, "labels/gt_claims.jsonl", labels)
    for line in lines:
        for name in (
            [p["file"] for p in line["photos"]]
            + [d["file"] for d in line["documents"]]
            + line["emails"]
        ):
            (sample / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(out / name, sample / name)
    shutil.copyfile(out / "reference/market_rates.json", sample / "market_rates.json")
    shutil.copyfile(out / "ATTRIBUTION.md", sample / "ATTRIBUTION.md")
    write_json(sample.parent, "manifest.json", manifest)  # counts and checksums, next to it


ATTRIBUTION = """# Attribution

- Claims: Vehicle Insurance Claim Fraud Detection (fraud_oracle.csv), Kaggle,
  https://www.kaggle.com/datasets/shivamb/vehicle-claim-fraud-detection
- Policies and customers: AQQAD, Abdelrahim (2023), insurance_claims, Mendeley Data V2,
  doi:10.17632/992mh7dk9y.2, CC BY 4.0
- Photos: Car Damages Kaggle v1 (AI Proyect, Roboflow Universe), CC BY 4.0,
  https://universe.roboflow.com/ai-proyect/car-damages-kaggle

Changes: public rows were mapped to Indian claims, policies and customers with synthetic
identities (scripts/datagen/v2/README.md); photos were resized, recompressed or cropped for
some claims. Names, contact details, identifiers and accounts are synthetic.
"""
