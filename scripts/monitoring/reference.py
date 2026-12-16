"""Build the drift reference: `uv run python -m scripts.monitoring.reference [--v2 DIR]`.

Reads the generator v2 set (run `uv run python -m scripts.datagen.v2` first; seed
20261215), keeps the public-dataset claims (Kaggle and Mendeley, 16,420: the usual
business; the 2,600 flood claims are the surge, ADR-127) and writes, per feature, the bin
edges (deciles of the reference for the numbers, the codes for the categories) and the
share of reference claims in each bin to app/monitoring/reference_v2.json. Only edges and
shares are written; no claim, policy or person appears in the file.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from app.monitoring import psi
from app.monitoring.features import CATEGORICAL, NUMERIC, REFERENCE_FILE, ClaimFeatures
from app.schemas import IncidentType
from scripts.monitoring.v2set import REFERENCE_SOURCES, V2_DIR, claim_features, claims, policies


def _shares(counts: list[int]) -> list[float]:
    total = sum(counts)
    return [round(c / total, 6) for c in counts]


def build(features: list[ClaimFeatures], seed: object) -> dict[str, Any]:
    out: dict[str, Any] = {
        "reference_id": f"datagen-v2-seed{seed}-public",
        "source": (
            "generator v2 (scripts.datagen.v2, ADR-124), public-dataset claims only "
            "(Kaggle and Mendeley); the Chennai flood surge is left out"
        ),
        "built_by": "uv run python -m scripts.monitoring.reference",
        "claims": len(features),
        "features": {},
    }
    for name in NUMERIC:
        values = [float(v) for f in features if isinstance(v := f.get(name), float)]
        edges = psi.quantile_edges(values)
        counts = psi.numeric_counts(values, edges)
        out["features"][name] = {
            "kind": "numeric",
            "edges": edges,
            "shares": _shares(counts),
            "count": len(values),
        }
    product_codes = sorted({str(f.product_code) for f in features if f.product_code is not None})
    category_lists = {
        "incident_type": [t.value for t in IncidentType if t.value != psi.OTHER] + [psi.OTHER],
        "product_code": [*product_codes, psi.OTHER],
    }
    for name in CATEGORICAL:
        values_c = [str(v) for f in features if (v := f.get(name)) is not None]
        categories = category_lists[name]
        counts = psi.categorical_counts(values_c, categories)
        out["features"][name] = {
            "kind": "categorical",
            "categories": categories,
            "shares": _shares(counts),
            "count": len(values_c),
        }
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--v2", type=Path, default=V2_DIR, help="the generator v2 output")
    parser.add_argument("--out", type=Path, default=REFERENCE_FILE)
    args = parser.parse_args(argv)
    manifest = json.loads((args.v2 / "manifest.json").read_text("utf-8"))
    by_policy = policies(args.v2)
    sources: Counter[str] = Counter()
    features: list[ClaimFeatures] = []
    for record in claims(args.v2):
        if record["source"] not in REFERENCE_SOURCES:
            continue
        sources[record["source"]] += 1
        features.append(claim_features(record, by_policy.get(record["form"]["policy_number"])))
    reference = build(features, manifest.get("seed"))
    reference["sources"] = dict(sorted(sources.items()))
    args.out.write_text(json.dumps(reference, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(f"reference: {len(features)} claims {dict(sources)} -> {args.out}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
