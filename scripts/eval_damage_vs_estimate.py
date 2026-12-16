"""The damage compared with the estimate (ADR-146) on the demo claims, end to end.

    uv run python -m scripts.eval_damage_vs_estimate --fake            # no key, no network
    uv run --env-file .env python -m scripts.eval_damage_vs_estimate   # the owner's key

Each synthetic fixture claim with photos (tests/fixtures/synthetic/claims) is filed in its
own in-process app and SQLite database, as the demo seed files it: the form, the photos,
the garage estimate. Then `POST /claims/{id}/damage` runs with the app's own redactor
(the default detectors, ADR-056) and the app's gateway; the response's
`estimate_comparison` is recorded as codes only (line numbers, rules, outcomes, parts).

`--fake`: the model is the tests' stand-in, answering each photo with its entry in
evidence/damage-vs-estimate/labels.json (matched by picture). That shows the comparison's
plumbing and outcomes on the demo claims; it measures nothing about the model.

Without `--fake`: the real model (gpt-6-luna through the gateway). Each line's outcome is
also set beside the outcome the labels give through the same rules, and the parts the
model named beside the labelled parts. The labels were made by the coding agent from the
fixture photos (one annotator, unreviewed): this is a diagnostic against a weak
reference, never an accuracy figure. The headline is the count of outcome codes.

Outputs (`--out`, default evidence/damage-vs-estimate/<mode>/): results.json (per claim:
run status, hold reason, the comparison's codes, the label-based comparison) and
summary.json (counts, agreement, model, date, commit). No item name, model free text or
canary value is written: lines are numbers, parts and outcomes are codes.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
import tempfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.damage_estimate import ITEM_PARTS, EstimateLine, SeenDamage, compare
from app.fraud.rules import item_key
from harness.eval_run import EVAL_DOCUMENT_KEY, EVAL_PEPPER, EVAL_VAULT_KEY

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "synthetic" / "claims"
LABELS = ROOT / "evidence" / "damage-vs-estimate" / "labels.json"
STAFF = {"intake": "intake_agent", "adjuster": "adjuster"}


def _json(path: Path) -> Any:
    return json.loads(path.read_text("utf-8"))


def photo_claims() -> list[str]:
    return sorted(p.name for p in FIXTURES.iterdir() if p.is_dir() and any(p.glob("photo_*.jpg")))


def _photos(claim: str) -> list[Path]:
    return sorted((FIXTURES / claim).glob("photo_*.jpg"))


def labelled(photo: bytes, labels: dict[str, list[dict[str, str]]]) -> list[dict[str, str]]:
    """The label of the fixture photo closest to this picture (a redacted copy is closest
    to its source; two fixture photos are crops of one picture, so closest, not any)."""
    from harness.image_blur import SAME_PICTURE_BITS, dhash

    seen = dhash(photo)
    distance, key = min(
        (bin(dhash((FIXTURES / key).read_bytes()) ^ seen).count("1"), key) for key in labels
    )
    if distance > SAME_PICTURE_BITS:
        raise RuntimeError("photo_not_matched_to_a_label")
    return labels[key]


def expected(claim: str, labels: dict[str, list[dict[str, str]]]) -> dict[str, Any]:
    """The comparison the labels give through the same rules (ADR-146)."""
    estimate = _json(FIXTURES / claim / "estimate.json")
    lines = [
        EstimateLine(n, int(line["amount"]) * 100, ITEM_PARTS.get(item_key(line["item"])))
        for n, line in enumerate(estimate["items"], start=1)
    ]
    damages = [
        SeenDamage(d["part"], d["severity"])  # type: ignore[arg-type]
        for photo in _photos(claim)
        for d in labelled(photo.read_bytes(), labels)
    ]
    result = compare(lines, damages)
    return {
        "lines": [
            {
                "line_no": r.line_no,
                "rule": r.rule,
                "outcome": r.outcome,
                "parts": list(r.parts),
                "check": r.check,
            }
            for r in result.lines
        ],
        "seen_without_estimate_line": [d.part for d in result.seen_without_estimate_line],
        "parts": sorted({d.part for d in damages}),
    }


def run_claim(claim: str, labels: dict[str, list[dict[str, str]]], fake: bool) -> dict[str, Any]:
    from fastapi.testclient import TestClient

    from app import users
    from app.config import Settings
    from app.main import create_app

    with tempfile.TemporaryDirectory() as tmp:
        settings = Settings(
            database_url=f"sqlite:///{Path(tmp) / 'dve.db'}",
            token_pepper=EVAL_PEPPER,
            vault_key=EVAL_VAULT_KEY,
            document_key=EVAL_DOCUMENT_KEY,
        )
        app = create_app(settings)
        logging.getLogger("app").setLevel(logging.WARNING)
        try:
            if fake:
                from tests.support.llm import FakeLLM

                stand_in = FakeLLM()
                stand_in.respond(
                    "damage", lambda call: {"damages": labelled(call.images[0], labels)}
                )
                app.state.llm_transport = stand_in
            tokens = {
                name: users.create_user(app.state.db, name, role) for name, role in STAFF.items()
            }
            client = TestClient(app, raise_server_exceptions=False)
            return _drive(client, tokens, claim)
        finally:
            app.state.db.engine.dispose()


def _drive(client: Any, tokens: dict[str, str], claim: str) -> dict[str, Any]:
    keys = iter(range(1, 10_000))

    def call(user: str, method: str, path: str, **kwargs: Any) -> Any:
        headers = {
            "Authorization": f"Bearer {tokens[user]}",
            "Idempotency-Key": f"dve-{next(keys)}",
        }
        return client.request(method, path, headers=headers, **kwargs)

    filed = call("intake", "POST", "/claims", json=_json(FIXTURES / claim / "form.json"))
    if filed.status_code not in (200, 201):
        return {"status": f"claim_http_{filed.status_code}"}
    claim_id = filed.json()["claim_id"]
    for photo in _photos(claim):
        uploaded = call(
            "intake",
            "POST",
            "/intake/documents",
            data={"kind": "photo", "claim_id": claim_id},
            files={"file": (photo.name, photo.read_bytes(), "image/jpeg")},
        )
        if uploaded.status_code not in (200, 201):
            return {"status": f"photo_http_{uploaded.status_code}"}
    estimate = _json(FIXTURES / claim / "estimate.json")
    body = {
        "garage_id": estimate["garage_id"],
        "garage_name": estimate["garage_name"],
        "currency": estimate["currency"],
        "items": [{"item": i["item"], "amount": f"{i['amount']}.00"} for i in estimate["items"]],
        "total": f"{estimate['total']}.00",
    }
    if call("intake", "POST", f"/claims/{claim_id}/estimates", json=body).status_code not in (
        200,
        201,
    ):
        return {"status": "estimate_not_filed"}
    response = call("adjuster", "POST", f"/claims/{claim_id}/damage")
    run = response.json()
    comparison = run.get("estimate_comparison")
    return {
        "status": run.get("status", f"http_{response.status_code}"),
        "reason": run.get("reason"),
        "parts": sorted({d["part"] for p in run.get("photos", []) for d in p["damages"]}),
        "comparison": None
        if comparison is None
        else {
            "lines": [
                {
                    k: line[k]
                    for k in ("line_no", "rule", "outcome", "expected_parts", "parts", "check")
                }
                for line in comparison["lines"]
            ],
            "seen_without_estimate_line": [
                d["part"] for d in comparison["seen_without_estimate_line"]
            ],
        },
    }


def agreement(results: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Line outcomes and parts of completed runs against the label-based comparison."""
    lines = same = 0
    confusion: Counter[str] = Counter()
    true_parts = predicted_parts = hit_parts = 0
    for result in results.values():
        got = result["run"].get("comparison")
        if got is None:
            continue
        want = {line["line_no"]: line for line in result["expected"]["lines"]}
        for line in got["lines"]:
            lines += 1
            expected_outcome = want[line["line_no"]]["outcome"]
            same += line["outcome"] == expected_outcome
            confusion[f"{expected_outcome}->{line['outcome']}"] += 1
        truth, predicted = set(result["expected"]["parts"]), set(result["run"]["parts"])
        true_parts += len(truth)
        predicted_parts += len(predicted)
        hit_parts += len(truth & predicted)
    return {
        "lines_compared": lines,
        "line_outcomes_agreeing": same,
        "line_agreement": None if not lines else round(same / lines, 4),
        "outcome_label_to_run": dict(sorted(confusion.items())),
        "parts_per_claim": {
            "labelled": true_parts,
            "named_by_run": predicted_parts,
            "both": hit_parts,
            "precision": None if not predicted_parts else round(hit_parts / predicted_parts, 4),
            "recall": None if not true_parts else round(hit_parts / true_parts, 4),
        },
    }


def _commit() -> str:
    try:
        return subprocess.run(  # noqa: S603
            ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            check=True,
            cwd=ROOT,
        ).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def table(results: dict[str, dict[str, Any]]) -> str:
    rows = [
        "| claim | run | line: outcome (rule) [check] | damage with no line |",
        "|---|---|---|---|",
    ]
    for claim, result in results.items():
        run = result["run"]
        got = run.get("comparison")
        if got is None:
            rows.append(
                f"| {claim} | {run['status']} {run.get('reason') or ''} | no comparison | |"
            )
            continue
        cells = "; ".join(
            f"{line['line_no']}: {line['outcome']} ({line['rule']})"
            + (f" [{line['check']}]" if line["check"] else "")
            for line in got["lines"]
        )
        extra = ", ".join(got["seen_without_estimate_line"]) or "—"
        rows.append(f"| {claim} | {run['status']} | {cells} | {extra} |")
    return "\n".join(rows)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--fake", action="store_true", help="stand-in model: no key, no network")
    parser.add_argument("--claims", nargs="*", default=None, help="fixture claim ids (default all)")
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)
    if not args.fake and not os.environ.get("OPENAI_API_KEY", "").strip():
        sys.stderr.write("no OPENAI_API_KEY: run with --fake, or with the owner's key\n")
        return 2
    from app.llm.gateway import MODEL, quiet_sdk_loggers

    quiet_sdk_loggers()
    logging.getLogger("app").setLevel(logging.WARNING)
    mode = "fake" if args.fake else "real"
    labels = _json(LABELS)["photos"]
    claims = args.claims or photo_claims()
    results = {
        claim: {"run": run_claim(claim, labels, args.fake), "expected": expected(claim, labels)}
        for claim in claims
    }
    summary = {
        "mode": mode,
        "model": MODEL
        if mode == "real"
        else "fake (tests.support.llm.FakeLLM answering the labels)",
        "date": datetime.now(UTC).isoformat(timespec="seconds"),
        "commit": _commit(),
        "claims": len(claims),
        "runs": dict(Counter(r["run"]["status"] for r in results.values())),
        "held_reasons": dict(
            Counter(r["run"].get("reason") for r in results.values() if r["run"].get("reason"))
        ),
        "outcome_counts": dict(
            sorted(
                Counter(
                    line["outcome"]
                    for r in results.values()
                    if r["run"].get("comparison")
                    for line in r["run"]["comparison"]["lines"]
                ).items()
            )
        ),
        "checks": dict(
            Counter(
                line["check"]
                for r in results.values()
                if r["run"].get("comparison")
                for line in r["run"]["comparison"]["lines"]
                if line["check"]
            )
        ),
        "against_labels": agreement(results),
        "labels": "agent-made, one annotator, unreviewed (labels.json)",
    }
    out = args.out or ROOT / "evidence" / "damage-vs-estimate" / mode
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(results, indent=2) + "\n", "utf-8")
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", "utf-8")
    print(table(results))  # noqa: T201
    print(json.dumps(summary, indent=2))  # noqa: T201
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
