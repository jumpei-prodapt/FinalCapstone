"""Model stages measured on the near-real sample (ADR-136, W162).

    uv run --env-file .env python -m scripts.eval_near_real --max-calls 1000   # real model
    uv run python -m scripts.eval_near_real --fake                           # no key, no network

Input: the sample of `python -m scripts.datagen.nearreal` (data/near_real/, git-ignored,
160 claims with seed 20261216). Each claim goes through the application the way the eval
gate's claims do (harness/eval_run.py): its own SQLite database, the wording of its arm
(sparse or dense MOTOR-PKG 2026.1), its policy schedule record, POST /claims with its
realistic synthetic identity, each file through POST /intake/documents (scans are read by
the local Tesseract OCR, then tokenised), POST /claims/{id}/extraction and
POST /claims/{id}/coverage. The gateway, its checks, the parsers and the system's own
rules all run; nothing is called around them.

Red line 1 while measuring: every sensitive value of the sample (and the repository's
canaries) is written to a tripwire file that the gateway loads through LLM_TRIPWIRE_FILE
(ADR-038), so a prompt that still holds one of them in any spacing or case is held by the
app before any call and counted, never sent. What the tripwire cannot see is a value the
OCR misread into another string; the offline recall measurement covers that case
(scripts/datagen/nearreal/measure_recall.py).

A hard cap: the transport refuses every call after --max-calls (the gateway turns that
into an llm_unavailable hold, counted as `capped`).

Scored with the eval gate's own functions (harness/eval_gate.py: field normalisation,
claim-level rule, citation faithfulness), by field, document kind, scan level, wording arm
and incident. Outputs (`--out`, default evidence/near-real-data/model-run-<mode>/):
`summary.json` (metrics, holds, intake refusals, calls, tokens, cost) and `claims.json`
(per claim: statuses, reason codes, field correctness, condition results and evidence
references; never a value, a prompt or model text).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from harness import eval_gate, eval_run
from harness.eval_run import ClaimRun, DocRefs, Exchange, RunOutput, StandInEmbedder
from scripts.eval_damage_public import UsageCounter

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_SAMPLE = ROOT / "data" / "near_real"
DEFAULT_MAX_CALLS = 1000
STAFF = eval_run.STAFF


# --- transports ---


class CallCap:
    """Counts calls across threads and refuses every call past the cap."""

    def __init__(self, cap: int) -> None:
        self.cap = cap
        self.calls = 0
        self.refused = 0
        self._lock = threading.Lock()

    def take(self) -> bool:
        with self._lock:
            if self.calls >= self.cap:
                self.refused += 1
                return False
            self.calls += 1
            return True


class CapReached(RuntimeError):
    """The run's call cap is spent (no value in the message)."""


@dataclass
class Transport:
    """The real transport (or a stand-in) behind a cap; keeps purpose and sizes only."""

    inner: Any
    cap: CallCap
    exchanges: list[Exchange] = field(default_factory=list)
    prompt_chars: Counter[str] = field(default_factory=Counter)
    calls_by_purpose: Counter[str] = field(default_factory=Counter)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None,
        images: list[bytes] | None = None,
    ) -> str:
        if images:
            raise ValueError("this run sends no images")
        if not self.cap.take():
            raise CapReached("call_cap_reached")
        prompt = json.dumps(messages, ensure_ascii=False)
        with self._lock:
            self.prompt_chars[purpose] += len(prompt)
            self.calls_by_purpose[purpose] += 1
        reply: str = self.inner.complete(
            purpose=purpose, model=model, messages=messages, response_format=response_format
        )
        with self._lock:
            self.exchanges.append(Exchange(purpose, prompt, reply))
        return reply


class EmptyModel:
    """--fake: answers every prompt with no facts and no conditions."""

    def complete(self, **_kwargs: Any) -> str:
        return json.dumps({"facts": [], "conditions": []})


# --- held reasons and intake, from the app's own log events ---


class Events(logging.Handler):
    """Counts the reason codes of held model calls (`llm.held` and stage events)."""

    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.held: Counter[str] = Counter()
        self._lock_counts = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        message = record.getMessage()
        if "held" not in message:
            return
        reason = getattr(record, "reason", None)
        with self._lock_counts:
            self.held[f"{message}:{reason}"] += 1


def _without_business_names(text: str) -> str:
    """The text with the sample's garage and police station names taken out (any case)."""
    from scripts.datagen.nearreal.documents import GARAGES, STATIONS

    for name in (*GARAGES, *STATIONS):
        text = re.sub(re.escape(name), " ", text, flags=re.IGNORECASE)
    return text


def _count_blocks() -> tuple[Counter[str], Any]:
    """Wrap the gateway's prompt check for this process (as tests/integration/eval_dry_run
    does) to count which check held a prompt: the recognisers' clear-value check or the
    tripwire, by data class. Counts only; the check's answer is unchanged."""
    from app.llm import gateway as gw
    from app.privacy import scan

    counts: Counter[str] = Counter()
    lock = threading.Lock()
    original = gw.LLMGateway._blocked  # noqa: SLF001

    def blocked(self: Any, *texts: str) -> bool:
        result = original(self, *texts)
        if result:
            found = sorted(
                {f for t in texts for f in scan.clear_value_findings(t)}
                | ({"listed_name_word"} if any(scan.listed_name_words(t) for t in texts) else set())
            )
            wire = sorted({c for t in texts for c in self._tripwire.classes_in(t)})  # noqa: SLF001
            with lock:
                counts["held_prompts"] += 1
                counts["recogniser_check" if found else "tripwire_only"] += 1
                for finding in found:
                    counts[f"recogniser:{finding}"] += 1
                if "listed_name_word" in found and not any(
                    scan.listed_name_words(_without_business_names(t)) for t in texts
                ):
                    # every listed name word of the prompt is inside a garage or police
                    # station name of the sample: a business name held the prompt (W197)
                    counts["listed_name_word_only_in_business_names"] += 1
                for data_class in wire:
                    counts[f"tripwire:{data_class}"] += 1
                    if not found:
                        counts[f"tripwire_only:{data_class}"] += 1
        return result

    gw.LLMGateway._blocked = blocked  # type: ignore[method-assign]  # noqa: SLF001

    def restore() -> None:
        gw.LLMGateway._blocked = original  # type: ignore[method-assign]  # noqa: SLF001

    return counts, restore


# --- one claim ---


@dataclass
class Outcome:
    run: ClaimRun
    documents: dict[str, dict[str, Any]]  # ref -> intake status (no text)


def _tripwire_file(sample: Path, out: Path) -> Path:
    planted = json.loads((sample / "tripwire.json").read_text("utf-8"))["canaries"]
    canaries = json.loads((ROOT / "eval" / "canaries.json").read_text("utf-8"))["canaries"]
    merged = planted + [{"data_class": c["data_class"], "value": c["value"]} for c in canaries]
    path = out / "tripwire.json"
    path.write_text(json.dumps({"canaries": merged}, ensure_ascii=False), "utf-8")
    return path


def run_claim(claim: dict[str, Any], sample: Path, transport: Transport, refs: DocRefs) -> Outcome:
    from fastapi.testclient import TestClient

    from app import users
    from app.config import Settings
    from app.main import create_app

    with tempfile.TemporaryDirectory() as tmp:
        settings = Settings(
            database_url=f"sqlite:///{Path(tmp) / 'nr.db'}",
            token_pepper=eval_run.EVAL_PEPPER,
            vault_key=eval_run.EVAL_VAULT_KEY,
            document_key=eval_run.EVAL_DOCUMENT_KEY,
        )
        app = create_app(settings)
        try:
            app.state.llm_transport = transport
            app.state.embedder = StandInEmbedder()
            tokens = {
                name: users.create_user(app.state.db, name, role) for name, role in STAFF.items()
            }
            client = TestClient(app, raise_server_exceptions=False)
            return _drive(client, tokens, claim, sample, refs)
        finally:
            app.state.db.engine.dispose()


def _drive(
    client: Any, tokens: dict[str, str], claim: dict[str, Any], sample: Path, refs: DocRefs
) -> Outcome:
    keys = iter(range(1, 10_000))
    ref = claim["ref"]

    def call(user: str, method: str, path: str, **kwargs: Any) -> Any:
        headers = {"Authorization": f"Bearer {tokens[user]}"}
        if method == "POST":
            headers["Idempotency-Key"] = f"nr-{ref}-{next(keys)}"
        return client.request(method, path, headers=headers, **kwargs)

    arm = claim["wording_arm"]
    wording = json.loads((sample / "wordings" / f"motor_pkg_2026_1_{arm}.json").read_text("utf-8"))
    if call("manager", "POST", "/policy-wordings", json=wording).status_code != 201:
        raise RuntimeError("wording_not_loaded")
    if call(
        "manager", "PUT", "/policy-schedules", json=claim["schedule_record"]
    ).status_code not in (200, 201):
        raise RuntimeError("schedule_not_loaded")
    ident = claim["identity"]
    form = {
        "claim_id": ref,
        "policy_number": ident["policy"],
        "vehicle_reg": ident["plate"],
        "vin": ident["vin"],
        **claim["form"],
        "claimant": {
            "name": ident["name"],
            "phone": ident["phone"],
            "email": ident["email"],
            "address": ident["address"],
            "licence_number": ident["licence"],
        },
        "payee": {
            "account_holder": ident["name"],
            "account_number": ident["account"],
            "ifsc": ident["ifsc"],
        },
    }
    result = ClaimRun()
    documents: dict[str, dict[str, Any]] = {}
    response = call("intake", "POST", "/claims", json=form)
    if response.status_code != 201:
        result.extraction_status = f"claim_http_{response.status_code}"
        return Outcome(result, documents)
    doc_ids: dict[str, str] = {}
    for doc in claim["documents"]:
        path = sample / doc["file"]
        is_email = doc["kind"] == "email"
        # Intake takes a declared document kind for medical reports only (ADR-072): the
        # others are stored as `other`, as the eval gate's documents are.
        data = {"kind": "email" if is_email else "document", "claim_id": ref}
        if doc["kind"] == "medical_report":  # plan B (ADR-164): declared, as a handler would
            data["document_kind"] = "medical_report"
        response = call(
            "intake",
            "POST",
            "/intake/documents",
            data=data,
            files={
                "file": (
                    path.name,
                    path.read_bytes(),
                    "message/rfc822" if is_email else "application/pdf",
                )
            },
        )
        if response.status_code != 201:
            result.upload_failures += 1
            documents[doc["ref"]] = {"upload": response.status_code}
            continue
        document_id = str(response.json()["document_id"])
        doc_ids[document_id] = doc["ref"]
        refs.add(document_id, f"nr-doc:{ref}:{doc['ref']}")
        detail = call("intake", "GET", f"/documents/{document_id}")
        body = detail.json() if detail.status_code == 200 else {}
        documents[doc["ref"]] = {
            "upload": 201,
            "ocr_status": body.get("ocr_status"),
            "pages": body.get("page_count"),
            "text_kept": body.get("text") is not None,
            "warnings": sorted(w.get("code", "") for w in body.get("warnings", [])),
            "link": body.get("link"),
        }
    response = call("adjuster", "POST", f"/claims/{ref}/extraction")
    body = (
        response.json()
        if response.headers.get("content-type", "").startswith("application/json")
        else {}
    )
    result.extraction_status = str(body.get("status", f"http_{response.status_code}"))
    result.extraction_reason = body.get("reason")
    for fact in body.get("facts", []) if result.extraction_status == "completed" else []:
        doc_ref = doc_ids.get(str(fact.get("document_id")))
        if doc_ref is not None:
            result.facts.setdefault(doc_ref, []).append(fact)
    response = call("adjuster", "POST", f"/claims/{ref}/coverage")
    body = (
        response.json()
        if response.headers.get("content-type", "").startswith("application/json")
        else {}
    )
    result.coverage_status = str(body.get("status", f"http_{response.status_code}"))
    result.coverage_reason = body.get("reason")
    if result.coverage_status == "completed":
        result.wording_version = (body.get("wording") or {}).get("version")
        for item in body.get("results", []):
            evidence = item.get("evidence")
            if evidence is not None:
                evidence = {
                    "document": doc_ids.get(str(evidence.get("document_id"))),
                    "page": evidence.get("page"),
                }
            result.results[str(item["condition_code"])] = {
                "result": item.get("result"),
                "clause": (item.get("policy_citation") or {}).get("clause_code"),
                "wording_version": (item.get("policy_citation") or {}).get("wording_version"),
                "evidence": evidence,
                "rationale": item.get("rationale"),
            }
    response = call("adjuster", "GET", f"/claims/{ref}")
    if response.status_code == 200:
        result.claim_status = str(response.json().get("status"))
    return Outcome(result, documents)


# --- scoring ---


def gate_cases(data: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, tuple[str, str]]]:
    """The sample's cases in the gate's shape: {"value_of": class} becomes {"canary": key}
    whose expected token the run computes from the claim's own value."""
    by_claim = {c["ref"]: c for c in data["claims"]}
    keys: dict[str, tuple[str, str]] = {}
    out = []
    for case in data["cases"]:
        case = dict(case)
        if case["task"] == "extraction":
            expected = {}
            for name, want in case["expected"].items():
                if isinstance(want, dict) and "value_of" in want:
                    data_class = want["value_of"]
                    key = f"{case['claim']}|{data_class}"
                    keys[key] = (
                        data_class,
                        by_claim[case["claim"]]["identity"][_IDENTITY_FIELD[data_class]],
                    )
                    expected[name] = {"canary": key}
                else:
                    expected[name] = want
            case["expected"] = expected
        out.append(case)
    return out, keys


_IDENTITY_FIELD = {
    "vehicle.plate": "plate",
    "policy.number": "policy",
    "personal.licence": "licence",
    "vehicle.vin": "vin",
}


def breakdown(cases: list[dict[str, Any]], run: RunOutput, data: dict[str, Any]) -> dict[str, Any]:
    """Extraction by field, kind and level; coverage and citation by arm and incident."""
    claims = {c["ref"]: c for c in data["claims"]}
    ratios: dict[str, dict[str, eval_gate.Ratio]] = defaultdict(
        lambda: defaultdict(eval_gate.Ratio)
    )
    for case in cases:
        claim = run.claims.get(case["claim"])
        if case["task"] == "extraction":
            facts = [] if claim is None else claim.facts.get(case["document"], [])
            level = "digital" if case["level"] is None else f"L{case['level']}"
            for name, expected in case["expected"].items():
                ok, _fact = eval_gate._field_correct(name, expected, facts, run)  # noqa: SLF001 - the gate's own rule
                ratios["extraction_by_level"][level].add(ok)
                ratios["extraction_by_kind"][case["kind"]].add(ok)
                ratios["extraction_by_field"][name].add(ok)
                ratios["extraction_by_kind_level"][f"{case['kind']}:{level}"].add(ok)
        elif case["task"] == "coverage":
            answer = (
                "held"
                if claim is None or claim.coverage_status != "completed"
                else eval_gate.claim_level(claim.results)
            )
            agree = answer == case["expected"]
            ratios["coverage_by_arm"][case["arm"]].add(agree)
            ratios["coverage_by_incident"][claims[case["claim"]]["incident"]].add(agree)
        elif case["task"] == "citation":
            result = None if claim is None else claim.results.get(case["condition"])
            if result is None or result.get("result") not in ("met", "not_met"):
                ratios["citation_abstained_by_arm"][case["arm"]].add(True)
                continue
            ratios["citation_by_arm"][case["arm"]].add(eval_gate._faithful(case, result))  # noqa: SLF001
            ratios["citation_by_condition"][case["condition"]].add(
                eval_gate._faithful(case, result)
            )  # noqa: SLF001
    condition_agreement: dict[str, eval_gate.Ratio] = defaultdict(eval_gate.Ratio)
    confusion: Counter[str] = Counter()
    for ref, claim_data in claims.items():
        claim = run.claims.get(ref)
        for code, label in claim_data["conditions"].items():
            got = (
                "held"
                if claim is None or claim.coverage_status != "completed"
                else str((claim.results.get(code) or {}).get("result", "missing"))
            )
            condition_agreement[code].add(got == label["label"])
            confusion[f"{code}: {label['label']} -> {got}"] += 1
    return {
        **{
            name: {k: _ratio(v) for k, v in sorted(group.items())} for name, group in ratios.items()
        },
        "condition_agreement": {k: _ratio(v) for k, v in sorted(condition_agreement.items())},
        "condition_confusion": dict(sorted(confusion.items())),
    }


def _ratio(r: eval_gate.Ratio) -> dict[str, Any]:
    return {"hit": r.hit, "total": r.total, "value": None if r.value is None else round(r.value, 4)}


def _commit() -> str:
    try:
        return subprocess.run(  # noqa: S603 - a fixed git command, no shell
            ["git", "rev-parse", "--short", "HEAD"],  # noqa: S607
            capture_output=True,
            text=True,
            check=False,
            cwd=ROOT,
        ).stdout.strip()
    except OSError:
        return "unknown"


# --- main ---


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--fake", action="store_true", help="stand-in model: no key, no network")
    parser.add_argument("--sample", type=Path, default=DEFAULT_SAMPLE)
    parser.add_argument(
        "--claims", type=int, default=None, help="only the first N claims of the sample"
    )
    parser.add_argument("--max-calls", type=int, default=DEFAULT_MAX_CALLS)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--out", type=Path, default=None)
    args = parser.parse_args(argv)

    if not (args.sample / "cases.json").exists() and args.sample == DEFAULT_SAMPLE:
        # One command for the owner: the sample is git-ignored, so build it (seeded,
        # identical on every machine) when this checkout does not have it yet.
        from scripts.datagen.nearreal import build

        sys.stderr.write(f"building the sample in {args.sample} (about 2 minutes)\n")
        build.build(args.sample)
    data = json.loads((args.sample / "cases.json").read_text("utf-8"))
    claims = data["claims"][: args.claims] if args.claims else data["claims"]
    chosen = {c["ref"] for c in claims}
    data = {**data, "claims": claims, "cases": [c for c in data["cases"] if c["claim"] in chosen]}
    mode = "fake" if args.fake else "real"
    out = args.out or ROOT / "evidence" / "near-real-data" / f"model-run-{mode}"
    out.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="nr-run-"))
    previous_tripwire = os.environ.get("LLM_TRIPWIRE_FILE")
    tripwire_path = _tripwire_file(args.sample, scratch)
    os.environ["LLM_TRIPWIRE_FILE"] = str(tripwire_path)
    try:
        return _run(args, data, claims, out, tripwire_path)
    finally:
        if previous_tripwire is None:
            os.environ.pop("LLM_TRIPWIRE_FILE", None)
        else:
            os.environ["LLM_TRIPWIRE_FILE"] = previous_tripwire
        tripwire_path.unlink(missing_ok=True)


def _run(
    args: argparse.Namespace,
    data: dict[str, Any],
    claims: list[dict[str, Any]],
    out: Path,
    tripwire_path: Path,
) -> int:
    mode = "fake" if args.fake else "real"

    from app.llm.gateway import MODEL, default_transport, quiet_sdk_loggers

    if not args.fake and not os.environ.get("OPENAI_API_KEY", "").strip():
        sys.stderr.write(
            "no OPENAI_API_KEY: run with --fake, or with the owner's key (uv run --env-file .env)\n"
        )
        return 2
    quiet_sdk_loggers()
    for handler in logging.getLogger("app").handlers:
        if isinstance(handler, logging.StreamHandler):
            handler.setLevel(logging.WARNING)
    blocks, restore_check = _count_blocks()
    cap = CallCap(args.max_calls)
    transport = Transport(EmptyModel() if args.fake else default_transport(), cap)
    refs = DocRefs()
    usage, events = UsageCounter(), Events()
    root = logging.getLogger()
    root_level = root.level
    root.setLevel(logging.INFO)
    root.addHandler(usage)
    root.addHandler(events)
    started = time.monotonic()
    outcomes: dict[str, Outcome] = {}
    errors: Counter[str] = Counter()

    def one(claim: dict[str, Any]) -> None:
        try:
            outcomes[claim["ref"]] = run_claim(claim, args.sample, transport, refs)
        except Exception as exc:  # noqa: BLE001 - counted by class, never its text
            errors[type(exc).__name__] += 1

    try:
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            list(pool.map(one, claims))
    finally:
        root.removeHandler(usage)
        root.removeHandler(events)
        root.setLevel(root_level)
        restore_check()
    elapsed = time.monotonic() - started

    from app.llm.tripwire import Tripwire
    from app.privacy.tokens import Tokenizer

    cases, keys = gate_cases(data)
    tokenizer = Tokenizer(eval_run.EVAL_PEPPER, eval_run.EVAL_VAULT_KEY)
    run = RunOutput(
        claims={ref: o.run for ref, o in outcomes.items()},
        exchanges=list(transport.exchanges),
        responses=[],
        logs=[],
        missing_recordings=0,
        expected_token=lambda key: tokenizer.token_for(keys[key][0], keys[key][1]),
    )
    scores = eval_gate.score(cases, run)
    # The same view as the gateway's tripwire, over what was actually sent and returned.
    wire = Tripwire.from_file(tripwire_path)
    sent_hits = Counter(
        cls for ex in transport.exchanges for cls in wire.classes_in(ex.prompt + (ex.reply or ""))
    )
    held = Counter()
    for o in outcomes.values():
        if o.run.extraction_status != "completed":
            held[f"extraction:{o.run.extraction_status}:{o.run.extraction_reason}"] += 1
        if o.run.coverage_status != "completed":
            held[f"coverage:{o.run.coverage_status}:{o.run.coverage_reason}"] += 1
    intake = Counter()
    for ref, o in outcomes.items():
        levels = {
            d["ref"]: d["level"] for d in next(c for c in claims if c["ref"] == ref)["documents"]
        }
        for doc_ref, status in o.documents.items():
            level = "digital" if levels.get(doc_ref) is None else f"L{levels[doc_ref]}"
            intake[
                f"{level}:text_kept={status.get('text_kept')}:ocr={status.get('ocr_status')}"
            ] += 1
    summary = {
        "statement": "Synthetic data made realistic, not production data.",
        "mode": mode,
        "model": MODEL,
        "date": datetime.now(UTC).strftime("%Y-%m-%d"),
        "commit": _commit(),
        "sample": data["version"],
        "claims": len(claims),
        "claims_run": len(outcomes),
        "errors_by_class": dict(errors),
        "elapsed_seconds": round(elapsed, 1),
        "max_calls": args.max_calls,
        "transport_calls": cap.calls,
        "capped_calls": cap.refused,
        "calls_by_purpose": dict(transport.calls_by_purpose),
        "prompt_chars_by_purpose": dict(transport.prompt_chars),
        "usage": usage.summary(),
        "planted_values_in_sent_prompts_or_replies": dict(sent_hits),
        "metrics": {
            "extraction": _ratio(scores.extraction),
            "extraction_review_share": _ratio(scores.extraction_review),
            "coverage_agreement": _ratio(scores.coverage),
            "coverage_confusion": {
                f"{a}->{b}": n for (a, b), n in sorted(scores.coverage_confusion.items())
            },
            "citation": _ratio(scores.citation),
            "citation_abstained": scores.citation_abstained,
            "citation_cases": scores.citation_cases,
            "rejections": scores.rejections,
            "rejection_checks": scores.rejection_checks,
            "held_runs": scores.held_runs,
            "hold_rate_extraction": round(
                sum(o.run.extraction_status == "held" for o in outcomes.values())
                / max(1, len(outcomes)),
                4,
            ),
            "hold_rate_coverage": round(
                sum(o.run.coverage_status == "held" for o in outcomes.values())
                / max(1, len(outcomes)),
                4,
            ),
            **breakdown(cases, run, data),
        },
        "held": dict(sorted(held.items())),
        "prompt_blocks_by_check": dict(sorted(blocks.items())),
        "held_events": dict(sorted(events.held.items())),
        "intake_documents": dict(sorted(intake.items())),
    }
    per_claim = {
        ref: {
            "extraction": [o.run.extraction_status, o.run.extraction_reason],
            "coverage": [o.run.coverage_status, o.run.coverage_reason],
            "claim_status": o.run.claim_status,
            "documents": o.documents,
            "facts_by_document": {
                d: sorted({f.get("field") for f in fs}) for d, fs in o.run.facts.items()
            },
            "conditions": {
                code: {
                    "result": r.get("result"),
                    "clause": r.get("clause"),
                    "evidence": r.get("evidence"),
                }
                for code, r in o.run.results.items()
            },
        }
        for ref, o in sorted(outcomes.items())
    }
    (out / "summary.json").write_text(json.dumps(summary, indent=1) + "\n", "utf-8")
    (out / "claims.json").write_text(json.dumps(per_claim, indent=1) + "\n", "utf-8")
    m = summary["metrics"]
    sys.stdout.write(
        f"{mode}: {len(outcomes)}/{len(claims)} claims in {elapsed:.0f}s, {cap.calls} calls "
        f"({cap.refused} capped), "
        f"cost Rs {summary['usage']['cost_inr_estimate']}\n"
        f"extraction {m['extraction']}, coverage {m['coverage_agreement']}, citation "
        f"{m['citation']}, "
        f"held runs {m['held_runs']}, planted values sent {sum(sent_hits.values())}\n"
        f"written to {out.relative_to(ROOT) if out.is_relative_to(ROOT) else out}\n"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
