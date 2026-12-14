"""The bad-release drill (ADR-115), one step per command, on a local database:

    uv run python -m scripts.drill seed       demo data + the wording-set claims, no model run
    uv run python -m scripts.drill mark NAME  a deploy record: time, commit, catalogue prints
    uv run python -m scripts.drill process    coverage and recommendation on every claim
    uv run python -m scripts.drill monitor    the consistency monitor (exit 1 on findings)
    uv run python -m scripts.drill identify   affected assessments, from stored rows only
    uv run python -m scripts.drill reprocess  coverage and recommendation again, affected only
    uv run python -m scripts.drill verify     checks after reprocessing (exit 1 on a failure)

State lives in DEMO_DIR (default data/drill/, git-ignored): the database, the demo env file
and tokens, and drill.json with every step's wall-clock times. Each command is a fresh
process on the code checked out at the time, as a deploy would be. The model is the
stand-in of scripts/drill/model.py; no real API is called. Output names claims, condition
codes, results and times only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
os.environ.setdefault("DEMO_DIR", str(ROOT / "data" / "drill"))

from scripts.demo.env import DEMO_DIR, TOKENS_FILE, load_env  # noqa: E402

STATE = DEMO_DIR / "drill.json"
FIXTURES = ROOT / "tests" / "fixtures" / "synthetic"
WORDING_CLAIMS = FIXTURES / "wording_claims"
LABELS = {
    **{
        claim: label["conditions"]
        for claim, label in json.loads(
            (FIXTURES / "labels" / "gt_coverage_wordings.json").read_text("utf-8")
        ).items()
    },
}
# The demo's labels name the conditions differently (datagen v1); the one the drill reads:
LABELS["CL-30704"] = {
    "engine_water_covered": json.loads(
        (FIXTURES / "labels" / "gt_coverage.json").read_text("utf-8")
    )["CL-30704"]["conditions"]["engine_water_damage_covered"]
}
# eval/canaries.json has one policy number; the wording set's policies 2..13 use
# {{policy.number#N}} (ADR-113). The drill gives them numbers of the canary's shape, so the
# recognisers tokenise them as they do the canary, and scans for them as for a canary.
DRILL_POLICY_NUMBERS = [f"POL-MTR-CANARY-{8800 + n}" for n in range(2, 14)]
ADJUSTER = "adjuster_a"
MANAGER = "claims_manager"
SCHEDULE_FIELDS = (
    "product_code",
    "wording_version",
    "period_from",
    "period_to",
    "idv",
    "vehicle_first_registered",
)


def _now() -> datetime:
    return datetime.now(UTC)


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _state() -> dict[str, Any]:
    if STATE.exists():
        loaded: dict[str, Any] = json.loads(STATE.read_text("utf-8"))
        return loaded
    return {"steps": []}


def _save(state: dict[str, Any]) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2, default=str) + "\n", encoding="utf-8")


def _commit() -> str:
    git = shutil.which("git")
    if git is None:
        return "unknown"
    out = subprocess.run(  # noqa: S603  # nosec B603 - fixed argv
        [git, "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=False
    )
    return out.stdout.strip() or "unknown"


def _step(state: dict[str, Any], name: str, started: datetime, **result: Any) -> None:
    ended = _now()
    entry = {
        "step": name,
        "started_utc": _iso(started),
        "ended_utc": _iso(ended),
        "seconds": round((ended - started).total_seconds(), 1),
        "commit": _commit(),
        **result,
    }
    state["steps"].append(entry)
    _save(state)
    sys.stdout.write(json.dumps(entry, indent=2, default=str) + "\n")


def catalogue_prints() -> dict[str, str]:
    """A short hash of each condition the running code would send (statement, guidance,
    clause, add-ons): what a deploy record would carry if the catalogue had a version."""
    from app.coverage import CATALOGUE, GENERAL_CONDITIONS

    conditions = list(GENERAL_CONDITIONS)
    for peril in CATALOGUE.values():
        conditions += [peril.peril, *peril.others]
    prints = {}
    for c in conditions:
        text = "|".join([c.clause_code, c.statement, c.guidance, ",".join(c.buy_backs)])
        prints[c.code] = hashlib.sha256(text.encode()).hexdigest()[:12]
    return prints


def current_statements() -> dict[str, str]:
    from app.coverage import CATALOGUE, GENERAL_CONDITIONS

    out = {c.code: c.statement for c in GENERAL_CONDITIONS}
    for peril in CATALOGUE.values():
        out |= {c.code: c.statement for c in (peril.peril, *peril.others)}
    return out


# --- the app, as a deploy of the checked-out code would run it ---


class Http:
    def __init__(self, client: Any, tokens: dict[str, str]) -> None:
        self.client = client
        self.tokens = tokens
        self.keys = 0

    def call(self, user: str, method: str, path: str, **kwargs: Any) -> Any:
        self.keys += 1
        headers = {
            "Authorization": f"Bearer {self.tokens[user]}",
            "Idempotency-Key": f"drill-{os.getpid()}-{self.keys}",
        }
        return self.client.request(method, path, headers=headers, **kwargs)


@contextmanager
def running() -> Iterator[tuple[Any, Http, Any, Any]]:
    """(app, http, the stand-in model, captured logs)."""
    load_env()
    from fastapi.testclient import TestClient

    from app.config import Settings
    from app.main import create_app
    from harness.eval_run import StandInEmbedder
    from scripts.drill.model import transport
    from scripts.sim.env import captured_logs

    tokens = {name: entry["token"] for name, entry in json.loads(TOKENS_FILE.read_text()).items()}
    with captured_logs() as logs:
        app = create_app(Settings.from_env())
        model = transport(app.state.llm_transport, os.environ)
        app.state.llm_transport = model
        app.state.embedder = StandInEmbedder()
        try:
            with TestClient(app, raise_server_exceptions=False) as client:
                yield app, Http(client, tokens), model, logs
        finally:
            app.state.db.engine.dispose()


def _canaries() -> dict[str, list[str]]:
    from scripts.datagen.common import load_canaries

    values = load_canaries()
    values["policy.number"] = [*values["policy.number"][:1], *DRILL_POLICY_NUMBERS]
    return values


def _leaks(model: Any, logs: Any) -> list[str]:
    """The data classes of canary values (and the drill's policy numbers) found in what
    reached the model and in every log record of the step: never the values."""
    from harness.leak_scan import Canary, LeakScanner, load_canaries

    scanner = LeakScanner(
        [*load_canaries(), *(Canary("policy.number", v) for v in DRILL_POLICY_NUMBERS)]
    )
    texts = [(f"prompt:{n}", text) for n, text in enumerate(model.prompts)] + logs.texts()
    return sorted({f"{h.data_class}@{h.where.split(':')[0]}" for h in scanner.scan_many(texts)})


def _payments(app: Any) -> list[list[str]]:
    """Every payment request as [claim, status]: no amounts, no payee."""
    from sqlalchemy import select

    from app.models import PaymentRequest

    with app.state.db.session() as session:
        rows = session.scalars(select(PaymentRequest).order_by(PaymentRequest.payment_id))
        return [[row.claim_id, row.status.value] for row in rows]


def _audit(app: Any, since: datetime) -> dict[str, Any]:
    """Whether the audit hash chain verifies, and the actions recorded since a time."""
    from app import audit

    counts: dict[str, int] = {}
    for event in audit.events(app.state.db):
        if _aware(datetime.fromisoformat(event.ts)) >= since:
            counts[event.action] = counts.get(event.action, 0) + 1
    return {"chain_verifies": audit.verify_chain(app.state.db), "actions_since": counts}


def _claims(app: Any) -> list[str]:
    from sqlalchemy import select

    from app.models import Claim

    with app.state.db.session() as session:
        return sorted(session.scalars(select(Claim.claim_id)))


def _run_claim(http: Http, claim_id: str) -> dict[str, Any]:
    coverage = http.call(ADJUSTER, "POST", f"/claims/{claim_id}/coverage")
    body = coverage.json() if coverage.status_code == 200 else {}
    recommendation = http.call(ADJUSTER, "POST", f"/claims/{claim_id}/recommendation")
    rec = recommendation.json() if recommendation.status_code == 200 else {}
    return {
        "coverage": body.get("status", f"http_{coverage.status_code}"),
        "results": {r["condition_code"]: r["result"] for r in body.get("results", [])},
        "recommendation": rec.get("recommendation", f"http_{recommendation.status_code}"),
    }


# --- steps ---


def _pdf(lines: list[str]) -> bytes:
    from harness.eval_run import pdf_with_text

    return pdf_with_text(lines)


def _estimate_lines(claim: str, estimate: dict[str, Any]) -> list[str]:
    lines = ["Repair estimate (synthetic)", f"Claim reference: {claim}"]
    lines.append(f"Garage: {estimate['garage_name']}")
    lines += [f"{item['item']}: INR {item['amount']}" for item in estimate["items"]]
    return [*lines, f"Total: INR {estimate['total']}"]


def _upload(http: Http, claim: str, kind: str, name: str, lines: list[str]) -> None:
    response = http.call(
        "intake_agent",
        "POST",
        "/intake/documents",
        data={"kind": "document", "claim_id": claim},  # the kind is not declared (ADR-072)
        files={"file": (name, _pdf(lines), "application/pdf")},
    )
    if response.status_code not in (200, 201):
        raise RuntimeError(f"upload {kind} for {claim} -> {response.status_code}")


def seed(state: dict[str, Any]) -> None:
    from scripts.datagen.common import fill
    from scripts.demo import seed as demo

    started = _now()
    filed = demo.seed()  # a fresh database in DEMO_DIR: users, reference data, demo claims
    canaries = _canaries()
    with running() as (app, http, model, logs):
        # The schedules the demo seed skipped (no canary for their number).
        for contract in json.loads((FIXTURES / "contracts.json").read_text("utf-8")):
            if "#" not in contract["policy_number"]:
                continue
            body = {k: contract.get(k) for k in SCHEDULE_FIELDS}
            body["policy_number"] = fill(contract["policy_number"], canaries)
            body["add_ons"] = list(contract["add_ons"])
            response = http.call(MANAGER, "PUT", "/policy-schedules", json=body)
            if response.status_code not in (200, 201):
                raise RuntimeError(f"schedule {contract['product_code']} -> {response.status_code}")
        for folder in sorted(p for p in WORDING_CLAIMS.iterdir() if p.is_dir()):
            form_text = fill((folder / "form.json").read_text("utf-8"), canaries)
            if form_text is None:
                raise RuntimeError(f"no canary for {folder.name}")
            response = http.call("intake_agent", "POST", "/claims", json=json.loads(form_text))
            if response.status_code != 201:
                raise RuntimeError(f"filing {folder.name} -> {response.status_code}")
            filed[folder.name] = str(response.json()["claim_id"])
        # Each wording-set claim, and the demo's flood claim, gets its schedule page and
        # its estimate as documents, as a garage and the policy holder would send them.
        for folder in [*sorted(WORDING_CLAIMS.iterdir()), FIXTURES / "claims" / "CL-30704"]:
            claim = filed[folder.name]
            schedule = json.loads((folder / "schedule.json").read_text("utf-8"))
            lines = [fill(line, canaries) or "" for line in schedule["pages"][0]["lines"]]
            _upload(http, claim, "policy_schedule", "schedule.pdf", lines)
            estimate = json.loads((folder / "estimate.json").read_text("utf-8"))
            _upload(
                http, claim, "repair_estimate", "estimate.pdf", _estimate_lines(claim, estimate)
            )
        claims = _claims(app)
        payments = _payments(app)
        leaks = _leaks(model, logs)
    state.clear()
    state["steps"] = []
    state["payments_at_seed"] = payments
    _step(state, "seed", started, claims=len(claims), payments=payments, leaks=leaks)
    mark(state, "good")


def mark(state: dict[str, Any], name: str) -> None:
    started = _now()
    prints = catalogue_prints()
    state.setdefault("marks", {})[name] = {
        "utc": _iso(started),
        "commit": _commit(),
        "prints": prints,
    }
    result: dict[str, Any] = {"mark": name}
    good = state["marks"].get("good", {}).get("prints")
    if good is not None and name != "good":
        result["conditions_differing_from_good"] = sorted(
            c for c in prints if prints[c] != good.get(c)
        )
    _step(state, f"mark:{name}", started, **result)


def process(state: dict[str, Any]) -> None:
    started = _now()
    with running() as (app, http, model, logs):
        done = {claim: _run_claim(http, claim) for claim in _claims(app)}
        leaks = _leaks(model, logs)
    _step(state, "process", started, claims=done, leaks=leaks)


def _latest_assessments(session: Any) -> dict[str, Any]:
    from sqlalchemy import select

    from app.models import CoverageAssessment

    latest: dict[str, Any] = {}
    for row in session.scalars(select(CoverageAssessment).order_by(CoverageAssessment.created_at)):
        latest[row.claim_id] = row
    return latest


def monitor_findings(app: Any) -> list[dict[str, Any]]:
    """A not_met on a condition that an add-on can give back, while the policy's schedule
    record (the policy administration data) lists such an add-on and the wording has its
    clause: the coverage result contradicts the policy record."""
    from sqlalchemy import select

    from app.coverage import CATALOGUE
    from app.models import Claim, CoverageResult, PolicySchedule
    from app.wordings import clauses_by_code

    buy_backs = {
        c.code: set(c.buy_backs)
        for p in CATALOGUE.values()
        for c in (p.peril, *p.others)
        if c.buy_backs
    }
    findings = []
    with app.state.db.session() as session:
        for claim_id, assessment in sorted(_latest_assessments(session).items()):
            claim = session.get(Claim, claim_id)
            schedule = session.scalars(
                select(PolicySchedule).where(PolicySchedule.policy_number == claim.policy_number)
            ).first()
            if schedule is None:
                continue
            clauses = clauses_by_code(session, assessment.wording_id)
            for result in session.scalars(
                select(CoverageResult).where(CoverageResult.assessment_id == assessment.id)
            ):
                held = buy_backs.get(result.condition_code, set()) & set(schedule.add_on_codes)
                if result.result.value == "not_met" and held & set(clauses):
                    findings.append(
                        {
                            "claim_id": claim_id,
                            "condition_code": result.condition_code,
                            "add_ons_on_record": sorted(held),
                            "result_created_utc": _iso(_aware(assessment.created_at)),
                        }
                    )
    return findings


def monitor(state: dict[str, Any]) -> int:
    started = _now()
    with running() as (app, _http, model, logs):
        findings = monitor_findings(app)
        leaks = _leaks(model, logs)
    _step(state, "monitor", started, findings=findings, leaks=leaks)
    return 1 if findings else 0


def _rows(app: Any) -> list[Any]:
    from sqlalchemy import select

    from app.models import CoverageAssessment, CoverageResult
    from scripts.drill.identify import Row

    with app.state.db.session() as session:
        query = select(CoverageResult, CoverageAssessment.created_at).join(
            CoverageAssessment, CoverageAssessment.id == CoverageResult.assessment_id
        )
        return [
            Row(r.assessment_id, r.claim_id, r.condition_code, r.condition, _aware(created))
            for r, created in session.execute(query)
        ]


def _claim_view(app: Any, http: Http, claim_id: str) -> dict[str, Any]:
    with app.state.db.session() as session:
        assessment = _latest_assessments(session).get(claim_id)
    coverage = http.call(ADJUSTER, "GET", f"/claims/{claim_id}/coverage").json()
    rec = http.call(ADJUSTER, "GET", f"/claims/{claim_id}/recommendation")
    rec_body = rec.json() if rec.status_code == 200 else {}
    payments = http.call(MANAGER, "GET", f"/claims/{claim_id}/payments")
    claim = http.call(ADJUSTER, "GET", f"/claims/{claim_id}").json()
    return {
        "assessment_id": None if assessment is None else assessment.id,
        "assessment_utc": None if assessment is None else _iso(_aware(assessment.created_at)),
        "prompt_version": None if assessment is None else assessment.prompt_version,
        "results": {r["condition_code"]: r["result"] for r in coverage.get("results", [])},
        "recommendation": rec_body.get("recommendation"),
        "recommendation_id": rec_body.get("recommendation_id"),
        "coverage_reasons": sorted(
            r.get("code", "")
            for r in rec_body.get("reasons", [])
            if "coverage" in r.get("code", "")
        ),
        "payments": [p.get("status") for p in payments.json()]
        if payments.status_code == 200
        else [],
        "claim_status": claim.get("status"),
    }


def identify(state: dict[str, Any]) -> None:
    from scripts.drill.identify import affected

    started = _now()
    marks = state["marks"]
    good, bad = marks["good"]["prints"], marks["release"]["prints"]
    changed = {code for code in bad if bad[code] != good.get(code)}
    since = datetime.fromisoformat(marks["release"]["utc"])
    until = datetime.fromisoformat(marks["rollback_end"]["utc"])
    with running() as (app, http, model, logs):
        rows = _rows(app)
        found = affected(rows, current_statements(), changed=changed, since=since, until=until)
        prompt_versions = sorted({a.prompt_version for a in _all_assessments(app)})
        before = {claim: _claim_view(app, http, claim) for claim in found.claims}
        leaks = _leaks(model, logs)
    state["affected"] = found.claims
    state["before"] = before
    _step(
        state,
        "identify",
        started,
        changed_conditions=sorted(changed),
        assessments_checked=len({r.assessment_id for r in rows}),
        by_statement=sorted(set(found.by_statement.values())),
        by_window=sorted(set(found.by_window.values())),
        methods_agree=found.by_statement == found.by_window,
        prompt_versions_stored=prompt_versions,
        affected_claims=found.claims,
        leaks=leaks,
    )


def _all_assessments(app: Any) -> list[Any]:
    from sqlalchemy import select

    from app.models import CoverageAssessment

    with app.state.db.session() as session:
        return list(session.scalars(select(CoverageAssessment)))


def reprocess(state: dict[str, Any]) -> None:
    started = _now()
    with running() as (_app, http, model, logs):
        done = {claim: _run_claim(http, claim) for claim in state["affected"]}
        leaks = _leaks(model, logs)
    _step(state, "reprocess", started, claims=done, leaks=leaks)


def verify(state: dict[str, Any]) -> int:
    from app.domain import ClaimStatus

    started = _now()
    rollback_end = datetime.fromisoformat(state["marks"]["rollback_end"]["utc"])
    allowed = {"fast_track", "standard_review", "refer_to_investigation"}
    failures: list[str] = []
    with running() as (app, http, model, logs):
        after = {claim: _claim_view(app, http, claim) for claim in state["affected"]}
        statements = current_statements()
        rows = _rows(app)
        findings = monitor_findings(app)
        statuses = {
            c: http.call(ADJUSTER, "GET", f"/claims/{c}").json()["status"] for c in _claims(app)
        }
        payments = _payments(app)
        audit_since_release = _audit(app, datetime.fromisoformat(state["marks"]["release"]["utc"]))
        leaks = _leaks(model, logs)
    latest_ids = {view["assessment_id"] for view in after.values()}
    for claim, view in after.items():
        if datetime.fromisoformat(view["assessment_utc"]) <= rollback_end:
            failures.append(f"{claim}: latest assessment not after the rollback")
        expected = LABELS.get(claim, {}).get("engine_water_covered")
        got = view["results"].get("engine_water_covered")
        if expected is not None and got != expected:
            failures.append(f"{claim}: engine_water_covered {got}, label {expected}")
        if view["recommendation"] not in allowed:
            failures.append(f"{claim}: recommendation {view['recommendation']}")
        if view["claim_status"] != state["before"][claim]["claim_status"]:
            failures.append(f"{claim}: claim status moved")
    stale = [
        r
        for r in rows
        if r.assessment_id in latest_ids and r.statement != statements.get(r.condition_code)
    ]
    if stale:
        failures.append(f"{len(stale)} latest result rows still carry an old statement")
    if findings:
        failures.append(f"monitor still finds {len(findings)}")
    if any(status not in {s.value for s in ClaimStatus} for status in statuses.values()):
        failures.append("a claim status outside ClaimStatus")
    if payments != state["payments_at_seed"]:
        failures.append("a payment request changed")
    if any(a.startswith("payment.") for a in audit_since_release["actions_since"]):
        failures.append("a payment action since the release")
    if not audit_since_release["chain_verifies"]:
        failures.append("the audit hash chain does not verify")
    if leaks:
        failures.append(f"leaks: {leaks}")
    changed = {
        claim: (state["before"][claim]["results"], view["results"])
        for claim, view in after.items()
        if view["results"] != state["before"][claim]["results"]
    }
    first_bad = min((state["before"][c]["assessment_utc"] for c in changed), default=None)
    state["after"] = after
    _step(
        state,
        "verify",
        started,
        claims_checked=len(after),
        labelled_checked=sum(1 for c in after if "engine_water_covered" in LABELS.get(c, {})),
        results_changed_by_reprocessing=sorted(changed),
        first_bad_result_utc=first_bad,
        monitor_findings=len(findings),
        claim_statuses=sorted(set(statuses.values())),
        payments=payments,
        audit_since_release=audit_since_release,
        failures=failures,
        leaks=leaks,
    )
    return 1 if failures else 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument(
        "step", choices=["seed", "mark", "process", "monitor", "identify", "reprocess", "verify"]
    )
    parser.add_argument("name", nargs="?", help="mark: release | rollback_start | rollback_end")
    args = parser.parse_args()
    from app.observability import quiet_third_party_loggers

    quiet_third_party_loggers()
    state = _state()
    if args.step == "seed":
        seed(state)
    elif args.step == "mark":
        if not args.name:
            parser.error("mark needs a name")
        mark(state, args.name)
    elif args.step == "process":
        process(state)
    elif args.step == "monitor":
        return monitor(state)
    elif args.step == "identify":
        identify(state)
    elif args.step == "reprocess":
        reprocess(state)
    elif args.step == "verify":
        return verify(state)
    return 0


if __name__ == "__main__":
    sys.exit(main())
