"""Simulation 1: the LLM provider is down.

Part A (`behaviour`, in process, no sockets): CL-30418 with an email, a photo, the garage's
estimate, the wording, the policy schedule and the fraud check, then the model transport
raises on every call (a TimeoutError, as a read timeout surfaces). Every model stage is
run (extraction, coverage, damage, search, copilot) and the recommendation is asked for.
Then the model comes back and extraction and coverage are run again by hand. Since ADR-148
the gateway's circuit breaker opens after 3 failures in a row: the copilot's call is held
without reaching the model, and on recovery the breaker's 30 s pass on a clock the
simulation moves, so the first re-run is the probe that closes it.

Part B (`timing`, needs a local port): the real OpenAI client, built by the gateway's own
OpenAITransport with the gateway's timeout and retries (app/llm/gateway.py: 20 s and 1
retry since ADR-148, 60 s and 2 retries before), is pointed at a stub server on 127.0.0.1
through OPENAI_BASE_URL, and the time
to the hold is measured for three outages: the server answers 503, the port refuses the
connection, and the server accepts but never answers (a hang). The hang is measured both
at the gateway and through `POST /claims/{id}/extraction`. Since ADR-148 also: 45 requests
at once and then one every 0.5 s for 90 s while the model hangs, with call-slot waits of
0.25 s, 0.5 s and 2 s side by side, and the breaker closing once the stub answers again.
Nothing reaches OpenAI.

Run: uv run python -m scripts.sim llm [--skip-hang]
"""

from __future__ import annotations

import os
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from sqlalchemy import func, select

from scripts.sim.env import Env, environment, leak_classes

QUESTION = "Which documents does this claim have, and is the estimate in line with the rates?"
MODEL_STAGES = ("extraction", "coverage", "damage")


def _held_actions(env: Env, claim_id: str) -> list[tuple[str, str | None]]:
    from app import audit

    return [
        (e.action, e.reason)
        for e in audit.events(env.app.state.db, claim_id)
        if e.action.endswith(".held")
    ]


def _payments_and_status(env: Env, claim_id: str) -> dict[str, Any]:
    from app import audit
    from app.models import Claim, PaymentRequest

    db = env.app.state.db
    with db.session() as session:
        payments = session.scalar(
            select(func.count())
            .select_from(PaymentRequest)
            .where(PaymentRequest.claim_id == claim_id)
        )
        claim = session.get(Claim, claim_id)
        status = None if claim is None else str(claim.status)
    payment_audit = [
        e.action for e in audit.events(db, claim_id) if e.action.startswith("payment.")
    ]
    return {"payment_requests": payments, "payment_audit": payment_audit, "claim_status": status}


def behaviour(env: Env) -> dict[str, Any]:
    """Part A. Returns what each call answered (status code, status, reason), what the audit
    holds, and the leak scan over logs, responses and audit rows (classes only)."""
    from app import audit
    from tests.support.images import ScriptedDetector, plate_box
    from tests.support.recommendation import (
        CLAIM,
        coverage_reply,
        extraction_reply,
        prepared_claim,
        recommend,
    )

    api: Any = env.api
    fake = env.app.state.llm_transport
    prepared = prepared_claim(api, env.app, fake, extraction=None, coverage=None, damage=None)
    claim_id = prepared.claim_id
    env.app.state.plate_detector = ScriptedDetector(boxes=[plate_box(CLAIM, "photo_1.jpg")])
    env.app.state.face_detector = ScriptedDetector()
    calls_before = len(fake.calls)
    from app.llm.gateway import BREAKER_OPEN_SECONDS, CircuitBreaker

    clock = _SimClock()
    gateway = env.app.state.llm_gateway
    gateway.breaker = CircuitBreaker(clock)

    fake.fail_with(TimeoutError("read timeout"))
    answers: dict[str, Any] = {}
    timings: dict[str, float] = {}

    def record(name: str, response: Any) -> None:
        body = response.json()
        answers[name] = {
            "http": response.status_code,
            "status": body.get("status") if isinstance(body, dict) else None,
            "reason": body.get("reason") if isinstance(body, dict) else None,
        }

    for stage in MODEL_STAGES:
        started = time.perf_counter()
        record(stage, api.call("adj_a", "POST", f"/claims/{claim_id}/{stage}"))
        timings[stage] = round((time.perf_counter() - started) * 1000, 1)
    started = time.perf_counter()
    record("search", api.search(claim_id, "rear bumper damage"))
    timings["search"] = round((time.perf_counter() - started) * 1000, 1)
    started = time.perf_counter()
    record(
        "copilot",
        api.call("adj_a", "POST", f"/claims/{claim_id}/copilot", json={"question": QUESTION}),
    )
    timings["copilot"] = round((time.perf_counter() - started) * 1000, 1)
    copilot_answer = api.responses[-1][1]
    coverage_view = api.coverage(claim_id)

    rec = recommend(api, claim_id)
    rec_body = rec.json()
    during = {
        "answers": answers,
        "in_process_ms": timings,
        "model_calls_attempted": len(fake.calls) - calls_before,
        "held_audit_rows": _held_actions(env, claim_id),
        "facts_stored": len(api.facts(claim_id)),
        "coverage_view_http": coverage_view.status_code,
        "copilot_says": _copilot_text(copilot_answer),
        "breaker": gateway.breaker.state,
        "recommendation": {
            "http": rec.status_code,
            "value": rec_body.get("recommendation"),
            "stages": rec_body.get("stages"),
            "reason_codes": sorted({r["code"] for r in rec_body.get("reasons", [])}),
        },
        **_payments_and_status(env, claim_id),
    }

    # The model comes back. Nothing re-runs on its own: an adjuster presses the button again.
    fake.replies.clear()
    clock.now += BREAKER_OPEN_SECONDS
    held_rows_before_recovery = len(_held_actions(env, claim_id))
    fake.respond("extraction", extraction_reply(True))
    fake.respond("coverage", coverage_reply(prepared.email_id, "met"))
    after: dict[str, Any] = {
        "held_rows_unchanged_until_rerun": len(_held_actions(env, claim_id))
        == held_rows_before_recovery,
    }
    for stage in ("extraction", "coverage"):
        response = api.call("adj_a", "POST", f"/claims/{claim_id}/{stage}")
        after[stage] = {"http": response.status_code, "status": response.json().get("status")}
    after["breaker"] = gateway.breaker.state
    rec_after = recommend(api, claim_id).json()
    after["recommendation"] = {
        "value": rec_after.get("recommendation"),
        "stages": rec_after.get("stages"),
    }
    after.update(_payments_and_status(env, claim_id))

    texts: list[tuple[str, str]] = list(env.logs.texts()) + list(api.responses)
    texts += [
        (f"audit:{e.id}", f"{e.action} {e.outcome} {e.reason} {e.target_id}")
        for e in audit.events(env.app.state.db, claim_id)
    ]
    return {
        "claim_id": claim_id,
        "during_outage": during,
        "after_recovery": after,
        "leaks": leak_classes(texts),
        "texts_scanned": len(texts),
        "log_events_held": sorted({e for e in env.logs.events() if "held" in e}),
    }


class _SimClock:
    """The breaker's clock in Part A: moved by the simulation, not by waiting."""

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def _copilot_text(raw: str) -> dict[str, Any]:
    import json

    body = json.loads(raw)
    return {k: body.get(k) for k in ("status", "reason", "answer")} | {
        "tool_calls": len(body.get("tool_calls", [])),
        "proposals": len(body.get("proposals", [])),
    }


# --- Part B: the real client against a local stub ---


class _Stub(BaseHTTPRequestHandler):
    mode = "503"
    hits = 0
    lock = threading.Lock()

    def do_POST(self) -> None:  # noqa: N802 - the http.server name
        with _Stub.lock:
            _Stub.hits += 1
        length = int(self.headers.get("content-length", "0"))
        self.rfile.read(length)
        if _Stub.mode == "hang":
            time.sleep(3600)  # the client gives up first
            return
        if _Stub.mode == "ok":
            self._answer(200, _OK_BODY)
            return
        self.send_response(503)
        self.send_header("content-type", "application/json")
        body = b'{"error": {"message": "overloaded", "type": "server_error"}}'
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _answer(self, code: int, body: bytes) -> None:
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: object) -> None:
        return


_OK_BODY = (
    b'{"id": "x", "object": "chat.completion", "created": 0, "model": "gpt-6-luna", '
    b'"choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", '
    b'"content": "{\\"facts\\": []}"}}], "usage": {"prompt_tokens": 1, '
    b'"completion_tokens": 1, "total_tokens": 2}}'
)


@contextmanager
def _stub(mode: str) -> Iterator[str]:
    _Stub.mode, _Stub.hits = mode, 0
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Stub)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/v1"
    finally:
        server.shutdown()
        server.server_close()


def _refused_url() -> str:
    """A port nothing listens on: bound, then closed."""
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return f"http://127.0.0.1:{port}/v1"


def _one_gateway_call(base_url: str) -> dict[str, Any]:
    from types import SimpleNamespace

    from app.llm.gateway import LLMGateway, LLMHeld, OpenAITransport
    from app.llm.tripwire import Tripwire
    from tests.support.llm import FakeEmbedder

    os.environ["OPENAI_BASE_URL"] = base_url
    state = SimpleNamespace(
        llm_transport=OpenAITransport("sk-sim-not-a-real-key"), embedder=FakeEmbedder()
    )
    gateway = LLMGateway(state, Tripwire.from_environment())
    started = time.perf_counter()
    reason = None
    try:
        gateway.complete(
            purpose="extraction",
            messages=[{"role": "user", "content": "Extract the facts from page 1."}],
            response_format={"type": "json_object"},
        )
    except LLMHeld as held:
        reason = held.reason
    return {"seconds": round(time.perf_counter() - started, 2), "held": reason}


def timing(skip_hang: bool = False) -> dict[str, Any]:
    from app.llm import gateway

    out: dict[str, Any] = {
        "openai_timeout_seconds": gateway.OPENAI_TIMEOUT_SECONDS,
        "openai_max_retries": gateway.OPENAI_MAX_RETRIES,
    }
    saved = os.environ.get("OPENAI_BASE_URL")
    try:
        with _stub("503") as url:
            out["http_503"] = _one_gateway_call(url) | {"attempts_seen": _Stub.hits}
        out["connection_refused"] = _one_gateway_call(_refused_url())
        if not skip_hang:
            with _stub("hang") as url:
                out["hang_gateway"] = _one_gateway_call(url) | {"attempts_seen": _Stub.hits}
            with _stub("hang") as url:
                out["hang_extraction_request"] = _extraction_request(url)
            with _stub("hang") as url:
                out["hang_thread_pool"] = _thread_pool(url)
            out["hang_click_stream"] = {}
            for wait in SLOT_WAITS:
                with _stub("hang") as url:
                    out["hang_click_stream"][str(wait)] = _thread_pool(
                        url, slot_wait=wait, stream_seconds=STREAM_SECONDS
                    )
            with _stub("hang") as url:
                out["breaker_recovery"] = _breaker_recovery(url)
    finally:
        if saved is None:
            os.environ.pop("OPENAI_BASE_URL", None)
        else:
            os.environ["OPENAI_BASE_URL"] = saved
    return out


def _extraction_request(base_url: str) -> dict[str, Any]:
    """POST /claims/{id}/extraction with one email on the claim, the model hanging."""
    from app.llm.gateway import OpenAITransport
    from tests.support import documents, free_text

    os.environ["OPENAI_BASE_URL"] = base_url
    with environment() as env:
        api: Any = env.api
        claim_id = api.submitted_claim_id()
        api.uploaded("email", "accident.eml", free_text.cl_30418_email(), documents.EML)
        env.app.state.llm_transport = OpenAITransport("sk-sim-not-a-real-key")
        started = time.perf_counter()
        response = api.extract(claim_id)
        seconds = round(time.perf_counter() - started, 2)
        body = response.json()
        return {
            "seconds": seconds,
            "http": response.status_code,
            "status": body.get("status"),
            "reason": body.get("reason"),
            "attempts_seen": _Stub.hits,
        }


POOL_REQUESTS = 45  # above the 40 worker threads Starlette gives sync routes by default
PROBE_EVERY_SECONDS = 5.0
PROBE_TIMEOUT_SECONDS = 30.0
SLOT_WAITS = (0.25, 0.5, 2.0)  # ADR-148: the call-slot waits compared
STREAM_SECONDS = 90.0
STREAM_EVERY_SECONDS = 0.5


def _breaker_recovery(base_url: str) -> dict[str, Any]:
    """Three hung calls at once open the breaker; a call while it is open is held without
    reaching the stub; the stub then answers again, and the time until a call completes is
    measured (the breaker's 30 s, then one probe)."""
    from concurrent.futures import ThreadPoolExecutor
    from types import SimpleNamespace

    from app.llm.gateway import LLMGateway, LLMHeld, OpenAITransport
    from app.llm.tripwire import Tripwire
    from tests.support.llm import FakeEmbedder

    os.environ["OPENAI_BASE_URL"] = base_url
    state = SimpleNamespace(
        llm_transport=OpenAITransport("sk-sim-not-a-real-key"), embedder=FakeEmbedder()
    )
    gateway = LLMGateway(state, Tripwire.from_environment())
    messages = [{"role": "user", "content": "Extract the facts from page 1."}]

    def call() -> str | None:
        try:
            gateway.complete(
                purpose="extraction", messages=messages, response_format={"type": "json_object"}
            )
        except LLMHeld as held:
            return held.error_type or held.reason
        return None

    started = time.perf_counter()
    with ThreadPoolExecutor(max_workers=3) as pool:
        first = list(pool.map(lambda _i: call(), range(3)))
    opened_after = round(time.perf_counter() - started, 2)
    hits = _Stub.hits
    started = time.perf_counter()
    while_open = call()
    held_ms = round((time.perf_counter() - started) * 1000, 1)
    out: dict[str, Any] = {
        "first_three": first,
        "breaker_after_first_three": gateway.breaker.state,
        "seconds_to_open": opened_after,
        "while_open": while_open,
        "while_open_ms": held_ms,
        "stub_called_while_open": _Stub.hits - hits,
    }
    _Stub.mode = "ok"
    back = time.perf_counter()
    tries = 0
    while call() is not None and time.perf_counter() - back < 120:
        tries += 1
        time.sleep(1)
    out.update(
        {
            "seconds_from_provider_back_to_a_completed_call": round(time.perf_counter() - back, 1),
            "held_calls_meanwhile": tries,
            "breaker_after": gateway.breaker.state,
        }
    )
    return out


def _thread_pool(
    base_url: str, slot_wait: float | None = None, stream_seconds: float = 0.0
) -> dict[str, Any]:
    """While the model hangs, 45 adjusters press "run extraction" at once on a served app
    (uvicorn, one process); with `stream_seconds`, one more presses it every 0.5 s for that
    long. Meanwhile a probe lists claims and submits a new claim every 5 s. Does the rest
    of the API still answer? `slot_wait` replaces the gateway's call-slot wait."""
    from concurrent.futures import ThreadPoolExecutor

    import httpx

    from app import users
    from app.llm.gateway import OpenAITransport
    from scripts.sim.env import fresh_app
    from scripts.sim.surge import form, served
    from tests.support import documents, free_text
    from tests.support.api import STAFF

    os.environ["OPENAI_BASE_URL"] = base_url
    import tempfile
    from pathlib import Path

    with tempfile.TemporaryDirectory() as directory:
        app = fresh_app(directory=Path(directory))
        tokens = {n: users.create_user(app.state.db, n, r) for n, r in STAFF.items()}

        def auth(user: str, key: str | None = None) -> dict[str, str]:
            headers = {"Authorization": f"Bearer {tokens[user]}"}
            if key:
                headers["Idempotency-Key"] = key
            return headers

        with served(app) as url, httpx.Client(base_url=url, timeout=600) as client:
            claim = client.post("/claims", json=form(0), headers=auth("intake", "pool-claim"))
            claim_id = claim.json()["claim_id"]
            client.post(
                "/intake/documents",
                data={"kind": "email", "claim_id": claim_id},
                files={"file": ("a.eml", free_text.cl_30418_email(), documents.EML)},
                headers=auth("intake", "pool-email"),
            )
            app.state.llm_transport = OpenAITransport("sk-sim-not-a-real-key")
            if slot_wait is not None:
                from app.llm.gateway import LLMGateway
                from app.llm.tripwire import Tripwire

                app.state.llm_gateway = LLMGateway(
                    app.state, Tripwire.from_environment(), slot_wait=slot_wait
                )

            def extraction(_i: int) -> tuple[int, float]:
                started = time.perf_counter()
                try:
                    code = client.post(
                        f"/claims/{claim_id}/extraction", headers=auth("adj_a")
                    ).status_code
                except httpx.HTTPError:
                    code = 0
                return code, time.perf_counter() - started

            probes: list[dict[str, Any]] = []

            def probe(n: int) -> None:
                for name, call in (
                    (
                        "list_claims",
                        lambda: client.get(
                            "/claims", headers=auth("adj_a"), timeout=PROBE_TIMEOUT_SECONDS
                        ),
                    ),
                    (
                        "submit_claim",
                        lambda: client.post(
                            "/claims",
                            json=form(n),
                            headers=auth("intake", f"pool-probe-{n}"),
                            timeout=PROBE_TIMEOUT_SECONDS,
                        ),
                    ),
                ):
                    started = time.perf_counter()
                    try:
                        code = call().status_code
                    except httpx.TimeoutException:
                        code = 0
                    probes.append(
                        {
                            "at_s": round(started - begun, 1),
                            "probe": name,
                            "http": code,
                            "seconds": round(time.perf_counter() - started, 2),
                        }
                    )

            begun = time.perf_counter()
            stream = int(stream_seconds / STREAM_EVERY_SECONDS)
            with ThreadPoolExecutor(max_workers=POOL_REQUESTS + stream + 1) as pool:
                futures = [pool.submit(extraction, i) for i in range(POOL_REQUESTS)]

                def clicks() -> None:
                    for i in range(stream):
                        futures.append(pool.submit(extraction, POOL_REQUESTS + i))
                        time.sleep(STREAM_EVERY_SECONDS)

                clicker = threading.Thread(target=clicks)
                clicker.start()
                n = 1
                time.sleep(2)
                while clicker.is_alive() or not all(f.done() for f in list(futures)):
                    probe(n)
                    n += 1
                    time.sleep(PROBE_EVERY_SECONDS)
                clicker.join()
                results = [f.result() for f in futures]
            seconds = sorted(r[1] for r in results)
        app.state.db.engine.dispose()
    blocked = [p for p in probes if p["http"] == 0 or p["seconds"] > 5]
    return {
        "slot_wait_seconds": slot_wait,
        "stream_seconds": stream_seconds,
        "extraction_requests": len(results),
        "extraction_statuses": {
            str(c): sum(1 for r in results if r[0] == c) for c in {r[0] for r in results}
        },
        "extraction_seconds_min": round(seconds[0], 1),
        "extraction_seconds_max": round(seconds[-1], 1),
        "probes": probes,
        "probes_blocked_or_slower_than_5s": len(blocked),
        "probes_total": len(probes),
        "stub_attempts_seen": _Stub.hits,
    }


def run(skip_hang: bool = False) -> dict[str, Any]:
    with environment() as env:
        result = {"behaviour": behaviour(env)}
    result["timing"] = timing(skip_hang)
    return result
