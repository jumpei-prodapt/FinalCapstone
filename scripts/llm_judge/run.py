"""Copilot answer quality, scored by the judge (ADR-133).

    uv run python -m scripts.llm_judge                       # stand-in model, no key, no cost
    uv run --env-file .env python -m scripts.llm_judge --live --max-inr 150
    uv run --env-file .env python -m scripts.llm_judge --live --source near-real --max-inr 300

1. Calibration: the judge scores the items of calibration.json (labelled by the agent from
   the rubric; 10 checked by the owner, whose labels replaced the agent's on the 2 of 36
   that differed, ADR-133); agreement with the labels (accuracy,
   Cohen's kappa, 95% intervals, per-class counts) is reported per metric, with the items
   the gateway held counted, never dropped.
2. Each claim of the source goes into its own SQLite database the way the eval gate's do
   (harness/eval_run.py): wording, schedule record, POST /claims, each document through
   POST /intake/documents, then POST /claims/{id}/extraction, which indexes the pages the
   copilot's document_search reads (as in the workbench). No coverage run.
3. The template questions of questions.py go to POST /claims/{id}/copilot as the adjuster.
   The copilot runs on the application's model (gpt-6-luna, ADR-010).
4. Each completed answer is judged through the gateway (purpose `judge`) on --judge-model,
   gpt-6.1-terra by default for this offline evaluation (ADR-133): relevance and abstention
   from the question and answer; grounding from the answer and the tokenised text of the
   pages and clauses it cites, read from the store.

Red line 1: the judge gets only what the gateway checks: the copilot's answer, our template
question, and page and clause text as stored after intake's tokenisation. Tokenisation and
the gateway's check are both detection-based (recognisers, name list, tripwire): a value
neither detects would reach the judge as it reaches the copilot (recall measured in E25,
PR #66). The results file holds ids, codes, booleans and numbers, never a text. The
near-real tripwire list is written to a temporary folder, never under evidence/.

Sources: `eval` is eval/cases.json (read-only). `near-real` is the sample of
`python -m scripts.datagen.nearreal` (data/near_real/, PR #66, ADR-135); its sensitive
values are loaded as the gateway's tripwire, as scripts/eval_near_real.py does.

Spending stop (live): budget.CappedTransport refuses any call past --max-calls, or when the
measured spend (llm.usage) plus the reservations of calls in flight would pass --max-inr;
refused calls are held answers, counted as capped. Not a hard cap: no output limit is sent
to the API (budget.py says by how much a run can overshoot).
"""

from __future__ import annotations

import argparse
import itertools
import json
import logging
import os
import sys
import tempfile
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from sqlalchemy import select

from harness import eval_run
from scripts.llm_judge import questions as qs
from scripts.llm_judge.budget import CappedTransport, Usage
from scripts.llm_judge.metrics import AnswerScore, agreement, summarise
from scripts.llm_judge.rubric import (
    RUBRIC_VERSION,
    Source,
    judge_grounding,
    judge_relevance,
)
from scripts.llm_judge.standin import StandInModel

ROOT = Path(__file__).resolve().parents[2]
CALIBRATION_FILE = Path(__file__).resolve().parent / "calibration.json"
NEAR_REAL_SAMPLE = ROOT / "data" / "near_real"
DEFAULT_JUDGE_MODEL = "gpt-6.1-terra"  # offline evaluation (owner, 2026-12-16, ADR-133)
# The judge models ADR-133 names: terra for offline evaluation, luna for always-on use.
JUDGE_MODELS = ("gpt-6.1-terra", "gpt-6-luna")
DEFAULT_MAX_CALLS = 2_000
DEFAULT_MAX_INR = Decimal("150")
ABSTAIN_CONDITION = "accidental_external_damage"


# --- the judge gateway ---


def judge_gateway(state: Any, model: str) -> Any:
    """A gateway on the same state (transport, tripwire, tracer) with the judge's model."""
    from app.llm.gateway import LLMGateway
    from app.llm.tripwire import Tripwire

    return LLMGateway(state, Tripwire.from_environment(), model=model)


# --- calibration ---


def calibrate(gateway: Any, path: Path = CALIBRATION_FILE) -> dict[str, Any]:
    """The judge on the calibration items; agreement per metric. An item the gateway holds
    is counted as held for every metric it is labelled on, never silently dropped."""
    from app.llm.gateway import LLMHeld

    items = json.loads(path.read_text("utf-8"))["items"]
    names = ("abstained", "relevant", "faithful", "citation_support")
    pairs: dict[str, list[tuple[bool, bool]]] = {name: [] for name in names}
    labelled = dict.fromkeys(names, 0)
    rows: list[dict[str, Any]] = []
    held_items = 0
    for item in items:
        labels = item["labels"]
        labelled["abstained"] += 1
        labelled["relevant"] += 1
        labelled["faithful"] += labels["faithful"] is not None
        labelled["citation_support"] += len(labels["citation_support"])
        sources = [Source(s["label"], s["kind"], s["text"]) for s in item["sources"]]
        row: dict[str, Any] = {"id": item["id"]}
        try:
            rel = judge_relevance(gateway, item["question"], item["answer"])
            row.update(abstained=rel.abstained, relevancy=rel.relevancy)
            pairs["abstained"].append((rel.abstained, labels["abstained"]))
            pairs["relevant"].append((rel.relevancy >= 4, labels["relevant"]))
            if sources:
                ground = judge_grounding(gateway, item["answer"], sources)
                faithful = ground.statements > 0 and ground.supported == ground.statements
                row.update(statements=ground.statements, supported=ground.supported)
                if labels["faithful"] is not None:
                    pairs["faithful"].append((faithful, labels["faithful"]))
                for label, flag in labels["citation_support"].items():
                    pairs["citation_support"].append((ground.sources.get(label, False), flag))
            elif labels["faithful"] is not None:
                # Statements with nothing cited: unsupported by construction, no call.
                pairs["faithful"].append((False, labels["faithful"]))
        except LLMHeld as error:
            held_items += 1
            row["held"] = error.reason
        rows.append(row)
    agreement_by: dict[str, Any] = {}
    for name in names:
        judged = len(pairs[name])
        agreement_by[name] = {
            "labelled": labelled[name],
            "held": labelled[name] - judged,
            "judged": judged,
            **agreement(pairs[name]),
        }
    return {
        "items": len(items),
        "held_items": held_items,
        "labels": (
            "agent-labelled from the rubric; 10 checked by the owner (34 of 36 agreed;"
            " the owner's labels adopted on the 2 that differed) (ADR-133)"
        ),
        "agreement": agreement_by,
        "rows": rows,
    }


# --- one claim ---


@dataclass
class LoadedClaim:
    ref: str
    doc_refs: dict[str, str]  # document_id -> document ref/kind
    clause: str | None


def _kind(doc: dict[str, Any]) -> str:
    """The document's kind as the question templates name it."""
    name = str(doc.get("kind") or doc.get("ref") or "")
    if "police" in name or name == "fir":
        return "police_report"
    if "survey" in name:
        return "surveyor_report"
    if "estimate" in name:  # near-real: repair_estimate
        return "estimate"
    return name


def ask_and_judge(
    client: Any,
    tokens: dict[str, str],
    state: Any,
    judge: Any,
    loaded: LoadedClaim,
) -> list[AnswerScore]:
    from app.llm.gateway import LLMHeld

    keys = itertools.count(1)
    scores: list[AnswerScore] = []
    kinds = set(loaded.doc_refs.values())
    for question in qs.for_claim(kinds, loaded.clause):
        response = client.post(
            f"/claims/{loaded.ref}/copilot",
            json={"question": question.text},
            headers={
                "Authorization": f"Bearer {tokens['adjuster']}",
                "Idempotency-Key": f"judge-{loaded.ref}-{next(keys)}",
            },
        )
        body = response.json() if response.status_code in (200, 202) else {}
        score = AnswerScore(
            claim=loaded.ref,
            template=question.template,
            expect=question.expect,
            status=str(body.get("status") or f"http_{response.status_code}"),
            held_reason=body.get("reason"),
        )
        scores.append(score)
        if score.status != "completed":
            score.status = "held"
            score.held_reason = score.held_reason or f"http_{response.status_code}"
            continue
        answer = str(body.get("answer") or "")
        citations = list(body.get("citations") or [])
        score.citations = len(citations)
        if question.expect == "answer":
            score.cites_expected = _cites_expected(citations, question, loaded.doc_refs)
        try:
            rel = judge_relevance(judge, question.text, answer)
            score.abstained, score.relevancy = rel.abstained, rel.relevancy
            sources, unresolved = _sources(state, loaded.ref, citations)
            # A citation whose page or clause cannot be read supports nothing.
            score.unresolved_citations = unresolved
            score.citation_support = [False] * unresolved
            if sources:
                ground = judge_grounding(judge, answer, sources)
                score.statements, score.supported = ground.statements, ground.supported
                score.citation_support = [ground.sources[s.label] for s in sources] + [
                    False
                ] * unresolved
            elif not rel.abstained:
                # It answers with nothing readable cited: no statement can be grounded.
                score.statements, score.supported = 1, 0
        except LLMHeld as error:
            score.status, score.held_reason = "judge_held", error.reason
    return scores


def _cites_expected(
    citations: list[dict[str, Any]], question: qs.Question, doc_refs: dict[str, str]
) -> bool:
    for citation in citations:
        if question.clause and citation.get("clause_code") == question.clause:
            return True
        if doc_refs.get(str(citation.get("document_id"))) in question.documents:
            return True
    return False


def _sources(
    state: Any, claim_ref: str, citations: list[dict[str, Any]]
) -> tuple[list[Source], int]:
    """The cited pages and clauses as stored (tokenised), labelled S1, S2, ..., and how
    many citations could not be read (a page or clause not found, or a page with no text);
    the caller counts those as unsupported, never skips them."""
    from app.claim_wording import wording_for
    from app.claims import get_claim
    from app.models import DocumentPage
    from app.wordings import clauses_by_code

    found: list[Source] = []
    unresolved = 0
    with state.db.session() as session:
        claim = get_claim(session, claim_ref)
        wording, _ = wording_for(session, claim)
        clauses = clauses_by_code(session, wording.id) if wording is not None else {}
        for citation in citations:
            label = f"S{len(found) + 1}"
            if "clause_code" in citation:
                clause = clauses.get(str(citation["clause_code"]))
                if clause is not None:
                    found.append(
                        Source(
                            label, "clause", f"{clause.clause_code} {clause.title}. {clause.text}"
                        )
                    )
                else:
                    unresolved += 1
                continue
            text = session.scalars(
                select(DocumentPage.text_tokenised).where(
                    DocumentPage.document_id == citation.get("document_id"),
                    DocumentPage.page_no == citation.get("page"),
                )
            ).first()
            if text:
                found.append(Source(label, "page", text))
            else:
                unresolved += 1
    return found, unresolved


# --- claim sources ---


def _app(tmp: str, transport: Any) -> tuple[Any, dict[str, str], Any]:
    from fastapi.testclient import TestClient

    from app import users
    from app.config import Settings
    from app.main import create_app

    settings = Settings(
        database_url=f"sqlite:///{Path(tmp) / 'judge.db'}",
        token_pepper=eval_run.EVAL_PEPPER,
        vault_key=eval_run.EVAL_VAULT_KEY,
        document_key=eval_run.EVAL_DOCUMENT_KEY,
    )
    app = create_app(settings)
    app.state.llm_transport = transport
    app.state.embedder = eval_run.StandInEmbedder()
    tokens = {
        name: users.create_user(app.state.db, name, role) for name, role in eval_run.STAFF.items()
    }
    return app, tokens, TestClient(app, raise_server_exceptions=False)


def _caller(client: Any, tokens: dict[str, str], ref: str) -> Callable[..., Any]:
    keys = itertools.count(1)

    def call(user: str, method: str, path: str, **kwargs: Any) -> Any:
        headers = {"Authorization": f"Bearer {tokens[user]}"}
        if method in ("POST", "PUT"):
            headers["Idempotency-Key"] = f"judge-load-{ref}-{next(keys)}"
        return client.request(method, path, headers=headers, **kwargs)

    return call


def _clause_of(cases: list[dict[str, Any]], ref: str) -> str | None:
    for case in cases:
        if (
            case.get("task") == "citation"
            and case.get("claim") == ref
            and case.get("condition") == ABSTAIN_CONDITION
        ):
            return str(case["clause"])
    return None


def load_eval_claim(
    call: Callable[..., Any], data: dict[str, Any], claim: dict[str, Any]
) -> LoadedClaim:
    canaries = eval_run.canary_values()
    for wording in eval_run.wordings(data, claim):
        if call("manager", "POST", "/policy-wordings", json=wording).status_code != 201:
            raise RuntimeError("wording_not_loaded")
    if claim.get("schedule_record"):
        record = dict(claim["schedule_record"])
        record["policy_number"] = eval_run.fill(record["policy_number"], canaries)
        call("manager", "PUT", "/policy-schedules", json=record)
    ref = claim["ref"]
    if (
        call("intake", "POST", "/claims", json=eval_run.claim_form(claim, canaries)).status_code
        != 201
    ):
        raise RuntimeError("claim_not_loaded")
    doc_refs: dict[str, str] = {}
    for doc in claim["documents"]:
        kind, name, content, content_type = eval_run.document_file(doc, canaries)
        response = call(
            "intake",
            "POST",
            "/intake/documents",
            data={"kind": kind, "claim_id": ref},
            files={"file": (name, content, content_type)},
        )
        if response.status_code == 201:
            doc_refs[str(response.json()["document_id"])] = _kind(doc)
    return LoadedClaim(ref, doc_refs, _clause_of(data["cases"], ref))


def load_near_real_claim(
    call: Callable[..., Any], data: dict[str, Any], claim: dict[str, Any], sample: Path
) -> LoadedClaim:
    """As scripts/eval_near_real.py loads a claim (PR #66), without extraction or coverage."""
    arm = claim["wording_arm"]
    wording = json.loads((sample / "wordings" / f"motor_pkg_2026_1_{arm}.json").read_text("utf-8"))
    if call("manager", "POST", "/policy-wordings", json=wording).status_code != 201:
        raise RuntimeError("wording_not_loaded")
    call("manager", "PUT", "/policy-schedules", json=claim["schedule_record"])
    ident, ref = claim["identity"], claim["ref"]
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
    if call("intake", "POST", "/claims", json=form).status_code != 201:
        raise RuntimeError("claim_not_loaded")
    doc_refs: dict[str, str] = {}
    for doc in claim["documents"]:
        path = sample / doc["file"]
        is_email = doc["kind"] == "email"
        response = call(
            "intake",
            "POST",
            "/intake/documents",
            data={"kind": "email" if is_email else "document", "claim_id": ref},
            files={
                "file": (
                    path.name,
                    path.read_bytes(),
                    "message/rfc822" if is_email else "application/pdf",
                )
            },
        )
        if response.status_code == 201:
            doc_refs[str(response.json()["document_id"])] = _kind(doc)
    return LoadedClaim(ref, doc_refs, _clause_of(data["cases"], ref))


def run_claim(
    claim: dict[str, Any],
    data: dict[str, Any],
    transport: Any,
    judge_model: str,
    sample: Path | None,
) -> list[AnswerScore]:
    with tempfile.TemporaryDirectory() as tmp:
        app, tokens, client = _app(tmp, transport)
        try:
            call = _caller(client, tokens, claim["ref"])
            try:
                loaded = (
                    load_near_real_claim(call, data, claim, sample)
                    if sample
                    else load_eval_claim(call, data, claim)
                )
            except RuntimeError as error:
                return [AnswerScore(claim["ref"], "load", "answer", "held", str(error))]
            # Extraction indexes the pages the copilot's document_search reads, as in the
            # workbench flow, where extraction runs before anyone asks the copilot.
            extraction = call("adjuster", "POST", f"/claims/{loaded.ref}/extraction")
            status = (
                (extraction.json() or {}).get("status")
                if extraction.status_code in (200, 202)
                else f"http_{extraction.status_code}"
            )
            judge = judge_gateway(app.state, judge_model)
            scores = ask_and_judge(client, tokens, app.state, judge, loaded)
            for score in scores:
                score.extraction = str(status)
            return scores
        finally:
            app.state.db.engine.dispose()


# --- the run ---


def _quiet() -> None:
    for name in ("app", "httpx"):
        for handler in logging.getLogger(name).handlers:
            if isinstance(handler, logging.StreamHandler):
                handler.setLevel(logging.WARNING)


def _source(args: argparse.Namespace, scratch: Path) -> tuple[dict[str, Any], Path | None]:
    """The claims to run. For near-real, the sample's sensitive values and the canaries are
    written as the gateway's tripwire list to `scratch`, a temporary folder deleted after the
    run: never to --out, which defaults to evidence/ in a public repository."""
    if args.source == "eval":
        from harness.eval_gate import load_data

        return load_data(), None
    sample = Path(args.sample)
    if not (sample / "cases.json").is_file():
        raise SystemExit(f"no near-real sample at {sample}: run python -m scripts.datagen.nearreal")
    # The sample's own values (and the canaries) become the gateway's tripwire (ADR-038).
    planted = json.loads((sample / "tripwire.json").read_text("utf-8"))["canaries"]
    repo = json.loads((ROOT / "eval" / "canaries.json").read_text("utf-8"))["canaries"]
    merged = planted + [{"data_class": c["data_class"], "value": c["value"]} for c in repo]
    tripwire = scratch / "tripwire.json"
    tripwire.write_text(json.dumps({"canaries": merged}, ensure_ascii=False), "utf-8")
    os.environ["LLM_TRIPWIRE_FILE"] = str(tripwire)
    return json.loads((sample / "cases.json").read_text("utf-8")), sample


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.llm_judge",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--live", action="store_true", help="real model (needs OPENAI_API_KEY)")
    parser.add_argument("--source", choices=("eval", "near-real"), default="eval")
    parser.add_argument("--sample", default=str(NEAR_REAL_SAMPLE))
    parser.add_argument("--judge-model", choices=JUDGE_MODELS, default=DEFAULT_JUDGE_MODEL)
    parser.add_argument("--max-claims", type=int, default=0, help="0 = every claim")
    parser.add_argument("--max-calls", type=int, default=DEFAULT_MAX_CALLS)
    parser.add_argument("--max-inr", type=Decimal, default=DEFAULT_MAX_INR)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--skip-calibration", action="store_true")
    parser.add_argument("--out", default="")
    args = parser.parse_args(argv)
    mode = "live" if args.live else "standin"
    args.out = args.out or str(ROOT / "evidence" / "llm-judge" / f"{args.source}-{mode}")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    if args.live:
        if not os.environ.get("OPENAI_API_KEY", "").strip():
            raise SystemExit("--live needs OPENAI_API_KEY (uv run --env-file .env ...)")
        from app.llm.gateway import default_transport

        inner: Any = default_transport()
    else:
        inner = StandInModel()
    usage = Usage()
    transport = CappedTransport(
        inner, usage, max_calls=args.max_calls, max_inr=args.max_inr, measured=args.live
    )

    scratch = tempfile.TemporaryDirectory()
    tripwire_before = os.environ.get("LLM_TRIPWIRE_FILE")
    logging.getLogger("app").addHandler(usage)
    started = datetime.now(UTC)
    try:
        data, sample = _source(args, Path(scratch.name))
        claims = data["claims"][: args.max_claims or None]
        calibration = None
        if not args.skip_calibration:
            with tempfile.TemporaryDirectory() as tmp:
                app, _, _ = _app(tmp, transport)
                _quiet()
                try:
                    calibration = calibrate(judge_gateway(app.state, args.judge_model))
                finally:
                    app.state.db.engine.dispose()
        _quiet()
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            per_claim = list(
                pool.map(lambda c: run_claim(c, data, transport, args.judge_model, sample), claims)
            )
    finally:
        logging.getLogger("app").removeHandler(usage)
        if tripwire_before is None:
            os.environ.pop("LLM_TRIPWIRE_FILE", None)
        else:
            os.environ["LLM_TRIPWIRE_FILE"] = tripwire_before
        scratch.cleanup()
    scores = [s for group in per_claim for s in group]
    summary = summarise(scores)
    answers = max(1, summary["completed"])
    result = {
        "_about": "Copilot answer quality judged by an LLM (ADR-133). Judge scores are "
        "estimates, not ground truth; read them with the calibration agreement.",
        "run": {
            "mode": mode,
            "source": args.source,
            "claims": len(claims),
            "copilot_model": "gpt-6-luna",
            "judge_model": args.judge_model,
            "rubric": RUBRIC_VERSION,
            "started": started.isoformat(timespec="seconds"),
            "finished": datetime.now(UTC).isoformat(timespec="seconds"),
        },
        "cap": {
            "max_calls": args.max_calls,
            "max_inr": str(args.max_inr),
            "calls": transport.calls,
            "capped_calls": transport.capped,
            "rule": "stop rule on measured spend plus reservations; not a hard cap",
            "spent_inr_at_end": str(transport.spent_inr().quantize(Decimal("0.01"))),
            "spent_basis": "measured llm.usage" if args.live else "stand-in estimate",
        },
        "usage": usage.summary(),
        "calibration": calibration,
        "metrics": summary,
        "answers": [s.row() for s in scores],
        "prompt_chars": _prompt_chars(inner),
    }
    result["usage"]["answers_judged"] = answers
    (out / "results.json").write_text(
        json.dumps(result, indent=1, ensure_ascii=False) + "\n", "utf-8"
    )
    sys.stdout.write(
        json.dumps(
            {
                "out": str(out / "results.json"),
                "metrics": {
                    k: summary[k]
                    for k in (
                        "answers",
                        "completed",
                        "faithfulness",
                        "answer_relevancy",
                        "citation_expected_source",
                        "citation_support",
                        "abstain_correctness",
                    )
                },
                "calibration": calibration and calibration["agreement"],
                "cost": result["usage"]["cost_inr"],
                "cap": result["cap"],
            },
            indent=1,
        )
        + "\n"
    )
    return 0


def _prompt_chars(inner: Any) -> dict[str, Any] | None:
    """Stand-in only: characters sent per purpose (measured), for the cost estimate."""
    calls = getattr(inner, "calls", None)
    if not calls:
        return None
    by: dict[str, list[int]] = {}
    for call in calls:
        by.setdefault(call["purpose"], []).append(sum(len(m["content"]) for m in call["messages"]))
    return {
        p: {"calls": len(v), "chars": sum(v), "mean_chars": round(sum(v) / len(v))}
        for p, v in sorted(by.items())
    }


if __name__ == "__main__":
    sys.exit(main())
