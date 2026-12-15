"""The surge under Locust (PLAN.md section 3): intake clients send claims on schedule,
pipeline clients process them, adjusters use the copilot. Started by loadtest.run, which
passes the plan as JSON in LOADTEST_PLAN; the logic is in loadtest/driver.py."""

# Locust patches the standard library on import, so it comes first: the driver's locks and
# sleeps then yield to other greenlets.
from locust import HttpUser, constant, events, task  # noqa: I001

import itertools
import json
import os
import random
from pathlib import Path
from typing import Any

import gevent

from loadtest.driver import (
    ADJUSTER_THINK_SECONDS,
    Board,
    Driver,
    Recorder,
    adjuster_once,
    intake_once,
)
from loadtest.scenario import build

PLAN = json.loads(Path(os.environ["LOADTEST_PLAN"]).read_text("utf-8"))
TOKENS: dict[str, str] = json.loads(Path(PLAN["tokens_file"]).read_text("utf-8"))
CLIENT_TIMEOUT_SECONDS = 300.0

RECORDER = Recorder(Path(PLAN["events"]))
BOARD = Board(build(PLAN["claims"]), PLAN["window_seconds"], damage_share=PLAN["damage_share"])
BOARD.processed.extend(PLAN["seed_claims"])
ADJUSTERS = itertools.cycle(PLAN["adjusters_users"])
PIPELINE = itertools.cycle(PLAN["adjusters_users"])


class SessionApi:
    """driver.Api over Locust's HTTP session, so requests also show in Locust's stats."""

    def __init__(self, session: Any) -> None:
        self.session = session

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
        headers = {"Authorization": f"Bearer {TOKENS[user]}"}
        if key is not None:
            headers["Idempotency-Key"] = key
        with self.session.request(
            method,
            path,
            name=name,
            json=json,
            data=data,
            files=files,
            headers=headers,
            timeout=CLIENT_TIMEOUT_SECONDS,
            catch_response=True,
        ) as response:
            status = response.status_code or 0
            try:
                body = response.json() if status in (200, 201, 202) else None
            except ValueError:
                body = None
            if status in (200, 201, 202):
                response.success()
            return status, body


class _Surge(HttpUser):
    abstract = True
    wait_time = constant(0)

    def on_start(self) -> None:
        self.driver = Driver(SessionApi(self.client), RECORDER)


class IntakeClient(_Surge):
    fixed_count = PLAN["intake_clients"]

    @task
    def send_next_claim(self) -> None:
        if not intake_once(BOARD, self.driver, "intake_agent", gevent.sleep):
            gevent.sleep(1.0)


class PipelineClient(_Surge):
    fixed_count = PLAN["pipeline_clients"]

    def on_start(self) -> None:
        super().on_start()
        self.user = next(PIPELINE)

    @task
    def process_one_stage(self) -> None:
        work = BOARD.take_work()
        if work is None:
            gevent.sleep(0.2)
            return
        BOARD.step(self.driver, work, self.user)


class Adjuster(_Surge):
    fixed_count = PLAN["adjusters"]

    def on_start(self) -> None:
        super().on_start()
        self.user = next(ADJUSTERS)
        self.rng = random.Random(self.user)  # noqa: S311  # nosec B311 - test traffic
        # Adjusters do not all ask in the same second.
        gevent.sleep(self.rng.uniform(0, ADJUSTER_THINK_SECONDS[1]))

    @task
    def visit_a_claim(self) -> None:
        adjuster_once(BOARD, self.driver, self.user, self.rng, gevent.sleep)


def _watch(environment: Any) -> None:
    """End the run when the backlog is cleared, or at the time limit."""
    deadline = BOARD.clock() + PLAN["max_seconds"]
    while not BOARD.drained and BOARD.clock() < deadline:
        gevent.sleep(1.0)
    RECORDER.add(kind="end", at=BOARD.clock(), drained=BOARD.drained)
    environment.runner.quit()


@events.test_start.add_listener
def _start(environment: Any, **_kwargs: Any) -> None:
    BOARD.start(RECORDER)
    gevent.spawn(_watch, environment)
