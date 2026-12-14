"""Simulation 3: an intake surge against the synchronous design (no queue: W33, W42).

N claims are sent by C parallel clients as fast as they go. Each claim is a JSON claim
form (`POST /claims`); every second claim then gets the generator's scanned claim pack
(an image-only PDF of two pages, read by the real Tesseract inside the upload request).
Every tenth claim form is sent twice at the same moment with the same Idempotency-Key, as
a client does that retries after losing a response. A request that errors or times out on
the client is retried up to twice with the same key. Afterwards the set of claim ids sent
is compared with the set stored, and documents are counted per claim (duplicates, losses,
OCR outcomes).

The main run serves the app with uvicorn on 127.0.0.1 (one process, as the demo runs it,
on a fresh SQLite file unless SIM_DATABASE_URL names another database) and sends over
HTTP. The integration test runs the same code in process through Starlette's TestClient.

This is not the PDF's 1,000-claim load test (`make load`, another session's work): it is
sized for a laptop and asks only what a burst does to the synchronous intake.

Run: uv run python -m scripts.sim surge [--claims 200] [--concurrency 20]
"""

from __future__ import annotations

import os
import socket
import statistics
import tempfile
import threading
import time
from collections import Counter
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import httpx

from scripts.sim.env import captured_logs, fresh_app, leak_classes

CLIENT_TIMEOUT_SECONDS = 120.0
RETRIES = 2
FIRST_ID = 60000


def claim_id(n: int) -> str:
    return f"CL-{FIRST_ID + n}"


def form(n: int) -> dict[str, Any]:
    from tests.support.forms import cl_30418_form

    incident = date(2026, 1, 1) + timedelta(days=n % 330)
    # Same policy and plate on every claim (the canary identity): the incident date tells
    # the claims apart, so the content-duplicate rule (ADR-027) does not merge them.
    year_shift = n // 330
    incident = incident.replace(year=incident.year - year_shift)
    return cl_30418_form(
        claim_id=claim_id(n),
        incident_date=incident.isoformat(),
        reported_date=(incident + timedelta(days=1)).isoformat(),
    )


# The generator's scanned claim pack for CL-30418: an image-only PDF, two pages, 363 KB,
# read by OCR in about 0.7 s on the machine the evidence was taken on.
SCAN_FILE = (
    Path(__file__).resolve().parents[2] / "tests/fixtures/synthetic/claims/CL-30418/scan.pdf"
)


def scan() -> bytes:
    return SCAN_FILE.read_bytes()


class Sender:
    """Sends with retries on errors and timeouts, same key each time; records every try."""

    def __init__(self, client: Any, tokens: dict[str, str]) -> None:
        self.client = client
        self.tokens = tokens
        self.tries: list[dict[str, Any]] = []
        self.lock = threading.Lock()

    def _note(self, **entry: Any) -> None:
        with self.lock:
            self.tries.append(entry)

    def send(self, kind: str, key: str, call: Callable[[dict[str, str]], httpx.Response]) -> int:
        headers = {"Authorization": f"Bearer {self.tokens['intake']}", "Idempotency-Key": key}
        status = 0
        for attempt in range(RETRIES + 1):
            started = time.perf_counter()
            try:
                status = call(headers).status_code
                error = None
            except httpx.HTTPError as exc:
                status, error = 0, type(exc).__name__
            self._note(
                kind=kind,
                attempt=attempt,
                status=status,
                error=error,
                ms=(time.perf_counter() - started) * 1000,
            )
            if status and status < 500:
                return status
        return status

    def claim(self, n: int, key: str) -> int:
        return self.send(
            "claim", key, lambda h: self.client.post("/claims", json=form(n), headers=h)
        )

    def upload(self, n: int, key: str) -> int:
        return self.send(
            "scan",
            key,
            lambda h: self.client.post(
                "/intake/documents",
                data={"kind": "document", "claim_id": claim_id(n)},
                files={"file": ("scan.pdf", scan(), "application/pdf")},
                headers=h,
            ),
        )


def one_claim(sender: Sender, n: int) -> None:
    key = f"surge-claim-{n}"
    if n % 10 == 0:  # a duplicate sent at the same moment, same key
        with ThreadPoolExecutor(max_workers=2) as pair:
            statuses = list(pair.map(lambda _i: sender.claim(n, key), range(2)))
        ok = any(s in (200, 201) for s in statuses)
    else:
        ok = sender.claim(n, key) in (200, 201)
    if ok and n % 2 == 0:
        sender.upload(n, f"surge-scan-{n}")


def _percentiles(values: list[float]) -> dict[str, float]:
    if not values:
        return {}
    ordered = sorted(values)

    def at(q: float) -> float:
        return round(ordered[min(len(ordered) - 1, int(q * len(ordered)))], 1)

    return {
        "n": len(ordered),
        "p50_ms": at(0.50),
        "p95_ms": at(0.95),
        "max_ms": round(ordered[-1], 1),
        "mean_ms": round(statistics.fmean(ordered), 1),
    }


def burst(client: Any, tokens: dict[str, str], claims: int, concurrency: int) -> dict[str, Any]:
    sender = Sender(client, tokens)
    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        list(pool.map(lambda n: one_claim(sender, n), range(claims)))
    wall = time.perf_counter() - started

    tries = sender.tries
    by_kind: dict[str, Any] = {}
    for kind in ("claim", "scan"):
        mine = [t for t in tries if t["kind"] == kind]
        by_kind[kind] = {
            "requests": len(mine),
            "statuses": dict(Counter(str(t["status"]) for t in mine)),
            "client_errors": dict(Counter(t["error"] for t in mine if t["error"])),
            "retries": sum(1 for t in mine if t["attempt"] > 0),
            "latency": _percentiles([t["ms"] for t in mine]),
        }
    return {
        "claims": claims,
        "concurrency": concurrency,
        "scans_expected": sum(1 for n in range(claims) if n % 2 == 0),
        "duplicate_pairs_sent": sum(1 for n in range(claims) if n % 10 == 0),
        "wall_seconds": round(wall, 2),
        "requests_per_second": round(len(tries) / wall, 2) if wall else None,
        "by_kind": by_kind,
    }


def reconcile(app: Any, claims: int) -> dict[str, Any]:
    """Ids sent against ids stored, straight from the database."""
    from sqlalchemy import func, select

    from app.domain import DocumentKind
    from app.models import AuditEvent, Claim, Document

    form_kind = DocumentKind.CLAIM_FORM

    db = app.state.db
    sent = {claim_id(n) for n in range(claims)}
    with db.session() as session:
        stored = set(session.scalars(select(Claim.claim_id)))
        per_claim = dict(
            session.execute(
                select(Document.claim_id, func.count())
                .where(Document.kind != form_kind)
                .group_by(Document.claim_id)
            ).all()
        )
        ocr = dict(
            Counter(
                str(status)
                for status in session.scalars(
                    select(Document.ocr_status).where(Document.kind != form_kind)
                )
            )
        )
        documents_by_kind = {
            str(kind): count
            for kind, count in session.execute(
                select(Document.kind, func.count()).group_by(Document.kind)
            ).all()
        }
        audit_actions = {
            action: count
            for action, count in session.execute(
                select(AuditEvent.action, func.count()).group_by(AuditEvent.action)
            ).all()
        }
        forms_as_documents = session.scalar(
            select(func.count()).select_from(Document).where(Document.kind == form_kind)
        )
    scans_expected = {claim_id(n) for n in range(claims) if n % 2 == 0}
    return {
        "claim_ids_sent": len(sent),
        "claim_ids_stored": len(stored),
        "missing": sorted(sent - stored),
        "unexpected": sorted(stored - sent),
        "scans_stored": sum(per_claim.values()),
        "claims_missing_their_scan": sorted(scans_expected - set(per_claim)),
        "claims_with_more_than_one_scan": sorted(c for c, k in per_claim.items() if k > 1),
        "scan_ocr_status": ocr,
        "form_documents": forms_as_documents,
        "documents_by_kind": documents_by_kind,
        "audit_actions": audit_actions,
    }


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = int(sock.getsockname()[1])
    sock.close()
    return port


@contextmanager
def served(app: Any) -> Iterator[str]:
    import uvicorn

    port = _free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 20
    while not server.started:
        if time.monotonic() > deadline:
            raise RuntimeError("server did not start")
        time.sleep(0.05)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=20)


def in_process(claims: int, concurrency: int, database_url: str | None = None) -> dict[str, Any]:
    """The same burst through Starlette's TestClient (no socket): for the integration test."""
    from fastapi.testclient import TestClient

    from app import users
    from tests.support.api import STAFF

    with tempfile.TemporaryDirectory() as directory, captured_logs() as logs:
        app = fresh_app(database_url, Path(directory))
        tokens = {name: users.create_user(app.state.db, name, role) for name, role in STAFF.items()}
        client = TestClient(app, raise_server_exceptions=False)
        result = burst(client, tokens, claims, concurrency)
        result["reconcile"] = reconcile(app, claims)
        result["leaks"] = leak_classes(logs.texts())
        app.state.db.engine.dispose()
    return result


def run(claims: int = 200, concurrency: int = 20) -> dict[str, Any]:
    from app import users
    from app.intake import readers
    from tests.support.api import STAFF

    database_url = os.environ.get("SIM_DATABASE_URL")
    with tempfile.TemporaryDirectory() as directory, captured_logs() as logs:
        app = fresh_app(database_url, Path(directory))
        tokens = {name: users.create_user(app.state.db, name, role) for name, role in STAFF.items()}
        with (
            served(app) as base_url,
            httpx.Client(
                base_url=base_url,
                timeout=CLIENT_TIMEOUT_SECONDS,
                limits=httpx.Limits(max_connections=concurrency * 2),
            ) as client,
        ):
            result = burst(client, tokens, claims, concurrency)
        result["database"] = app.state.db.engine.dialect.name
        result["server"] = "uvicorn, 1 process, 127.0.0.1"
        result["tesseract_found"] = readers.tesseract_path() is not None
        result["cpu_count"] = os.cpu_count()
        result["reconcile"] = reconcile(app, claims)
        result["leaks"] = leak_classes(logs.texts())
        result["log_records_scanned"] = len(logs.records)
        result["log_events"] = dict(Counter(logs.events()))
        app.state.db.engine.dispose()
    return result
