"""One command for the load test.

    uv run python -m loadtest.run --real     measure against the OpenAI API (costs money)
    uv run python -m loadtest.run            rehearsal: latency-only fake model

It sets up its own database (PostgreSQL `claims_loadtest`, or `--sqlite`), starts the API,
loads the reference data, warms up, runs the surge under Locust until the backlog is
cleared, and writes evidence/load-test.md with the raw numbers under evidence/load-test/.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import secrets
import shutil
import socket
import subprocess  # nosec B404 - starts this repository's own server and Locust
import sys
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from cryptography.fernet import Fernet

from loadtest import report
from loadtest.driver import STAGES, Driver, Recorder
from loadtest.scenario import FIRST_NUMBER, QUESTIONS, build, estimate_scan

ROOT = Path(__file__).resolve().parents[1]
WORK = ROOT / "data" / "loadtest"  # git-ignored: tokens, keys' database, logs
LOADTEST_DATABASE = "claims_loadtest"


def say(text: str) -> None:
    print(f"[loadtest] {text}", flush=True)  # noqa: T201 - a command-line tool reports


def _env_line(name: str) -> str | None:
    """One variable from the environment, else its own line of .env. No other line of
    .env is used."""
    if os.environ.get(name):
        return os.environ[name]
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text("utf-8").splitlines():
            key, _, value = line.partition("=")
            if key.strip() == name and value.strip():
                return value.strip().strip("\"'")
    return None


def postgres_url(password: str, database: str) -> str:
    return f"postgresql+psycopg://claims:{quote(password, safe='')}@127.0.0.1:5432/{database}"


def disposable(url: str) -> bool:
    """The run drops every table first, so only a database made for load tests is used."""
    from sqlalchemy.engine import make_url

    name = make_url(url).database or ""
    return "loadtest" in Path(name).name


def database_url(args: argparse.Namespace) -> str:
    if args.sqlite:
        WORK.mkdir(parents=True, exist_ok=True)
        return f"sqlite:///{WORK / 'loadtest.db'}"
    if args.database_url:
        return str(args.database_url)
    password = _env_line("POSTGRES_PASSWORD")
    if not password:
        raise SystemExit(
            "No PostgreSQL password: set POSTGRES_PASSWORD (see .env.example) and run "
            "`make db-up`, or rehearse with --sqlite."
        )
    from sqlalchemy import create_engine, text

    admin = create_engine(postgres_url(password, "claims"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            found = connection.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": LOADTEST_DATABASE},
            ).scalar()
            if not found:
                connection.execute(text(f"CREATE DATABASE {LOADTEST_DATABASE}"))
    except Exception as error:  # noqa: BLE001 - the text can quote the password's URL
        raise SystemExit(
            f"PostgreSQL is not reachable ({type(error).__name__}). Run `make db-up` first."
        ) from None
    finally:
        admin.dispose()
    return postgres_url(password, LOADTEST_DATABASE)


def users(adjusters: int) -> dict[str, str]:
    """The demo's roles, with as many adjusters as the test needs."""
    named = {
        "intake_agent": "intake_agent",
        "claims_manager": "claims_manager",
        "injury_handler": "injury_handler",
    }
    for number in range(1, adjusters + 1):
        named[f"adjuster_{number:03d}"] = "adjuster" if number % 5 else "senior_adjuster"
    return named


def setup_database(url: str, adjusters: int) -> dict[str, str]:
    if not disposable(url):
        raise SystemExit("The database name must contain 'loadtest': every table is dropped.")
    from sqlalchemy import text
    from sqlalchemy.engine import make_url

    from app import users as app_users
    from app.db import Database
    from app.models import Base

    # Emptied whole, not table by table: rows of an earlier run stop SQLite's DROP TABLE.
    if make_url(url).get_backend_name() == "sqlite":
        Path(make_url(url).database or "").unlink(missing_ok=True)
    db = Database(url)
    if db.is_postgres:
        with db.engine.begin() as connection:
            connection.execute(text("DROP SCHEMA public CASCADE"))
            connection.execute(text("CREATE SCHEMA public"))
    Base.metadata.create_all(db.engine)
    tokens = {
        name: app_users.create_user(db, name, role) for name, role in users(adjusters).items()
    }
    db.engine.dispose()
    return tokens


class HttpApi:
    """driver.Api over httpx, for the warm-up (Locust drives the surge)."""

    def __init__(self, client: Any, tokens: dict[str, str]) -> None:
        self.client = client
        self.tokens = tokens

    def call(
        self,
        user: str,
        method: str,
        path: str,
        *,
        name: str,
        json: Any = None,
        data: dict[str, str] | None = None,
        files: dict[str, tuple[str, bytes, str]] | None = None,
        key: str | None = None,
    ) -> tuple[int, Any]:
        headers = {"Authorization": f"Bearer {self.tokens[user]}"}
        if key is not None:
            headers["Idempotency-Key"] = key
        try:
            response = self.client.request(
                method, path, json=json, data=data, files=files, headers=headers
            )
        except httpx.HTTPError:
            return 0, None
        status = response.status_code
        return status, response.json() if status in (200, 201, 202) else None


def warm_up(api: HttpApi, recorder: Recorder, claims: int, summaries: int, first: int) -> list[str]:
    """Outside the measured window: the first OCR, model and detector loads, a few claims
    for the adjusters to start on, and the summary calls (their tokens are needed too)."""
    driver = Driver(api, recorder, phase="warmup")
    done = []
    built = build(claims + summaries, first=first)
    for claim in built[:claims]:
        if not driver.intake(claim, "intake_agent"):
            raise SystemExit("warm-up: the claim was not accepted; see the server log")
        for stage in STAGES:
            driver.stage(claim.claim_id, stage, "adjuster_001")
        driver.ask(claim.claim_id, "adjuster_001", QUESTIONS[0])
        done.append(claim.claim_id)
    if summaries:
        from tests.support.copilot import injury_report_pdf

        report_pdf = injury_report_pdf()
    for claim in built[claims:]:
        cid = claim.claim_id
        driver.request(
            "intake", cid, "intake_agent", "POST", "/claims", json=claim.form, key=f"lt-{cid}"
        )
        _, _, body = driver.request(
            "upload_medical",
            cid,
            "intake_agent",
            "POST",
            "/intake/documents",
            data={"kind": "document", "claim_id": cid, "document_kind": "medical_report"},
            files={"file": ("injury-report.pdf", report_pdf, "application/pdf")},
            key=f"lt-medical-{cid}",
        )
        if body:
            driver.request(
                "summary",
                cid,
                "injury_handler",
                "POST",
                f"/documents/{body['document_id']}/summary",
            )
    return done


def ocr_alone(repeats: int = 3) -> dict[str, Any]:
    """The scan pack read with nothing else running: seconds per page unloaded."""
    from app.domain import IntakeKind
    from app.intake import readers

    if readers.tesseract_path() is None:
        raise SystemExit("Tesseract is not installed (brew install tesseract): no OCR to test.")
    content = estimate_scan()
    seconds, pages = [], 0
    for _ in range(repeats):
        started = time.perf_counter()
        reading = readers.read(IntakeKind.DOCUMENT, content, "application/pdf")
        seconds.append(time.perf_counter() - started)
        pages = len(reading.pages)
    return {"pages": pages, "seconds_per_page": round(sorted(seconds)[1] / pages, 3)}


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@contextmanager
def server(env: dict[str, str], processes: int, log: Path) -> Any:
    port = _free_port()
    base = f"http://127.0.0.1:{port}"
    command = [sys.executable, "-m", "uvicorn", "loadtest.server:app_factory", "--factory"]
    command += ["--host", "127.0.0.1", "--port", str(port), "--workers", str(processes)]
    command += ["--no-access-log", "--log-level", "warning"]
    with log.open("w") as out:
        process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=out, stderr=out)  # noqa: S603  # nosec B603
        try:
            deadline = time.monotonic() + 60
            while True:
                try:
                    httpx.get(f"{base}/claims", timeout=2)
                    break
                except httpx.HTTPError:
                    if process.poll() is not None or time.monotonic() > deadline:
                        raise SystemExit(f"the API did not start; see {log}") from None
                    time.sleep(0.3)
            yield base
        finally:
            process.terminate()
            try:
                process.wait(timeout=30)
            except subprocess.TimeoutExpired:
                process.kill()


def _git(*args: str) -> str:
    git = shutil.which("git")
    if git is None:
        return "unknown"
    done = subprocess.run([git, *args], cwd=ROOT, capture_output=True, text=True, check=False)  # noqa: S603  # nosec B603
    return done.stdout.strip() or "unknown"


def machine(url: str) -> dict[str, Any]:
    from sqlalchemy.engine import make_url

    memory = None
    try:
        memory = round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30)
    except (ValueError, OSError):
        pass
    return {
        "platform": f"{platform.system()} {platform.release()} {platform.machine()}",
        "cpus": os.cpu_count(),
        "memory_gb": memory,
        "python": platform.python_version(),
        "database": make_url(url).get_backend_name(),
    }


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--real", action="store_true", help="call the OpenAI API (costs money)")
    parser.add_argument("--claims", type=int, default=1000)
    parser.add_argument("--window", type=float, default=600.0, help="seconds of arrivals")
    parser.add_argument("--adjusters", type=int, default=50)
    parser.add_argument("--intake-clients", type=int, default=50)
    parser.add_argument("--pipeline-clients", type=int, default=60)
    parser.add_argument("--server-processes", type=int, default=1)
    parser.add_argument("--damage-share", type=float, default=1.0)
    parser.add_argument("--warmup-claims", type=int, default=3)
    parser.add_argument("--summaries", type=int, default=3)
    parser.add_argument("--max-minutes", type=float, default=45.0, help="stop an uncleared run")
    parser.add_argument("--sqlite", action="store_true", help="rehearsal without PostgreSQL")
    parser.add_argument("--database-url", help="its database name must contain 'loadtest'")
    parser.add_argument("--report", type=Path, default=ROOT / "evidence" / "load-test.md")
    parser.add_argument("--raw", type=Path, default=ROOT / "evidence" / "load-test")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse(argv)
    mode = "real" if args.real else "fake"
    env = dict(os.environ)
    if args.real:
        if not env.get("OPENAI_API_KEY", "").strip():
            raise SystemExit("--real needs OPENAI_API_KEY in this shell.")
        if args.sqlite:
            raise SystemExit("--real measures on PostgreSQL (ADR-109): drop --sqlite.")
    else:
        env.pop("OPENAI_API_KEY", None)  # a rehearsal can never spend money
    url = database_url(args)
    run_dir = WORK / datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    run_dir.mkdir(parents=True, exist_ok=True)
    tokens = setup_database(url, args.adjusters)
    tokens_file = run_dir / "tokens.json"
    tokens_file.touch(mode=0o600)
    tokens_file.write_text(json.dumps(tokens))
    env.update(
        DATABASE_URL=url,
        TOKEN_PEPPER=secrets.token_urlsafe(48),
        VAULT_KEY=Fernet.generate_key().decode(),
        DOCUMENT_KEY=Fernet.generate_key().decode(),
        LOADTEST_EVENTS=str(run_dir / "server.jsonl"),
        LOADTEST_MODE=mode,
    )
    events = run_dir / "events.jsonl"
    say(f"{mode} run, {args.claims} claims in {args.window:.0f} s; work files in {run_dir}")
    with server(env, args.server_processes, run_dir / "server.log") as base:
        from scripts.demo.seed import Client, load_reference

        with httpx.Client(base_url=base, timeout=300) as http:
            load_reference(Client(http, tokens))
            say("warming up (excluded from the timings)")
            recorder = Recorder(events)
            seeded = warm_up(
                HttpApi(http, tokens),
                recorder,
                args.warmup_claims,
                args.summaries,
                first=FIRST_NUMBER + args.claims,
            )
        alone = ocr_alone()
        say(f"OCR alone: {alone['seconds_per_page']} s a page")
        plan = {
            "claims": args.claims,
            "window_seconds": args.window,
            "damage_share": args.damage_share,
            "intake_clients": args.intake_clients,
            "pipeline_clients": args.pipeline_clients,
            "adjusters": args.adjusters,
            "adjusters_users": [name for name in tokens if name.startswith("adjuster_")],
            "seed_claims": seeded,
            "max_seconds": args.max_minutes * 60,
            "tokens_file": str(tokens_file),
            "events": str(events),
        }
        (run_dir / "plan.json").write_text(json.dumps(plan))
        total = args.intake_clients + args.pipeline_clients + args.adjusters
        command = [sys.executable, "-m", "locust", "-f", "loadtest/locustfile.py", "--headless"]
        command += ["--host", base, "-u", str(total), "-r", str(total), "--only-summary"]
        say(f"surge started; a progress line a minute (log: {run_dir / 'locust.log'})")
        started_at = datetime.now(UTC)
        with (run_dir / "locust.log").open("w") as out:
            process = subprocess.Popen(  # noqa: S603  # nosec B603
                command,
                cwd=ROOT,
                env=dict(env, LOADTEST_PLAN=str(run_dir / "plan.json")),
                stdout=out,
                stderr=out,
            )
            try:
                last = time.monotonic()
                while process.poll() is None:
                    time.sleep(2)
                    if time.monotonic() - last >= 60:
                        last = time.monotonic()
                        say(report.progress(events))
            finally:
                if process.poll() is None:
                    process.terminate()
    meta = {
        "mode": mode,
        "started_utc": started_at.isoformat(timespec="seconds"),
        "commit": _git("rev-parse", "--short", "HEAD"),
        "uncommitted_changes": _git("status", "--porcelain", "--", "app", "loadtest") != "unknown",
        "machine": machine(url),
        "server_processes": args.server_processes,
        "ocr_alone": alone,
        "settings": {
            key: plan[key]
            for key in (
                "claims",
                "window_seconds",
                "damage_share",
                "intake_clients",
                "pipeline_clients",
                "adjusters",
                "max_seconds",
            )
        },
    }
    summary = report.write(run_dir, meta, args.report, args.raw / mode)
    say(summary)
    say(f"report: {args.report}")


if __name__ == "__main__":
    main()
