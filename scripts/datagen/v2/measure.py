"""Measure the fraud signals of a v2 run: `python -m scripts.datagen.v2.measure`.

Reads the labels the generator wrote (never given to the app) and the signals the app
raised (signals.jsonl of scripts.datagen.v2.load), and writes metrics.json and metrics.md:

- per scenario: how many expected alerts the app raised, and alerts on members that
  should not alert;
- against the public fraud labels (Kaggle, Mendeley): alert rate, precision, recall and
  lift of each signal, next to naive baselines on the same claims;
- the late-reporting candidate of ADR-123, computed here from the dates only: it is not
  an application rule;
- by area, age band and vehicle category: alert rate, precision and recall per group.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

from scripts.datagen.common import ROOT

DEFAULT_DATA = ROOT / "data" / "synthetic_v2"
DEFAULT_RUN = ROOT / "data" / "volume_v2"
DEFAULT_OUT = ROOT / "evidence" / "datagen-v2"
LATE_DAYS = (7, 14, 30)
Row = dict[str, Any]


def _read(path: Path) -> list[Row]:
    return [json.loads(line) for line in path.read_text("utf-8").splitlines() if line]


def confusion(rows: Iterable[Row], flagged: Callable[[Row], bool]) -> dict[str, Any]:
    tp = fp = fn = tn = 0
    for row in rows:
        hit, truth = flagged(row), bool(row["gt_fraud"])
        tp += hit and truth
        fp += hit and not truth
        fn += truth and not hit
        tn += not hit and not truth
    n = tp + fp + fn + tn
    base = (tp + fn) / n if n else 0.0
    precision = tp / (tp + fp) if tp + fp else None
    recall = tp / (tp + fn) if tp + fn else None
    return {
        "n": n,
        "positives": tp + fn,
        "alerts": tp + fp,
        "tp": tp,
        "alert_rate": round((tp + fp) / n, 4) if n else None,
        "precision": round(precision, 4) if precision is not None else None,
        "recall": round(recall, 4) if recall is not None else None,
        "lift": round(precision / base, 2) if precision is not None and base else None,
    }


def _late(days: int) -> Callable[[Row], bool]:
    return lambda row: int(row["attributes"].get("report_lag_days", "0")) > days


def measure(data: Path, run: Path) -> dict[str, Any]:
    labels = {row["claim_id"]: row for row in _read(data / "labels" / "gt_claims.jsonl")}
    expected = json.loads((data / "labels" / "gt_scenarios.json").read_text("utf-8"))
    signals = {row["claim_id"]: row["codes"] for row in _read(run / "signals.jsonl")}
    for claim_id, row in labels.items():
        row["codes"] = signals.get(claim_id, [])
    checked = sum(claim_id in signals for claim_id in labels)

    def any_signal(row: Row) -> bool:
        return bool(row["codes"])

    def code(name: str) -> Callable[[Row], bool]:
        return lambda row: name in row["codes"]

    # 1. Scenarios against their own ground truth.
    scenarios: dict[str, Any] = {}
    for name, ids in expected.items():
        members = [r for r in labels.values() if r["scenario"] == name]
        wanted = set(ids)
        codes: dict[str, int] = defaultdict(int)
        for r in members:
            for c in r["codes"]:
                codes[c] += 1
        scenarios[name] = {
            "claims": len(members),
            "expected_alerts": len(wanted),
            "raised_on_expected": sum(bool(labels[i]["codes"]) for i in wanted),
            "raised_on_other_members": sum(
                bool(r["codes"]) for r in members if r["claim_id"] not in wanted
            ),
            "signals_by_code": dict(sorted(codes.items())),
            "late_over_14_days_on_expected": sum(_late(14)(labels[i]) for i in wanted),
        }
    outside = [r for r in labels.values() if r["scenario"] is None]
    organic = {
        "claims": len(outside),
        "alerted": sum(any_signal(r) for r in outside),
        "by_code": dict(
            sorted(
                {
                    c: sum(c in r["codes"] for r in outside)
                    for c in {c for r in outside for c in r["codes"]}
                }.items()
            )
        ),
    }

    # 2. Against the public labels, with baselines on the same claims.
    kaggle = [r for r in labels.values() if r["source"] == "kaggle"]
    kaggle_unstaged = [r for r in kaggle if r["scenario"] != "staged_accident"]
    mendeley = [r for r in labels.values() if r["source"] == "mendeley"]
    a = "attributes"
    public = {
        "kaggle": {
            "app: any signal": confusion(kaggle, any_signal),
            "app: photo_reuse": confusion(kaggle, code("photo_reuse")),
            "app: inflated_estimate": confusion(kaggle, code("inflated_estimate")),
            "app: payee_change_before_settlement": confusion(
                kaggle, code("payee_change_before_settlement")
            ),
            "app: any signal, scenario claims left out": confusion(
                [r for r in kaggle if r["scenario"] is None], any_signal
            ),
            **{
                f"candidate: reported more than {d} days late (ADR-123)": confusion(
                    kaggle_unstaged, _late(d)
                )
                for d in LATE_DAYS
            },
            "candidate: late > 14 days and policy under 31 days old (ADR-123)": confusion(
                kaggle_unstaged,
                lambda r: _late(14)(r) and r[a]["days_policy_accident"] != "more than 30",
            ),
            "candidate: late > 14 days and no police report (ADR-123)": confusion(
                kaggle_unstaged, lambda r: _late(14)(r) and r[a]["police_report"] == "No"
            ),
            "baseline: flag every claim": confusion(kaggle, lambda r: True),
            "baseline: fault is the policy holder": confusion(
                kaggle, lambda r: r[a]["fault"] == "Policy Holder"
            ),
            "baseline: policy is not liability-only": confusion(
                kaggle, lambda r: r[a]["base_policy"] != "Liability"
            ),
            "baseline: rural area": confusion(kaggle, lambda r: r[a]["area"] == "Rural"),
        },
        "mendeley": {
            "app: any signal": confusion(mendeley, any_signal),
            "app: inflated_estimate": confusion(mendeley, code("inflated_estimate")),
            "candidate: reported more than 7 days late (ADR-123)": confusion(mendeley, _late(7)),
            "baseline: flag every claim": confusion(mendeley, lambda r: True),
            "baseline: severity is major damage": confusion(
                mendeley, lambda r: r[a]["severity"] == "Major Damage"
            ),
        },
    }

    # 3. Fairness on the Kaggle claims: the same measures per group.
    groups: dict[str, Any] = {}
    rules = {
        "app: any signal": any_signal,
        "candidate: late > 14 days": _late(14),
        "baseline: fault is the policy holder": lambda r: r[a]["fault"] == "Policy Holder",
    }
    for attribute in ("area", "age_band", "vehicle_category"):
        by_value: dict[str, list[Row]] = defaultdict(list)
        for r in kaggle_unstaged:
            by_value[r[a][attribute]].append(r)
        groups[attribute] = {
            rule: {
                value: confusion(rows, flag)
                for value, rows in sorted(by_value.items())
                if len(rows) >= 50
            }
            for rule, flag in rules.items()
        }
        for rule in rules:
            rates = [g["alert_rate"] for g in groups[attribute][rule].values() if g["alert_rate"]]
            groups[attribute][rule]["_alert_rate_ratio_max_min"] = (
                round(max(rates) / min(rates), 2) if rates else None
            )
    return {
        "claims_labelled": len(labels),
        "claims_checked": checked,
        "scenarios": scenarios,
        "alerts_outside_scenarios": organic,
        "public_labels": public,
        "fairness_kaggle": groups,
    }


def _pct(value: float | None) -> str:
    return "-" if value is None else f"{value * 100:.1f}%"


def markdown(m: dict[str, Any]) -> str:
    lines = [
        "# Fraud signals on the v2 set (generated by scripts/datagen/v2/measure.py)",
        "",
        f"Claims labelled: {m['claims_labelled']:,}; fraud-checked by the app: "
        f"{m['claims_checked']:,}.",
        "",
        "## Scenarios (ground truth: labels/gt_scenarios.json)",
        "",
        "| Scenario | Claims | Expected alerts | Raised on expected | Raised on other members "
        "| Signals by code | Expected alerts reported > 14 days late |",
        "|---|---:|---:|---:|---:|---|---:|",
    ]
    for name, s in m["scenarios"].items():
        codes = ", ".join(f"{k} {v}" for k, v in s["signals_by_code"].items()) or "none"
        lines.append(
            f"| {name} | {s['claims']} | {s['expected_alerts']} | {s['raised_on_expected']} | "
            f"{s['raised_on_other_members']} | {codes} | {s['late_over_14_days_on_expected']} |"
        )
    o = m["alerts_outside_scenarios"]
    lines += [
        "",
        f"Outside the scenarios: {o['alerted']} of {o['claims']:,} claims alerted "
        f"({', '.join(f'{k} {v}' for k, v in o['by_code'].items()) or 'none'}).",
    ]
    for source, table in m["public_labels"].items():
        first = next(iter(table.values()))
        lines += [
            "",
            f"## Against the public labels: {source} ({first['n']:,} claims, "
            f"{first['positives']:,} labelled fraud)",
            "",
            "| Rule | Alerts | Alert rate | Precision | Recall | Lift |",
            "|---|---:|---:|---:|---:|---:|",
        ]
        for rule, c in table.items():
            lift = "-" if c["lift"] is None else f"{c['lift']:.2f}"
            lines.append(
                f"| {rule} | {c['alerts']:,} | {_pct(c['alert_rate'])} | {_pct(c['precision'])} "
                f"| {_pct(c['recall'])} | {lift} |"
            )
    lines += ["", "## By group (Kaggle claims, staged-accident claims left out)", ""]
    for attribute, rules in m["fairness_kaggle"].items():
        lines += [
            f"### {attribute}",
            "",
            "| Rule | Group | Claims | Alert rate | Precision | Recall |",
            "|---|---|---:|---:|---:|---:|",
        ]
        for rule, values in rules.items():
            for value, c in values.items():
                if value.startswith("_"):
                    continue
                lines.append(
                    f"| {rule} | {value} | {c['n']:,} | {_pct(c['alert_rate'])} | "
                    f"{_pct(c['precision'])} | {_pct(c['recall'])} |"
                )
            lines.append(
                f"| {rule} | max / min alert rate | | {values['_alert_rate_ratio_max_min']} | | |"
            )
        lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Measure the fraud signals of a v2 run.")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--run", type=Path, default=DEFAULT_RUN)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    metrics = measure(args.data, args.run)
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "metrics.json").write_text(json.dumps(metrics, indent=1) + "\n", "utf-8")
    (args.out / "metrics.md").write_text(markdown(metrics), "utf-8")
    sys.stdout.write(f"wrote {args.out / 'metrics.json'} and metrics.md\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
