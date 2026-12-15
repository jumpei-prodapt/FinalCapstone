"""The API under test: the real app, served by uvicorn, measured from inside without
changing app/. Token usage and holds come from the app's own log events; model call and OCR
times from wrappers; thread pool, database pool and CPU from a sampler. Only numbers, codes
and error class names are written.

run.py starts it as `uvicorn loadtest.server:app_factory --factory` with LOADTEST_EVENTS
(the file to append to), LOADTEST_MODE (real or fake) and the app's usual settings.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import threading
import time
from collections.abc import Callable
from typing import Any

from anyio import to_thread
from fastapi import FastAPI

SAMPLE_SECONDS = 1.0


class Sink:
    """One JSON line per measurement, one file per server process."""

    def __init__(self, path: str) -> None:
        self._file = open(f"{path}.{os.getpid()}", "a", encoding="utf-8", buffering=1)  # noqa: SIM115
        self._lock = threading.Lock()

    def add(self, **event: Any) -> None:
        event.setdefault("at", time.time())
        event["pid"] = os.getpid()
        with self._lock:
            self._file.write(json.dumps(event) + "\n")


class UsageHandler(logging.Handler):
    """The gateway's llm.usage and llm.held events (allow-listed fields only)."""

    def __init__(self, sink: Sink) -> None:
        super().__init__(level=logging.INFO)
        self.sink = sink

    def emit(self, record: logging.LogRecord) -> None:
        event = getattr(record, "event", "")
        if event in ("llm.usage", "llm.held"):
            self.sink.add(kind=event, **getattr(record, "fields", {}))


class InFlight:
    """How many of something run at this moment, and each one's duration."""

    def __init__(self, sink: Sink, clock: Callable[[], float] = time.perf_counter) -> None:
        self.sink = sink
        self.clock = clock
        self.now = 0
        self._lock = threading.Lock()

    def timed(self, call: Callable[[], Any], kind: str, **fields: Any) -> Any:
        with self._lock:
            self.now += 1
        started = self.clock()
        error: str | None = None
        try:
            return call()
        except BaseException as exc:
            error = type(exc).__name__
            raise
        finally:
            with self._lock:
                self.now -= 1
            seconds = round(self.clock() - started, 4)
            self.sink.add(kind=kind, seconds=seconds, error=error, **fields)


class TimedTransport:
    def __init__(self, inner: Any, calls: InFlight) -> None:
        self.inner = inner
        self.calls = calls

    def complete(self, **kwargs: Any) -> str:
        reply: str = self.calls.timed(
            lambda: self.inner.complete(**kwargs), "model_call", stage=kwargs["purpose"]
        )
        return reply


def instrument(app: FastAPI, sink: Sink, mode: str) -> tuple[InFlight, InFlight]:
    """Wrap the model transport and Tesseract. In fake mode the model and the embedder
    are stand-ins, so nothing leaves the machine."""
    from app.intake import readers

    llm, ocr = InFlight(sink), InFlight(sink)
    if mode == "fake":
        from loadtest.fake import FakeTransport

        app.state.llm_transport = FakeTransport(
            on_usage=lambda **fields: sink.add(kind="llm.usage", estimated=True, **fields)
        )
        if os.environ.get("LOADTEST_REAL_EMBEDDER") != "1":
            from tests.support.llm import FakeEmbedder

            app.state.embedder = FakeEmbedder()
    app.state.llm_transport = TimedTransport(app.state.llm_transport, llm)
    read_image = readers.ocr_image

    def ocr_image(*args: Any, **kwargs: Any) -> str:
        text: str = ocr.timed(lambda: read_image(*args, **kwargs), "ocr_page")
        return text

    readers.ocr_image = ocr_image
    handler = UsageHandler(sink)
    logging.getLogger("app").addHandler(handler)
    return llm, ocr


def _cpu_percent() -> float | None:
    try:
        import psutil
    except ImportError:
        return None
    return float(psutil.cpu_percent(interval=None))


async def sample(app: FastAPI, sink: Sink, llm: InFlight, ocr: InFlight) -> None:
    """Once a second: how full each thing is that a request can wait for."""
    pool: Any = app.state.db.engine.pool
    while True:
        threads = to_thread.current_default_thread_limiter().statistics()
        fields: dict[str, Any] = {
            "threads_busy": threads.borrowed_tokens,
            "threads_total": threads.total_tokens,
            "threads_waiting": threads.tasks_waiting,
            "llm_in_flight": llm.now,
            "ocr_in_flight": ocr.now,
            "load1": round(os.getloadavg()[0], 2),
            "cpu_percent": _cpu_percent(),
        }
        if hasattr(pool, "checkedout"):
            fields["db_in_use"] = pool.checkedout()
            fields["db_capacity"] = pool.size() + max(getattr(pool, "_max_overflow", 0), 0)
        sink.add(kind="sample", **fields)
        await asyncio.sleep(SAMPLE_SECONDS)


def app_factory() -> Callable[..., Any]:
    from app.config import Settings
    from app.main import create_app

    app = create_app(Settings.from_env())
    sink = Sink(os.environ["LOADTEST_EVENTS"])
    llm, ocr = instrument(app, sink, os.environ.get("LOADTEST_MODE", "fake"))
    tasks: list[asyncio.Task[None]] = []

    async def measured(scope: Any, receive: Any, send: Any) -> None:
        if not tasks:  # on the server's own loop, from its first call (the lifespan)
            tasks.append(asyncio.get_running_loop().create_task(sample(app, sink, llm, ocr)))
        await app(scope, receive, send)

    return measured
