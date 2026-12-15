"""The load-test harness (loadtest/), run in process without Locust: the same driver,
instrumentation and report as a real run, with the latency-only model set to no latency."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app import users as app_users
from app.intake import readers
from loadtest import driver, fake, report, run, server
from loadtest.scenario import build
from scripts.demo.seed import Client, load_reference
from scripts.sim.env import fresh_app


@pytest.fixture
def harness(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """One small surge of three claims, everything written under tmp_path."""
    monkeypatch.setattr(fake, "LATENCY_SECONDS", dict.fromkeys(fake.LATENCY_SECONDS, 0.0))
    monkeypatch.setattr(readers, "ocr_image", readers.ocr_image)  # instrument() wraps it
    logger = logging.getLogger("app")
    handlers, level = list(logger.handlers), logger.level
    logger.setLevel(logging.INFO)
    app = fresh_app(directory=tmp_path)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    sink = server.Sink(str(run_dir / "server.jsonl"))
    server.instrument(app, sink, "fake")
    tokens = {
        name: app_users.create_user(app.state.db, name, role) for name, role in run.users(2).items()
    }
    client = TestClient(app, raise_server_exceptions=False)
    try:
        load_reference(Client(client, tokens))
        recorder = driver.Recorder(run_dir / "events.jsonl")
        api = run.HttpApi(client, tokens)
        seeded = run.warm_up(api, recorder, claims=1, summaries=1, first=70100)
        board = driver.Board(build(3), window_seconds=0.0)
        board.processed.extend(seeded)
        board.start(recorder)
        load = driver.Driver(api, recorder)
        while driver.intake_once(board, load, "intake_agent", lambda _s: None):
            pass
        while not board.drained:
            work = board.take_work()
            assert work is not None
            board.step(load, work, "adjuster_001")
        rng = __import__("random").Random(1)
        for _ in range(3):
            driver.adjuster_once(board, load, "adjuster_002", rng, lambda _s: None)
        recorder.add(kind="end", at=board.clock(), drained=board.drained)
        yield run_dir
    finally:
        app.state.db.engine.dispose()
        logger.handlers, logger.level = handlers, level


def _meta() -> dict[str, Any]:
    return {
        "mode": "fake",
        "started_utc": "2026-12-14T00:00:00+00:00",
        "commit": "test",
        "uncommitted_changes": False,
        "machine": {
            "platform": "test",
            "cpus": 8,
            "memory_gb": 16,
            "python": "3.13",
            "database": "sqlite",
        },
        "server_processes": 1,
        "ocr_alone": {"pages": 2, "seconds_per_page": 0.4},
        "settings": {
            "claims": 3,
            "window_seconds": 60.0,
            "damage_share": 1.0,
            "intake_clients": 1,
            "pipeline_clients": 1,
            "adjusters": 1,
            "max_seconds": 600.0,
        },
    }


def test_every_stage_completes_and_the_rehearsal_is_labelled(harness: Path) -> None:
    written = harness.parent / "evidence" / "load-test.md"
    raw = harness.parent / "evidence" / "load-test" / "fake"

    summary = report.write(harness, _meta(), written, raw)

    assert summary.startswith("3 of 3 claims processed, backlog cleared, errors 0.00%")
    assert summary.endswith("leak hits 0")
    events, server_events = report.load(harness)
    result = report.analyse(events, server_events, _meta())
    assert result["held_rate"] == 0.0, result["requests"]
    for stage in ("extraction", "coverage", "damage", "copilot", "summary"):
        assert result["tokens"][stage]["calls"] > 0, stage
        assert result["tokens"][stage]["runs"] > 0, stage
    assert result["cost"]["missing_stages"] == []
    assert result["ocr"]["pages_per_claim"] == 2.0
    for key in ("intake", "ocr_done", "extraction", "coverage", "damage", "answer"):
        assert result["timeline"][key]["n"] == 3, key
    text = written.read_text("utf-8")
    assert "REHEARSAL, NOT A MEASUREMENT" in text
    assert "(pass)" in text and "| pass |" not in text
    assert (raw / "claims.csv").read_text("utf-8").count("CL-7000") == 3


def test_a_stage_refused_by_the_provider_is_asked_again(tmp_path: Path) -> None:
    class Refusing:
        def call(self, user: str, method: str, path: str, **_kw: Any) -> tuple[int, Any]:
            return 202, {"reason": "llm_unavailable"}

    now = [1000.0]
    board = driver.Board(build(1), window_seconds=0.0, clock=lambda: now[0])
    recorder = driver.Recorder()
    board.start(recorder)
    claim, _ = board.take_arrival() or (None, 0.0)
    assert claim is not None
    board.accepted(claim, stored=True)
    load = driver.Driver(Refusing(), recorder, clock=lambda: now[0])

    attempts = 0
    while not board.drained:
        work = board.take_work()
        if work is None:
            now[0] += max(driver.RETRY_DELAYS)
            continue
        board.step(load, work, "adjuster_001")
        attempts += 1

    assert attempts == len(driver.STAGES) * (len(driver.RETRY_DELAYS) + 1)


@pytest.mark.parametrize(
    ("finished", "seconds", "verdict"),
    [(100, 100.0, "pass"), (100, 200.0, "fail"), (90, 100.0, "not reached")],
)
def test_a_target_is_judged_only_when_95_in_100_finished(
    finished: int, seconds: float, verdict: str
) -> None:
    rows = [{"extraction": seconds} if i < finished else {} for i in range(100)]

    assert report.nfr(rows, {})[0]["verdict"] == verdict


def test_only_a_load_test_database_is_ever_emptied() -> None:
    assert run.disposable("postgresql+psycopg://claims:x@127.0.0.1:5432/claims_loadtest")
    assert not run.disposable("postgresql+psycopg://claims:x@127.0.0.1:5432/claims")
    assert not run.disposable("sqlite:////tmp/loadtest/demo.db")


def test_an_earlier_runs_database_is_replaced(tmp_path: Path) -> None:
    stale = tmp_path / "loadtest.db"
    stale.write_bytes(b"left over from an earlier run")

    tokens = run.setup_database(f"sqlite:///{stale}", adjusters=1)

    assert "adjuster_001" in tokens
