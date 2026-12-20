"""Offline check of the medical detector and the hospital-identifier rules (ADR-181).

    uv run python -m scripts.datagen.nearreal.medical_detect_check   # no key, no network

Texts: every plan-B document (data/near_real_1000/, read with the app's own reader, as an
upload is), every document and form text of the gate set (eval/cases.json) and every text
of the demo's seed fixtures (tests/fixtures/synthetic/, scripts/demo/flow/). For each it
runs the recognisers and, where the code has one, the medical detector, and writes counts:

- detector recall on plan B's medical documents, per subtype and per scan level;
- documents that are not medical but read as medical (false positives), per set and kind;
- `medical.*` spans found, per set and kind;
- one digest of every text's spans per set, medical documents apart: run on two
  checkouts, equal digests mean the recognisers find the same spans there (the "nothing
  else changed" check).

Only counts and digests are written (evidence/near-real-data/plan-b/medical_detect.json):
never a value.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_SAMPLE = ROOT / "data" / "near_real_1000"
DEFAULT_OUT = ROOT / "evidence" / "near-real-data" / "plan-b" / "medical_detect.json"


def _strings(obj: Any) -> Iterator[str]:
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


def texts(sample: Path) -> Iterator[tuple[str, str, dict[str, Any], list[str | None]]]:
    """(set, key, labels, pages) for every text checked."""
    from app.domain import IntakeKind
    from app.intake import readers

    cases = json.loads((ROOT / "eval" / "cases.json").read_text("utf-8"))
    for c in cases["claims"]:
        yield "gate", f"{c['ref']}:form", {"kind": "form"}, list(_strings(c["form"]))
        for d in c["documents"]:
            pages = ["\n".join(d["lines"])] if "lines" in d else [d.get("subject"), d.get("body")]
            yield "gate", f"{c['ref']}:{d['ref']}", {"kind": d.get("format")}, pages
    roots = [ROOT / "tests" / "fixtures" / "synthetic", ROOT / "scripts" / "demo" / "flow"]
    for f in sorted(p for r in roots for p in r.rglob("*") if p.is_file()):
        key = str(f.relative_to(ROOT))
        if f.suffix == ".pdf":
            reading = readers.read(IntakeKind.DOCUMENT, f.read_bytes(), "application/pdf")
            yield "demo", key, {"kind": "pdf"}, [p.text for p in reading.pages]
        elif f.suffix == ".eml":
            reading = readers.read(IntakeKind.EMAIL, f.read_bytes(), "message/rfc822")
            yield "demo", key, {"kind": "eml"}, [p.text for p in reading.pages]
        elif f.suffix == ".json":
            yield "demo", key, {"kind": "json"}, list(_strings(json.loads(f.read_text("utf-8"))))
        elif f.suffix in (".txt", ".md"):
            yield "demo", key, {"kind": f.suffix[1:]}, [f.read_text("utf-8")]
    data = json.loads((sample / "cases.json").read_text("utf-8"))
    for claim in data["claims"]:
        for doc in claim["documents"]:
            if doc["kind"] == "email":
                continue
            path = sample / doc["file"]
            reading = readers.read(IntakeKind.DOCUMENT, path.read_bytes(), "application/pdf")
            labels = {
                "kind": doc["kind"],
                "subtype": doc["meta"].get("subtype"),
                "level": doc.get("level") or doc.get("format"),
            }
            yield "planb", f"{claim['ref']}:{doc['ref']}", labels, [p.text for p in reading.pages]


def check(sample: Path) -> dict[str, Any]:
    from app.privacy.recognisers import find_spans

    try:
        from app.intake.medical import looks_medical
    except ImportError:  # a checkout before ADR-181
        looks_medical = None

    digests: dict[str, Any] = {}
    counted: Counter[str] = Counter()
    recall: Counter[str] = Counter()
    false_positive: Counter[str] = Counter()
    medical_spans: Counter[str] = Counter()
    for group, key, labels, pages in texts(sample):
        spans = [
            [(s.start, s.end, s.data_class) for s in find_spans(p)] if p else [] for p in pages
        ]
        medical = labels["kind"] == "medical_report"
        part = f"{group}:{'medical' if medical else 'not_medical'}"
        digests.setdefault(part, hashlib.sha256())
        digests[part].update(json.dumps([key, spans]).encode())
        counted[f"{group}:{'medical' if medical else labels['kind']}"] += 1
        for page in spans:
            for _start, _end, data_class in page:
                if data_class.startswith("medical."):
                    kind = "medical" if medical else labels["kind"]
                    medical_spans[f"{group}:{kind}:{data_class}"] += 1
        detected = looks_medical(pages) if looks_medical else None
        if medical:
            for label in (f"subtype:{labels['subtype']}", f"level:{labels['level']}", "all"):
                recall[f"{label}:documents"] += 1
                recall[f"{label}:detected"] += bool(detected)
        elif detected:
            false_positive[f"{group}:{labels['kind']}:{detected}"] += 1
    return {
        "detector": looks_medical is not None,
        "texts": dict(sorted(counted.items())),
        "recall_on_plan_b_medical": dict(sorted(recall.items())),
        "false_positives": dict(sorted(false_positive.items())),
        "medical_spans": dict(sorted(medical_spans.items())),
        "span_digests": {g: h.hexdigest() for g, h in sorted(digests.items())},
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sample", type=Path, default=DEFAULT_SAMPLE)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    result = {
        "statement": "Plan B (ADR-164), the gate set and the demo fixtures, offline; counts "
        "and digests only (ADR-181).",
        **check(args.sample),
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, indent=1) + "\n", "utf-8")
    sys.stdout.write(json.dumps(result, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
