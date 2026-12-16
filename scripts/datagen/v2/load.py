"""Run the v2 set through the application offline: `python -m scripts.datagen.v2.load`.

The real app (create_app) on a fresh SQLite database in its own folder, called through
its HTTP API in process, as scripts/demo/seed.py does. The model transport is the load
test's stand-in with no delay and the embedder is the tests' stand-in, so nothing leaves
the machine. Steps, in the order a claims office would see them:

1. users, the ten wordings, the v2 market rates and every policy schedule;
2. each claim in reporting order: form, photos, garage estimate, documents, emails;
3. the payee-change claims: a payout proposed and approved, then the account changed;
4. the fraud check on every claim.

Afterwards it counts what the database holds, scans the run's log and the database file
for the generated personal values, and writes results.json and signals.jsonl. Prints only
counts, codes and claim ids.
"""

from __future__ import annotations

import argparse
import itertools
import json
import logging
import os
import re
import sys
import time
from collections import Counter
from decimal import Decimal
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet

from scripts.datagen.common import ROOT

DEFAULT_DATA = ROOT / "data" / "synthetic_v2"
DEFAULT_RUN = ROOT / "data" / "volume_v2"
USERS = {
    "intake_agent": "intake_agent",
    "adjuster_a": "adjuster",
    "adjuster_b": "adjuster",
    "senior_b": "senior_adjuster",
    "claims_manager": "claims_manager",
}
WORDINGS = ROOT / "tests" / "fixtures" / "synthetic"
_keys = itertools.count(1)


class LoadError(RuntimeError):
    """A step got an unexpected status. Names the step and the status, never a body."""


def _environment(run: Path) -> None:
    """Fresh keys and database for this run only; never the demo's or the shell's."""
    run.mkdir(parents=True, exist_ok=True)
    (run / "volume.db").unlink(missing_ok=True)
    os.environ["DATABASE_URL"] = f"sqlite:///{run / 'volume.db'}"
    os.environ["TOKEN_PEPPER"] = Fernet.generate_key().decode()
    os.environ["VAULT_KEY"] = Fernet.generate_key().decode()
    os.environ["DOCUMENT_KEY"] = Fernet.generate_key().decode()


class Api:
    def __init__(self, http: Any, tokens: dict[str, str]) -> None:
        self.http = http
        self.tokens = tokens
        self.statuses: Counter[str] = Counter()

    def call(
        self,
        user: str,
        method: str,
        path: str,
        step: str,
        body: Any = None,
        keyed: bool = False,
        ok: tuple[int, ...] = (200, 201),
    ) -> Any:
        headers = {"Authorization": f"Bearer {self.tokens[user]}"}
        if keyed:
            headers["Idempotency-Key"] = f"v2-load-{next(_keys)}"
        response = self.http.request(method, path, json=body, headers=headers)
        self.statuses[f"{step}:{response.status_code}"] += 1
        if response.status_code not in ok:
            raise LoadError(f"{step} -> {response.status_code}")
        return response.json()

    def upload(
        self, claim_id: str, kind: str, name: str, data: bytes, mime: str, document_kind: str | None
    ) -> int:
        form = {"kind": kind, "claim_id": claim_id}
        if document_kind:
            form["document_kind"] = document_kind
        response = self.http.post(
            "/intake/documents",
            data=form,
            files={"file": (name, data, mime)},
            headers={
                "Authorization": f"Bearer {self.tokens['intake_agent']}",
                "Idempotency-Key": f"v2-load-{next(_keys)}",
            },
        )
        self.statuses[f"upload_{kind}:{response.status_code}"] += 1
        return int(response.status_code)


def _reference(api: Api, data: Path) -> int:
    for entry in json.loads((WORDINGS / "reference" / "wordings.json").read_text("utf-8")):
        wording = json.loads((WORDINGS / entry["file"]).read_text("utf-8"))
        api.call("claims_manager", "POST", "/policy-wordings", "wording", wording)
    rates = json.loads((data / "reference" / "market_rates.json").read_text("utf-8"))
    api.call(
        "claims_manager",
        "PUT",
        "/reference/repair-rates",
        "rates",
        {"version": "synthetic-v2-2026-12", "rates": {k: f"{v}.00" for k, v in rates.items()}},
    )
    count = 0
    for line in (data / "policies.jsonl").read_text("utf-8").splitlines():
        schedule = json.loads(line)
        schedule.pop("source")
        api.call("claims_manager", "PUT", "/policy-schedules", "schedule", schedule)
        count += 1
    return count


def _approver(amount: Decimal) -> str:
    if amount <= Decimal("200000"):
        return "adjuster_b"
    if amount <= Decimal("500000"):
        return "senior_b"
    return "claims_manager"


DOC_KIND = {"medical_bill": "medical_report"}


def _file_claim(api: Api, data: Path, record: dict[str, Any]) -> tuple[str, int]:
    """Returns (system claim id, HTTP status of the form: 201 new, 200 same incident)."""
    response = api.http.post(
        "/claims",
        json=record["form"],
        headers={
            "Authorization": f"Bearer {api.tokens['intake_agent']}",
            "Idempotency-Key": f"v2-load-{next(_keys)}",
        },
    )
    api.statuses[f"claim:{response.status_code}"] += 1
    if response.status_code not in (200, 201):
        raise LoadError(f"claim -> {response.status_code}")
    claim_id = str(response.json()["claim_id"])
    for photo in record["photos"]:
        path = data / photo["file"]
        api.upload(claim_id, "photo", path.name, path.read_bytes(), "image/jpeg", None)
    api.call(
        "intake_agent",
        "POST",
        f"/claims/{claim_id}/estimates",
        "estimate",
        record["estimate"],
        keyed=True,
    )
    for document in record["documents"]:
        path = data / document["file"]
        api.upload(
            claim_id,
            "document",
            path.name,
            path.read_bytes(),
            "application/pdf",
            DOC_KIND.get(document["kind"]),
        )
    for name in record["emails"]:
        path = data / name
        api.upload(claim_id, "email", path.name, path.read_bytes(), "message/rfc822", None)
    return claim_id, response.status_code


def _payee_change(api: Api, claim_id: str, record: dict[str, Any]) -> None:
    amount = Decimal(record["estimate"]["total"])
    proposed = api.call(
        "adjuster_a",
        "POST",
        f"/claims/{claim_id}/payments",
        "payment",
        {
            "amount": f"{amount:.2f}",
            "reason": "Garage estimate for the repairs",
            "policy_clause": "OD-2.1",
        },
        keyed=True,
    )
    api.call(
        _approver(amount),
        "POST",
        f"/payments/{proposed['payment_id']}/approve",
        "approve",
        {"note": "estimate checked"},
    )
    api.call(
        "adjuster_a", "POST", f"/claims/{claim_id}/payee", "payee_change", record["payee_change"]
    )


# --- the leak scan: generated personal values in the log and the database file ---

_PATTERNS = (
    rb"\+91 9\d{4} \d{5}",
    rb"[a-z]+\.[a-z]+\d\d@example\.in",
    rb"MA[0-9A-Z]{15}",
    rb"[A-Z]{2} [0-9][0-9A-Z]{1,2} [A-Z]{2} \d{4}",
    rb"\d{11,14}",
    rb"[A-Z]{4}0[A-Z0-9]{6}",
    rb"[A-Z]{5}\d{4}[A-Z]",
    rb"[A-Z]{2}\d{2}20\d{9}",
    rb"POL-MTR-\d{8}",
    rb"[A-Z][a-z]+ [A-Z][A-Za-z]+",
    rb"\d{1,3} [A-Z][A-Za-z ]+, [A-Za-z ]+, [A-Za-z ]+ \d{6}",
)


def leak_scan(paths: list[Path], known_file: Path) -> dict[str, int]:
    """How many generated personal values each file holds in clear (should be none)."""
    known = set(known_file.read_text("utf-8").splitlines())
    pattern = re.compile(b"|".join(b"(?:" + p + b")" for p in _PATTERNS))
    found: dict[str, int] = {}
    for path in paths:
        hits = 0
        if path.is_file():
            content = path.read_bytes()
            for match in pattern.finditer(content):
                if match.group(0).decode("utf-8", "replace") in known:
                    hits += 1
        found[path.name] = hits
    return found


def _counts(db: Any) -> dict[str, Any]:
    from sqlalchemy import func, select

    from app.fraud.models import FraudSignal
    from app.models import Claim, Document, DocumentWarning

    with db.session() as session:
        docs = dict(
            session.execute(
                select(Document.source_format, func.count()).group_by(Document.source_format)
            ).all()
        )
        signals = dict(
            session.execute(select(FraudSignal.code, func.count()).group_by(FraudSignal.code)).all()
        )
        return {
            "claims": session.scalar(select(func.count()).select_from(Claim)),
            "documents_by_format": {str(k.value): v for k, v in docs.items()},
            "photo_reuse_warnings": session.scalar(
                select(func.count()).select_from(DocumentWarning)
            ),
            "signals_by_code": {str(k.value): v for k, v in signals.items()},
        }


def _signals(db: Any) -> dict[str, list[str]]:
    from sqlalchemy import select

    from app.fraud.models import FraudCheck, FraudSignal

    with db.session() as session:
        latest = {
            claim: check
            for claim, check in session.execute(
                select(FraudCheck.claim_id, FraudCheck.check_id).order_by(FraudCheck.id)
            )
        }
        codes: dict[str, list[str]] = {claim: [] for claim in latest}
        for claim, check, code in session.execute(
            select(FraudSignal.claim_id, FraudSignal.check_id, FraudSignal.code)
        ):
            if latest.get(claim) == check:
                codes[claim].append(code.value)
    return codes


def run(data: Path, run_dir: Path, limit: int | None) -> dict[str, Any]:
    _environment(run_dir)
    from fastapi.testclient import TestClient

    from app import users
    from app.config import Settings
    from app.main import create_app
    from app.observability import JsonFormatter
    from loadtest.fake import FakeTransport
    from tests.support.llm import FakeEmbedder

    log_path = run_dir / "app.log"
    handler = logging.FileHandler(log_path, mode="w", encoding="utf-8")
    handler.setFormatter(JsonFormatter())
    app = create_app(Settings.from_env())
    logging.getLogger("app").addHandler(handler)
    app.state.llm_transport = FakeTransport(scale=0.0)
    app.state.embedder = FakeEmbedder()
    tokens = {name: users.create_user(app.state.db, name, role) for name, role in USERS.items()}
    records = [json.loads(x) for x in (data / "claims.jsonl").read_text("utf-8").splitlines()]
    if limit is not None:
        records = records[:limit]
    timings: dict[str, float] = {}
    landed: dict[str, str] = {}
    with TestClient(app, raise_server_exceptions=False) as http:
        api = Api(http, tokens)
        started = time.monotonic()
        schedules = _reference(api, data)
        timings["reference_s"] = round(time.monotonic() - started, 1)
        started = time.monotonic()
        for number, record in enumerate(records, start=1):
            claim_id, _status = _file_claim(api, data, record)
            if claim_id != record["claim_id"]:
                landed[record["claim_id"]] = claim_id
            if number % 1000 == 0:
                sys.stdout.write(f"[load] {number} claims filed\n")
                sys.stdout.flush()
        timings["intake_s"] = round(time.monotonic() - started, 1)
        started = time.monotonic()
        changed = 0
        for record in records:
            if record["payee_change"]:
                _payee_change(api, landed.get(record["claim_id"], record["claim_id"]), record)
                changed += 1
        timings["payee_changes_s"] = round(time.monotonic() - started, 1)
        started = time.monotonic()
        for record in records:
            claim_id = landed.get(record["claim_id"], record["claim_id"])
            api.call("adjuster_a", "POST", f"/claims/{claim_id}/fraud-check", "fraud_check")
        timings["fraud_checks_s"] = round(time.monotonic() - started, 1)
    handler.close()
    counts = _counts(app.state.db)
    signals = _signals(app.state.db)
    app.state.db.engine.dispose()
    (run_dir / "signals.jsonl").write_text(
        "".join(json.dumps({"claim_id": k, "codes": v}) + "\n" for k, v in sorted(signals.items())),
        "utf-8",
    )
    result = {
        "records_sent": len(records),
        "policy_schedules": schedules,
        "payee_changes": changed,
        "landed_on_existing_claim": len(landed),
        "database": counts,
        "http_statuses": dict(sorted(api.statuses.items())),
        "timings": timings,
        "leak_scan_hits": leak_scan(
            [log_path, run_dir / "volume.db"], data / "labels" / "known_values.txt"
        ),
        # The same scan over the generated claims file, which holds every value in clear:
        # shows the scan finds what it looks for.
        "leak_scan_positive_control": leak_scan(
            [data / "claims.jsonl"], data / "labels" / "known_values.txt"
        ),
        "model": "loadtest.fake.FakeTransport(scale=0), tests.support.llm.FakeEmbedder",
    }
    (run_dir / "results.json").write_text(json.dumps(result, indent=1) + "\n", "utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Load the v2 set into the app offline.")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--run", type=Path, default=DEFAULT_RUN)
    parser.add_argument("--limit", type=int, default=None, help="first N claims only")
    args = parser.parse_args(argv)
    result = run(args.data, args.run, args.limit)
    sys.stdout.write(json.dumps(result, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
