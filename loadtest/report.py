"""From the recorded events to evidence/load-test.md and the raw CSVs.

Everything here is arithmetic on the recorded numbers. Assumptions are named where they are
used, and a rehearsal (fake model) is labelled on the report, its tables and its files.
"""

from __future__ import annotations

import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from harness.leak_scan import LeakScanner

Event = dict[str, Any]

RUNBOOK = Path(__file__).with_name("runbook.md")
STRATEGY = Path(__file__).with_name("strategy.md")

# docs/business-case.md section 4.1 (OpenAI official page, checked 2026-12-12; RBI
# reference rate Rs 92.7024 a USD of 2026-12-11): gpt-6-luna, rupees per million tokens.
PRICE_INPUT, PRICE_CACHED, PRICE_OUTPUT = 9.27, 0.93, 46.35
CLAIMS_A_DAY, CLAIMS_A_YEAR, DISASTER_DAY = 4_000, 1_460_000, 40_000
# [assumption] how a claim uses the stages beyond the pipeline.
COPILOT_QUESTIONS_PER_CLAIM = 2.0
SUMMARY_SHARE = 0.05
UTILISATION = 0.7  # [assumption] of an OCR worker (business case 5.1)
TARGETS = (
    ("Intake and extraction done, from claim arrival", "extraction", 180.0),
    ("Coverage check done, from claim arrival", "coverage", 300.0),
    ("Copilot answer (P95 target)", "copilot", 8.0),
)
SATURATED_SAMPLES = 5  # this many samples in a row (one a second) count as saturation


def percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, math.ceil(q * len(ordered)) - 1))]


def stats(values: list[float]) -> dict[str, Any]:
    return {
        "n": len(values),
        "p50": percentile(values, 0.50),
        "p95": percentile(values, 0.95),
        "max": max(values) if values else None,
    }


def load(run_dir: Path) -> tuple[list[Event], list[Event]]:
    def lines(path: Path) -> list[Event]:
        out = []
        for line in path.read_text("utf-8").splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:  # a line cut off when a process was stopped
                continue
        return out

    events = lines(run_dir / "events.jsonl") if (run_dir / "events.jsonl").exists() else []
    server = [e for path in sorted(run_dir.glob("server.jsonl*")) for e in lines(path)]
    return events, sorted(server, key=lambda e: e.get("at", 0))


def progress(events_path: Path) -> str:
    if not events_path.exists():
        return "no events yet"
    text = events_path.read_text("utf-8")
    return (
        f"arrived {text.count(chr(34) + 'kind' + chr(34) + ': ' + chr(34) + 'arrival')}, "
        f"processed {text.count(chr(34) + 'kind' + chr(34) + ': ' + chr(34) + 'processed')}"
    )


def timelines(events: list[Event]) -> list[dict[str, Any]]:
    """One row per claim of the measured window: seconds from its due arrival."""
    rows: dict[str, dict[str, Any]] = {}
    for e in events:
        if e["kind"] == "arrival":
            rows[e["claim"]] = {"claim": e["claim"], "due": e["due"]}
    for e in events:
        row = rows.get(e.get("claim") or "")
        if row is None:
            continue
        if e["kind"] == "processed":
            row["processed"] = e["at"] - row["due"]
            continue
        if e["kind"] != "request" or e["phase"] != "load":
            continue
        step, done = e["step"], e["outcome"] == "completed"
        end = e["end"] - row["due"]
        if step == "intake" and done:
            row["intake"] = end
        elif step == "upload_scan" and done:
            row["ocr_done"] = end
        elif step in ("extraction", "coverage", "damage"):
            row.setdefault("processing_started", e["start"] - row["due"])
            if done:
                row[step] = end
        elif step == "copilot" and done:
            row["answer"] = min(end, row.get("answer", end))
    for row in rows.values():
        ready = row.get("ocr_done", row.get("intake"))
        if ready is not None and "processing_started" in row:
            row["wait"] = max(0.0, row["processing_started"] - ready)
    return sorted(rows.values(), key=lambda r: r["due"])


def request_stats(events: list[Event]) -> dict[str, dict[str, Any]]:
    by_step: dict[str, list[Event]] = defaultdict(list)
    for e in events:
        if e["kind"] == "request" and e["phase"] == "load":
            by_step[e["step"]].append(e)
    out = {}
    for step, items in sorted(by_step.items()):
        entry = stats([e["end"] - e["start"] for e in items])
        entry["held"] = sum(1 for e in items if e["outcome"] == "held")
        entry["errors"] = sum(1 for e in items if e["outcome"] == "error")
        entry["statuses"] = dict(Counter(str(e["status"]) for e in items))
        entry["held_reasons"] = dict(Counter(e["reason"] for e in items if e["reason"]))
        out[step] = entry
    return out


def nfr(rows: list[dict[str, Any]], requests: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for label, key, target in TARGETS:
        if key == "copilot":
            entry = requests.get("copilot", {})
            completed = entry.get("n", 0) - entry.get("held", 0) - entry.get("errors", 0)
            p95, total = entry.get("p95"), entry.get("n", 0)
        else:
            values = [r[key] for r in rows if key in r]
            completed, total, p95 = len(values), len(rows), percentile(values, 0.95)
        within_share = None
        if key != "copilot" and total:
            within_share = sum(1 for r in rows if r.get(key, math.inf) <= target) / total
        # Fewer than 95 in 100 finished: a P95 over the finished ones would hide the rest.
        if not total or p95 is None or completed < 0.95 * total:
            verdict = "not reached"
        else:
            verdict = "pass" if p95 <= target else "fail"
        out.append(
            {
                "target": label,
                "seconds": target,
                "p95": p95,
                "completed": completed,
                "of": total,
                "within_share": within_share,
                "verdict": verdict,
            }
        )
    return out


def tokens(server: list[Event], events: list[Event]) -> dict[str, dict[str, Any]]:
    """Per stage: calls and tokens, and both per run of the stage (a claim's extraction,
    a copilot question, a summary), warm-up included."""
    runs: Counter[str] = Counter()
    for e in events:
        if e["kind"] == "request" and e["outcome"] == "completed":
            runs[e["step"]] += 1
    out: dict[str, dict[str, Any]] = {}
    for e in server:
        if e["kind"] != "llm.usage":
            continue
        entry = out.setdefault(
            e["stage"], {"calls": 0, "tokens_in": 0, "tokens_cached": 0, "tokens_out": 0}
        )
        entry["calls"] += 1
        for field in ("tokens_in", "tokens_cached", "tokens_out"):
            entry[field] += e.get(field, 0)
        # A call without its counts is not a free call: it is reported as uncounted.
        entry["uncounted"] = entry.get("uncounted", 0) + (
            "tokens_in" not in e or "tokens_out" not in e
        )
        entry["retried"] = entry.get("retried", 0) + (e.get("retries", 0) > 0)
        entry["estimated"] = entry.get("estimated", False) or bool(e.get("estimated"))
    for stage, entry in out.items():
        entry["runs"] = runs.get(stage, 0)
        per = entry["runs"] or None
        for field in ("calls", "tokens_in", "tokens_cached", "tokens_out"):
            entry[f"{field}_per_run"] = entry[field] / per if per else None
        cached = min(entry["tokens_cached"], entry["tokens_in"])
        rupees = (
            (entry["tokens_in"] - cached) * PRICE_INPUT
            + cached * PRICE_CACHED
            + entry["tokens_out"] * PRICE_OUTPUT
        ) / 1e6
        entry["rupees"] = rupees
        entry["rupees_per_run"] = rupees / per if per else None
    return out


def cost(stages: dict[str, dict[str, Any]]) -> dict[str, Any]:
    """Cost, tokens and calls of one claim under the stated assumptions, and at scale."""
    weights = {
        "extraction": 1.0,
        "coverage": 1.0,
        "damage": 1.0,
        "copilot": COPILOT_QUESTIONS_PER_CLAIM,
        "summary": SUMMARY_SHARE,
    }
    missing = [stage for stage in weights if stages.get(stage, {}).get("rupees_per_run") is None]
    total = {"rupees": 0.0, "tokens": 0.0, "calls": 0.0}
    for stage, weight in weights.items():
        entry = stages.get(stage)
        if entry is None or entry["rupees_per_run"] is None:
            continue
        total["rupees"] += weight * entry["rupees_per_run"]
        total["tokens"] += weight * (entry["tokens_in_per_run"] + entry["tokens_out_per_run"])
        total["calls"] += weight * entry["calls_per_run"]
    calls = sum(e["calls"] for e in stages.values())
    retried = sum(e["retried"] for e in stages.values())
    per_claim = total["rupees"]
    return {
        "missing_stages": missing,
        "uncounted_calls": sum(e["uncounted"] for e in stages.values()),
        "rupees_per_claim": per_claim,
        "tokens_per_claim": total["tokens"],
        "calls_per_claim": total["calls"],
        "retry_share": retried / calls if calls else 0.0,
        "rupees_per_year": per_claim * CLAIMS_A_YEAR,
        "rupees_per_disaster_day": per_claim * DISASTER_DAY,
        "rupees_this_run": sum(e["rupees"] for e in stages.values()),
    }


def ocr(server: list[Event], claims: int, alone: dict[str, Any], start: float) -> dict[str, Any]:
    """OCR in the measured window. Pages per claim counts the images Tesseract read."""
    mine = [e for e in server if e["kind"] == "ocr_page" and e["at"] >= start]
    under = percentile([e["seconds"] for e in mine], 0.5)
    pages = len(mine) / claims if claims else 0.0

    def workers(rate: float, seconds: float) -> int:
        return math.ceil(rate * pages * seconds / UTILISATION)

    out = {
        "pages": len(mine),
        "errors": sum(1 for e in mine if e["error"]),
        "pages_per_claim": pages,
        "seconds_alone": alone["seconds_per_page"],
        "seconds_under_load_p50": under,
        "seconds_under_load_p95": percentile([e["seconds"] for e in mine], 0.95),
    }
    seconds = under or alone["seconds_per_page"]
    out["workers_normal_average"] = workers(CLAIMS_A_DAY / 86_400, seconds)
    out["workers_disaster_average"] = workers(DISASTER_DAY / 86_400, seconds)
    out["workers_test_peak"] = workers(1000 / 600, seconds)
    return out


def _onset(samples: list[Event], full: Any) -> tuple[float | None, float]:
    """When `full` first held for SATURATED_SAMPLES in a row, and the share of samples."""
    run, onset, hits = 0, None, 0
    for index, sample in enumerate(samples):
        if full(sample):
            hits += 1
            run += 1
            if run == SATURATED_SAMPLES and onset is None:
                onset = samples[index - SATURATED_SAMPLES + 1]["at"]
        else:
            run = 0
    return onset, hits / len(samples) if samples else 0.0


def bottlenecks(server: list[Event], start: float, cpus: int) -> list[dict[str, Any]]:
    """What filled up, earliest first."""
    samples = [e for e in server if e["kind"] == "sample" and e["at"] >= start]
    checks = (
        (
            "request threads",
            lambda s: s["threads_busy"] >= s["threads_total"] or s["threads_waiting"] > 0,
        ),
        (
            "database connections",
            lambda s: "db_capacity" in s and s["db_in_use"] >= s["db_capacity"],
        ),
        (
            "CPU",
            lambda s: (
                (s["cpu_percent"] or 0) >= 90
                if s["cpu_percent"] is not None
                else s["load1"] >= cpus
            ),
        ),
        ("OCR (one Tesseract per core or more)", lambda s: s["ocr_in_flight"] >= cpus),
    )
    found = []
    for name, full in checks:
        onset, share = _onset(samples, full)
        if onset is not None:
            found.append({"resource": name, "after_seconds": onset - start, "share": share})
    held = [
        e
        for e in server
        if e["kind"] == "llm.held" and e["at"] >= start and e.get("error_type") == "RateLimitError"
    ]
    if held:
        found.append(
            {
                "resource": "provider rate limit",
                "after_seconds": held[0]["at"] - start,
                "share": None,
                "calls_refused": len(held),
            }
        )
    return sorted(found, key=lambda f: f["after_seconds"])


def peaks(server: list[Event], start: float) -> dict[str, Any]:
    samples = [e for e in server if e["kind"] == "sample" and e["at"] >= start]
    keys = (
        "threads_busy",
        "threads_waiting",
        "db_in_use",
        "llm_in_flight",
        "ocr_in_flight",
        "cpu_percent",
        "load1",
    )
    out = {k: max((s[k] for s in samples if s.get(k) is not None), default=None) for k in keys}
    for k in ("threads_busy", "llm_in_flight"):
        out[f"{k}_p50"] = percentile([s[k] for s in samples], 0.5)
    out["db_capacity"] = next((s["db_capacity"] for s in samples if "db_capacity" in s), None)
    return out


def backlog(rows: list[dict[str, Any]], start: float, step: float = 30.0) -> list[dict[str, Any]]:
    """Claims due, claims processed and the difference, every `step` seconds."""
    if not rows:
        return []
    done = sorted(r["due"] + r["processed"] - start for r in rows if "processed" in r)
    due = sorted(r["due"] - start for r in rows)
    end = max(due[-1], done[-1] if done else 0.0)
    out = []
    for i in range(1, math.ceil(end / step) + 1):
        at = i * step
        arrived = sum(1 for d in due if d <= at)
        processed = sum(1 for d in done if d <= at)
        out.append(
            {"seconds": at, "arrived": arrived, "processed": processed, "open": arrived - processed}
        )
    return out


def analyse(events: list[Event], server: list[Event], meta: dict[str, Any]) -> dict[str, Any]:
    start = next(e["at"] for e in events if e["kind"] == "start")
    end_event = next((e for e in reversed(events) if e["kind"] == "end"), None)
    rows = timelines(events)
    requests = request_stats(events)
    stages = tokens(server, events)
    claims = meta["settings"]["claims"]
    window = meta["settings"]["window_seconds"]
    accepted = sum(1 for r in rows if "intake" in r)
    processed = [r for r in rows if "processed" in r]
    last_done = max((r["due"] + r["processed"] - start for r in processed), default=None)
    total = sum(v["n"] for v in requests.values())
    calls = [e for e in server if e["kind"] == "model_call" and e["at"] >= start]
    return {
        "meta": meta,
        "drained": bool(end_event and end_event["drained"]),
        "run_seconds": (end_event["at"] - start) if end_event else None,
        "claims": {
            "planned": claims,
            "arrived": len(rows),
            "accepted": accepted,
            "accepted_within_window": sum(
                1 for r in rows if "intake" in r and r["due"] + r["intake"] - start <= window
            ),
            "processed": len(processed),
            "processed_within_window": sum(
                1 for r in processed if r["due"] + r["processed"] - start <= window
            ),
        },
        "throughput": {
            "accepted_per_minute": accepted / window * 60 if window else None,
            "processed_per_minute": len(processed) / last_done * 60 if last_done else None,
            "requests_per_second": total / (end_event["at"] - start) if end_event else None,
        },
        "catch_up_seconds": max(0.0, last_done - window)
        if last_done is not None and len(processed) == accepted == claims
        else None,
        "requests": requests,
        "error_rate": sum(v["errors"] for v in requests.values()) / total if total else 0.0,
        "held_rate": sum(v["held"] for v in requests.values()) / total if total else 0.0,
        "timeline": {
            key: stats([r[key] for r in rows if key in r])
            for key in (
                "intake",
                "ocr_done",
                "wait",
                "extraction",
                "coverage",
                "damage",
                "answer",
                "processed",
            )
        },
        "nfr": nfr(rows, requests),
        "model_calls": {
            stage: dict(
                stats([e["seconds"] for e in calls if e["stage"] == stage]),
                errors=dict(
                    Counter(e["error"] for e in calls if e["stage"] == stage and e["error"])
                ),
            )
            for stage in sorted({e["stage"] for e in calls})
        },
        "tokens": stages,
        "cost": cost(stages),
        "ocr": ocr(server, accepted, meta["ocr_alone"], start),
        "bottlenecks": bottlenecks(server, start, meta["machine"]["cpus"] or 1),
        "peaks": peaks(server, start),
        "backlog": backlog(rows, start),
    }


# --- writing ---


def _n(value: Any, digits: int = 1) -> str:
    if value is None:
        return "not reached"
    return f"{value:,.{digits}f}" if isinstance(value, float) else f"{value:,}"


def _table(head: list[str], rows: list[list[str]]) -> str:
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    lines += ["| " + " | ".join(row) + " |" for row in rows]
    return "\n".join(lines) + "\n"


EXPLAIN = {
    "request threads": (
        "Every request but the upload's body read runs on Starlette's worker threads (40), "
        "and OCR (W33) and model calls (W42, W113) run inside the request. A thread waiting "
        "for Tesseract or the provider serves nobody else, so intake, reads and copilot "
        "questions queue behind it."
    ),
    "database connections": (
        "The engine keeps SQLAlchemy's default pool (5 and 10 overflow) per process; "
        "requests wait up to 30 s for a connection and then fail."
    ),
    "CPU": (
        "One machine runs the API, Tesseract, the embedding model, image redaction and the "
        "load generator. When the cores are full, every step slows down together."
    ),
    "OCR (one Tesseract per core or more)": (
        "OCR runs inside the upload request (W33) with no limit on how many Tesseract "
        "processes run at once, so pages compete for the same cores."
    ),
    "provider rate limit": (
        "The provider refused calls (HTTP 429) after the client's two retries. The stage was "
        "held, stored nothing, and was asked again later by the driver."
    ),
}


def render(result: dict[str, Any], leaks: list[str], raw: str) -> str:
    meta, claims = result["meta"], result["claims"]
    real = meta["mode"] == "real"
    out = [RUNBOOK.read_text("utf-8").rstrip(), ""]
    if real:
        out.append("## Results\n\nMeasured against the OpenAI API (gpt-6-luna).\n")
    else:
        out.append(
            "## Results: REHEARSAL, NOT A MEASUREMENT\n\n"
            "**The model was a stand-in that only waits.** Model latencies, token counts and "
            "costs below are assumptions (`loadtest/fake.py`); none of them is a performance "
            "or cost result, and the pass/fail column does not say how the system performs. "
            "The embedder was also a stand-in. What the rehearsal can show is that the "
            "harness works, what OCR and the database do under this load, and the way "
            "requests wait; how full the request threads are depends on the model's latency, "
            "which is assumed here. The owner's real run replaces this section.\n"
        )
    machine = meta["machine"]
    out.append(
        f"Run started {meta['started_utc'].replace('+00:00', '')} UTC at commit {meta['commit']}"
        f"{' with uncommitted changes' if meta['uncommitted_changes'] else ''}. "
        f"{machine['platform']}, {machine['cpus']} CPUs, {machine['memory_gb']} GB, Python "
        f"{machine['python']}, database {machine['database']}, uvicorn with "
        f"{meta['server_processes']} process(es); the load generator ran on the same machine. "
        f"Raw numbers: `{raw}`.\n"
    )
    s = meta["settings"]
    out.append(
        f"Plan: {s['claims']:,} claims in {s['window_seconds']:.0f} s, each with an email, a "
        f"photo, a two-page scan and an estimate; {s['adjusters']} adjusters; "
        f"{s['pipeline_clients']} pipeline clients; damage on {s['damage_share']:.0%} of claims.\n"
    )
    if not result["drained"]:
        out.append(
            f"**The backlog was not cleared** within {s['max_seconds'] / 60:.0f} minutes: "
            f"{claims['processed']:,} of {claims['planned']:,} claims were processed. Figures "
            "about finished claims describe only those.\n"
        )

    t = result["throughput"]
    out.append("### Throughput and backlog\n")
    out.append(
        _table(
            ["Measure", "Value"],
            [
                ["Claims planned / arrived", f"{claims['planned']:,} / {claims['arrived']:,}"],
                [
                    "Accepted by intake (within the window)",
                    f"{claims['accepted']:,} ({claims['accepted_within_window']:,})",
                ],
                [
                    "All stages handled, a held stage included (within the window)",
                    f"{claims['processed']:,} ({claims['processed_within_window']:,})",
                ],
                ["Processed claims a minute", _n(t["processed_per_minute"])],
                ["Requests a second", _n(t["requests_per_second"])],
                ["Backlog catch-up after the window, s", _n(result["catch_up_seconds"])],
                ["Error rate (4xx, 5xx, no answer)", f"{result['error_rate']:.2%}"],
                ["Held rate (202, nothing stored)", f"{result['held_rate']:.2%}"],
            ],
        )
    )
    out.append("Open claims over time:\n")
    step = max(1, len(result["backlog"]) // 20)
    out.append(
        _table(
            ["Second", "Arrived", "Processed", "Open"],
            [
                [_n(b["seconds"], 0), _n(b["arrived"]), _n(b["processed"]), _n(b["open"])]
                for b in result["backlog"][::step]
            ],
        )
    )

    out.append("### Latency per request, s\n")
    out.append(
        _table(
            ["Step", "Requests", "P50", "P95", "Max", "Held", "Errors"],
            [
                [step_name, _n(v["n"])]
                + [_n(v["p50"], 2), _n(v["p95"], 2), _n(v["max"], 2)]
                + [_n(v["held"]), _n(v["errors"])]
                for step_name, v in result["requests"].items()
            ],
        )
    )
    reasons = {k: v["held_reasons"] for k, v in result["requests"].items() if v["held_reasons"]}
    if reasons:
        out.append(f"Held reasons: `{json.dumps(reasons)}`.\n")
    out.append("`upload_scan` is OCR inside the upload request (W33).\n")

    out.append("### Time from claim arrival, s\n")
    labels = {
        "intake": "Intake answered",
        "ocr_done": "Scan read (OCR done)",
        "wait": "Wait for a pipeline client (the missing queue)",
        "extraction": "Extraction done",
        "coverage": "Coverage done",
        "damage": "Damage done",
        "answer": "First copilot answer",
        "processed": "All stages done",
    }
    out.append(
        _table(
            ["Stage", "Claims", "P50", "P95", "Max"],
            [
                [labels[k], _n(v["n"]), _n(v["p50"], 2), _n(v["p95"], 2), _n(v["max"], 2)]
                for k, v in result["timeline"].items()
            ],
        )
    )

    out.append("### Targets\n" if real else "### Targets (rehearsal: not a verdict)\n")
    out.append(
        _table(
            ["Target", "Limit, s", "P95, s", "Completed", "Within limit", "Verdict"],
            [
                [
                    r["target"],
                    _n(r["seconds"], 0),
                    _n(r["p95"], 2),
                    f"{r['completed']:,} of {r['of']:,}",
                    "-" if r["within_share"] is None else f"{r['within_share']:.1%}",
                    r["verdict"] if real else f"({r['verdict']})",
                ]
                for r in result["nfr"]
            ],
        )
    )
    out.append(
        "Each time starts when the claim was due to arrive, so it includes any wait for a "
        "client. Fewer than 95% completed is `not reached`, whatever the P95 of the rest.\n"
    )

    out.append("### First bottleneck\n" if real else "### First bottleneck (rehearsal)\n")
    found = result["bottlenecks"]
    if found:
        first = found[0]
        out.append(
            f"**{first['resource']}**, full from {first['after_seconds']:.0f} s into the run. "
            f"{EXPLAIN[first['resource']]}\n"
        )
        out.append(
            _table(
                ["Resource", "First full at, s", "Share of the run full", "Calls refused"],
                [
                    [
                        f["resource"],
                        _n(f["after_seconds"], 0),
                        "-" if f["share"] is None else f"{f['share']:.0%}",
                        _n(f.get("calls_refused", 0)),
                    ]
                    for f in found
                ],
            )
        )
    else:
        out.append(
            "Nothing that was sampled stayed full for 5 s: at this load the limit was the "
            "arrival rate itself.\n"
        )
    p = result["peaks"]
    out.append(
        f"Half of the time at least {p['threads_busy_p50']} request threads were busy and "
        f"{p['llm_in_flight_p50']} model calls were in flight, each holding a thread.\n"
    )
    out.append(
        f"Peaks: {p['threads_busy']} busy request threads, {p['threads_waiting']} requests "
        f"waiting for one, {p['db_in_use']} of {p['db_capacity']} database connections, "
        f"{p['llm_in_flight']} model "
        f"calls and {p['ocr_in_flight']} OCR processes at once, CPU {p['cpu_percent']}%, "
        f"load {p['load1']}.\n"
    )

    o = result["ocr"]
    out.append("### OCR\n")
    out.append(
        _table(
            ["Measure", "Value"],
            [
                ["Pages read by OCR (failed)", f"{o['pages']:,} ({o['errors']})"],
                ["OCR pages per claim", _n(o["pages_per_claim"], 2)],
                ["Seconds a page, nothing else running", _n(o["seconds_alone"], 2)],
                [
                    "Seconds a page under load, P50 / P95",
                    f"{_n(o['seconds_under_load_p50'], 2)} / {_n(o['seconds_under_load_p95'], 2)}",
                ],
            ],
        )
    )
    out.append(
        "OCR workers = ceil(claims a second x pages a claim x seconds a page / 0.7), with "
        "the P50 under load and 0.7 utilisation [assumption]: "
        f"**{o['workers_test_peak']}** at this test's 1.67 claims/s, "
        f"**{o['workers_normal_average']}** at the normal average of 0.046 claims/s and "
        f"**{o['workers_disaster_average']}** at the 40,000-a-day average of 0.463 claims/s. "
        "A worker here is one Tesseract process with the cores it used.\n"
    )

    out.append("### Tokens, calls and cost\n")
    estimated = " (ESTIMATED, not measured)" if not real else ""
    out.append(f"Per run of a stage (warm-up included){estimated}:\n")
    out.append(
        _table(
            ["Stage", "Runs", "Calls", "Input", "Cached", "Output", "Rs per run"],
            [
                [
                    stage,
                    _n(v["runs"]),
                    _n(v["calls_per_run"], 2),
                    _n(v["tokens_in_per_run"], 0),
                    _n(v["tokens_cached_per_run"], 0),
                    _n(v["tokens_out_per_run"], 0),
                    _n(v["rupees_per_run"], 4),
                ]
                for stage, v in sorted(result["tokens"].items())
            ],
        )
    )
    c = result["cost"]
    if c["uncounted_calls"]:
        out.append(
            f"**{c['uncounted_calls']:,} answered calls came without token counts**: tokens and "
            "cost below are too low by their share.\n"
        )
    if c["missing_stages"]:
        out.append(f"**Not measured, so left out of the totals:** {c['missing_stages']}.\n")
    out.append(
        f"One claim = extraction + coverage + damage + {COPILOT_QUESTIONS_PER_CLAIM:g} copilot "
        f"questions + {SUMMARY_SHARE:.0%} of a summary [assumption].\n"
    )
    out.append(
        _table(
            ["Measure", "Value"],
            [
                ["Model calls a claim", _n(c["calls_per_claim"], 2)],
                ["Tokens a claim (input + output)", _n(c["tokens_per_claim"], 0)],
                ["Share of calls retried", f"{c['retry_share']:.2%}"],
                ["LLM cost a claim, Rs", _n(c["rupees_per_claim"], 4)],
                ["A year (1,460,000 claims), Rs", _n(c["rupees_per_year"], 0)],
                ["A disaster day (40,000 claims), Rs", _n(c["rupees_per_disaster_day"], 0)],
                ["This run, Rs", _n(c["rupees_this_run"], 2)],
                [
                    "Rate needed at 100 claims a minute",
                    f"{_n(100 * c['calls_per_claim'], 0)} requests and "
                    f"{_n(100 * c['tokens_per_claim'], 0)} tokens a minute",
                ],
            ],
        )
    )
    out.append(
        "Prices: gpt-6-luna, Rs 9.27 input, 0.93 cached, 46.35 output per million tokens "
        "(business case 4.1, checked 2026-12-12). Add 10% if regional processing applies "
        "[unconfirmed]. Copilot turns are counted per question.\n"
    )
    if result["model_calls"]:
        out.append("Model call time, s" + estimated + ":\n")
        out.append(
            _table(
                ["Stage", "Calls", "P50", "P95", "Errors"],
                [
                    [stage, _n(v["n"]), _n(v["p50"], 2), _n(v["p95"], 2)]
                    + [json.dumps(v["errors"]) if v["errors"] else "0"]
                    for stage, v in result["model_calls"].items()
                ],
            )
        )
    out.append(STRATEGY.read_text("utf-8").rstrip() + "\n")
    out.append(
        "### Leak scan\n\n"
        + (
            "The server log and the recorded events were scanned for the canary values: 0 hits.\n"
            if not leaks
            else f"**CANARY HITS: {leaks}**: investigate before using this run.\n"
        )
    )
    return "\n".join(out)


def _csv(path: Path, rows: list[dict[str, Any]]) -> None:
    keys = list(dict.fromkeys(k for row in rows for k in row))
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=keys, lineterminator="\n")
        writer.writeheader()
        writer.writerows(
            {k: round(v, 3) if isinstance(v, float) else v for k, v in row.items()} for row in rows
        )


def scan_leaks(run_dir: Path) -> list[str]:
    scanner = LeakScanner.from_file()
    items = [
        (path.name, path.read_text("utf-8", errors="replace"))
        for path in sorted(run_dir.glob("*"))
        if path.name.startswith(("server.", "events."))
    ]
    return sorted({f"{h.data_class}@{h.where}" for h in scanner.scan_many(items)})


def write(run_dir: Path, meta: dict[str, Any], report: Path, raw: Path) -> str:
    events, server = load(run_dir)
    result = analyse(events, server, meta)
    leaks = scan_leaks(run_dir)
    raw.mkdir(parents=True, exist_ok=True)
    result["leaks"] = leaks
    start = next(e["at"] for e in events if e["kind"] == "start")
    (raw / "summary.json").write_text(json.dumps(result, indent=1) + "\n", "utf-8")
    _csv(raw / "claims.csv", [dict(r, due=0.0) for r in timelines(events)])
    _csv(
        raw / "requests.csv",
        [
            {
                "phase": e["phase"],
                "step": e["step"],
                "claim": e["claim"],
                "start_s": e["start"] - start,  # negative: warm-up
                "seconds": e["end"] - e["start"],
                "status": e["status"],
                "outcome": e["outcome"],
                "reason": e["reason"],
                "attempt": e["attempt"],
            }
            for e in events
            if e["kind"] == "request"
        ],
    )
    _csv(raw / "samples.csv", [e for e in server if e["kind"] == "sample"])
    _csv(raw / "model_calls.csv", [e for e in server if e["kind"] == "model_call"])
    try:
        shown = str(raw.relative_to(report.parent.parent))
    except ValueError:
        shown = str(raw)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(render(result, leaks, shown), "utf-8")
    c = result["claims"]
    return (
        f"{c['processed']} of {c['planned']} claims processed, backlog "
        f"{'cleared' if result['drained'] else 'NOT cleared'}, errors {result['error_rate']:.2%}, "
        f"leak hits {len(leaks)}"
    )
