"""What the load test does, independent of the tool that runs it (loadtest/locustfile.py
runs it under Locust; the tests run it in process).

The product has no job queue (PLAN.md 2.6, designed only), so the driver stands in for it:
claims arrive on schedule, and a pool of pipeline workers then asks for extraction,
coverage and damage. Time spent waiting for a free worker is the queue the product lacks.
Adjusters meanwhile work through the processed claims with the copilot.

Only numbers, codes and synthetic claim ids are recorded, never a response body.
"""

from __future__ import annotations

import json
import random
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from loadtest.scenario import QUESTIONS, SurgeClaim

STAGES = ("extraction", "coverage", "damage")
# A held stage is asked again this many times, after these seconds: what a queue with
# backoff would do when the provider refuses (rate limit) or fails.
RETRY_DELAYS = (15.0, 30.0, 60.0)
RETRIABLE = frozenset({"llm_unavailable"})
ADJUSTER_THINK_SECONDS = (5.0, 20.0)  # [assumption] between two questions of one adjuster
LIST_EVERY = 10  # one time in this many an adjuster opens the claim queue first


class Api(Protocol):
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
        """(status, decoded body). Status 0: no answer (timeout, connection)."""
        ...


class Recorder:
    """Appends one JSON line per event, so an interrupted run keeps what it measured."""

    def __init__(self, path: Path | None = None) -> None:
        self.events: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        self._file = None
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            self._file = path.open("a", encoding="utf-8", buffering=1)

    def add(self, **event: Any) -> None:
        with self._lock:
            self.events.append(event)
            if self._file is not None:
                self._file.write(json.dumps(event) + "\n")


def _outcome(status: int, body: Any) -> tuple[str, str | None]:
    """completed, held or error, with the held reason code."""
    if status == 202:
        reason = body.get("reason") if isinstance(body, dict) else None
        return "held", str(reason)[:60] if reason else None
    if status in (200, 201):
        return "completed", None
    return "error", None


class Driver:
    def __init__(
        self,
        api: Api,
        recorder: Recorder,
        phase: str = "load",
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.api = api
        self.recorder = recorder
        self.phase = phase
        self.clock = clock

    def request(
        self,
        step: str,
        claim_id: str | None,
        user: str,
        method: str,
        path: str,
        attempt: int = 0,
        **kwargs: Any,
    ) -> tuple[str, str | None, Any]:
        start = self.clock()
        status, body = self.api.call(user, method, path, name=step, **kwargs)
        outcome, reason = _outcome(status, body)
        self.recorder.add(
            kind="request",
            phase=self.phase,
            step=step,
            claim=claim_id,
            start=start,
            end=self.clock(),
            status=status,
            outcome=outcome,
            reason=reason,
            attempt=attempt,
        )
        return outcome, reason, body

    def intake(self, claim: SurgeClaim, intake_user: str) -> bool:
        """The claim form, then its documents as they would arrive with it. The scan is
        read by OCR inside its upload request (W33)."""
        cid = claim.claim_id
        outcome, _, body = self.request(
            "intake", cid, intake_user, "POST", "/claims", json=claim.form, key=f"lt-{cid}"
        )
        if outcome != "completed":
            return False
        for step, kind, name, content, media in (
            ("upload_email", "email", "email.eml", claim.email, "message/rfc822"),
            ("upload_photo", "photo", "photo.jpg", claim.photo, "image/jpeg"),
            ("upload_scan", "document", "scan.pdf", claim.scan, "application/pdf"),
        ):
            self.request(
                step,
                cid,
                intake_user,
                "POST",
                "/intake/documents",
                data={"kind": kind, "claim_id": cid},
                files={"file": (name, content, media)},
                key=f"lt-{step}-{cid}",
            )
        self.request(
            "estimate",
            cid,
            intake_user,
            "POST",
            f"/claims/{cid}/estimates",
            json=claim.estimate,
            key=f"lt-estimate-{cid}",
        )
        return True

    def stage(self, claim_id: str, stage: str, user: str, attempt: int = 0) -> tuple[str, Any]:
        outcome, reason, _ = self.request(
            stage, claim_id, user, "POST", f"/claims/{claim_id}/{stage}", attempt=attempt
        )
        return outcome, reason

    def ask(self, claim_id: str, user: str, question: str) -> str:
        outcome, _, _ = self.request(
            "copilot",
            claim_id,
            user,
            "POST",
            f"/claims/{claim_id}/copilot",
            json={"question": question},
        )
        return outcome


@dataclass
class Work:
    claim: SurgeClaim
    stages: list[str]
    attempt: int = 0
    ready_at: float = 0.0


@dataclass
class Board:
    """The surge's shared state: which claim arrives when, what waits to be processed and
    which processed claims the adjusters can open."""

    claims: Sequence[SurgeClaim]
    window_seconds: float
    damage_share: float = 1.0
    clock: Callable[[], float] = time.time
    started_at: float | None = None
    _next: int = 0
    _open_intakes: int = 0
    _queue: deque[Work] = field(default_factory=deque)
    _busy: int = 0
    _unasked: deque[str] = field(default_factory=deque)
    processed: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._lock = threading.Lock()

    def start(self, recorder: Recorder) -> None:
        self.started_at = self.clock()
        recorder.add(kind="start", at=self.started_at, claims=len(self.claims))

    def due(self, index: int) -> float:
        if self.started_at is None:
            raise RuntimeError("the board has not been started")
        return self.started_at + index * self.window_seconds / len(self.claims)

    def take_arrival(self) -> tuple[SurgeClaim, float] | None:
        """The next claim and when it is due, or None when all have been handed out."""
        with self._lock:
            if self._next >= len(self.claims):
                return None
            index = self._next
            self._next += 1
            self._open_intakes += 1
        return self.claims[index], self.due(index)

    def accepted(self, claim: SurgeClaim, stored: bool) -> None:
        with self._lock:
            self._open_intakes -= 1
            if stored:
                stages = list(STAGES)
                # Every claim has a photo; damage runs on the given share of them.
                if (claim.number * 0.618034) % 1.0 >= self.damage_share:
                    stages.remove("damage")
                self._queue.append(Work(claim, stages))

    def take_work(self) -> Work | None:
        with self._lock:
            now = self.clock()
            for _ in range(len(self._queue)):
                work = self._queue.popleft()
                if work.ready_at <= now:
                    self._busy += 1
                    return work
                self._queue.append(work)
            return None

    def step(self, driver: Driver, work: Work, user: str) -> None:
        """One stage of a claim, then back into the queue until its stages are done."""
        stage = work.stages[0]
        outcome, reason = driver.stage(work.claim.claim_id, stage, user, work.attempt)
        with self._lock:
            self._busy -= 1
            if outcome == "held" and reason in RETRIABLE and work.attempt < len(RETRY_DELAYS):
                work.ready_at = self.clock() + RETRY_DELAYS[work.attempt]
                work.attempt += 1
                self._queue.append(work)
                return
            work.stages.pop(0)
            work.attempt = 0
            if work.stages:
                self._queue.appendleft(work)  # a claim in hand is finished first
                return
            self.processed.append(work.claim.claim_id)
            self._unasked.append(work.claim.claim_id)
        driver.recorder.add(kind="processed", claim=work.claim.claim_id, at=self.clock())

    def claim_to_ask(self, rng: random.Random) -> str | None:
        """The oldest processed claim nobody has asked about, else any processed one."""
        with self._lock:
            if self._unasked:
                return self._unasked.popleft()
            return rng.choice(self.processed) if self.processed else None

    @property
    def drained(self) -> bool:
        with self._lock:
            return (
                self._next >= len(self.claims)
                and not self._open_intakes
                and not self._queue
                and not self._busy
            )


def intake_once(board: Board, driver: Driver, user: str, sleep: Callable[[float], None]) -> bool:
    """Wait for the next claim's time and send it. False when none is left."""
    arrival = board.take_arrival()
    if arrival is None:
        return False
    claim, due = arrival
    sleep(max(0.0, due - board.clock()))
    stored = False
    try:
        driver.recorder.add(kind="arrival", claim=claim.claim_id, due=due)
        stored = driver.intake(claim, user)
    finally:
        board.accepted(claim, stored)
    return True


def adjuster_once(
    board: Board,
    driver: Driver,
    user: str,
    rng: random.Random,
    sleep: Callable[[float], None],
    think: tuple[float, float] = ADJUSTER_THINK_SECONDS,
) -> None:
    """One visit: sometimes the queue, then a claim, its coverage and a question."""
    claim_id = board.claim_to_ask(rng)
    if claim_id is None:
        sleep(1.0)
        return
    if rng.randrange(LIST_EVERY) == 0:
        driver.request("list_claims", None, user, "GET", "/claims")
    driver.request("open_claim", claim_id, user, "GET", f"/claims/{claim_id}")
    driver.request("open_coverage", claim_id, user, "GET", f"/claims/{claim_id}/coverage")
    driver.ask(claim_id, user, rng.choice(QUESTIONS))
    sleep(rng.uniform(*think))
