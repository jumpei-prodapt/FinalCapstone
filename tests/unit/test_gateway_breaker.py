"""A failing provider (ADR-148): the circuit breaker, the call slots and the time limit of
each model call. Every stop is the existing hold `llm_unavailable`; nothing is made up.

The gateway is built over a plain namespace with a transport written here, and a clock the
test moves: no sleep and no socket. Concurrent calls are ordered with events; the only
waits are the gateway's own slot wait, set short through the constructor."""

from __future__ import annotations

import threading
from types import SimpleNamespace
from typing import Any

import httpx2
import openai
import pytest

from app.llm import gateway as gw
from app.llm.gateway import CALL_LIMIT, CallLimit, CircuitBreaker, LLMGateway, LLMHeld
from app.llm.tripwire import REPOSITORY_CANARIES, Tripwire
from harness.leak_scan import LeakScanner
from tests.conftest import LogCapture
from tests.support.forms import canary

SCANNER = LeakScanner.from_file()
OK = '{"facts": []}'
REQUEST = httpx2.Request("POST", "https://provider.invalid/v1/chat/completions")


class Clock:
    def __init__(self) -> None:
        self.now = 1_000.0

    def __call__(self) -> float:
        return self.now


class Transport:
    """Answers from a queue (a reply or an exception; then OK), records each call's limit,
    and can be made to wait inside a call until the test lets it go."""

    def __init__(self) -> None:
        self.script: list[str | BaseException] = []
        self.calls = 0
        self.limits: list[CallLimit | None] = []
        self.block_next = False
        self.entered = threading.Event()
        self.gate = threading.Event()

    def release(self) -> None:
        self.gate.set()

    def complete(self, **_: Any) -> str:
        self.calls += 1
        self.limits.append(CALL_LIMIT.get())
        if self.block_next:
            self.block_next = False
            self.entered.set()
            self.gate.wait(timeout=10)
        item = self.script.pop(0) if self.script else OK
        if isinstance(item, BaseException):
            raise item
        return item


def _gateway(**options: Any) -> tuple[LLMGateway, Transport, Clock]:
    clock = Clock()
    transport = Transport()
    state = SimpleNamespace(llm_transport=transport, embedder=None)
    tripwire = Tripwire.from_file(REPOSITORY_CANARIES)
    return LLMGateway(state, tripwire, clock=clock, **options), transport, clock


def _call(gateway: LLMGateway, purpose: str = "extraction", **extra: Any) -> str:
    return gateway.complete(
        purpose=purpose, messages=[{"role": "user", "content": "Read the page."}], **extra
    )


def _held(gateway: LLMGateway, **extra: Any) -> LLMHeld:
    with pytest.raises(LLMHeld) as raised:
        _call(gateway, **extra)
    return raised.value


def _fail(gateway: LLMGateway, transport: Transport, times: int, error: Any = None) -> None:
    for _ in range(times):
        transport.script.append(error if error is not None else TimeoutError("read timeout"))
        assert _held(gateway).reason == "llm_unavailable"


def _in_background(gateway: LLMGateway, results: list[object], **extra: Any) -> threading.Thread:
    def run() -> None:
        try:
            results.append(_call(gateway, **extra))
        except LLMHeld as held:
            results.append(held)

    thread = threading.Thread(target=run)
    thread.start()
    return thread


# --- opening, probing, closing ---


def test_three_failures_in_a_row_open_it_and_the_fourth_call_never_reaches_the_provider() -> None:
    gateway, transport, _ = _gateway()
    _fail(gateway, transport, 3)

    held = _held(gateway)

    assert (held.reason, held.error_type) == ("llm_unavailable", "CircuitOpen")
    assert transport.calls == 3
    assert gateway.breaker.state == gw.OPEN


def test_two_failures_then_a_success_start_the_count_again() -> None:
    gateway, transport, _ = _gateway()
    _fail(gateway, transport, 2)
    assert _call(gateway) == OK
    _fail(gateway, transport, 2)

    assert _call(gateway) == OK
    assert gateway.breaker.state == gw.CLOSED


def test_after_thirty_seconds_one_call_probes_and_its_success_closes_it() -> None:
    gateway, transport, clock = _gateway()
    _fail(gateway, transport, 3)
    clock.now += 29.9
    assert _held(gateway).error_type == "CircuitOpen"

    clock.now += 0.1
    assert _call(gateway) == OK

    assert gateway.breaker.state == gw.CLOSED
    assert _call(gateway) == OK and transport.calls == 5


def test_a_failed_probe_opens_it_for_another_thirty_seconds() -> None:
    gateway, transport, clock = _gateway()
    _fail(gateway, transport, 3)
    clock.now += 30
    _fail(gateway, transport, 1)

    assert gateway.breaker.state == gw.OPEN
    clock.now += 29
    assert _held(gateway).error_type == "CircuitOpen"
    clock.now += 1
    assert _call(gateway) == OK
    assert transport.calls == 5


def test_while_the_probe_runs_every_other_call_is_held_at_once() -> None:
    gateway, transport, clock = _gateway()
    _fail(gateway, transport, 3)
    clock.now += 30
    transport.block_next = True
    results: list[object] = []
    probe = _in_background(gateway, results)
    assert transport.entered.wait(timeout=10)

    assert _held(gateway).error_type == "CircuitOpen"
    transport_calls_during_probe = transport.calls
    transport.release()
    probe.join(timeout=10)

    assert results == [OK]
    assert transport_calls_during_probe == 4
    assert gateway.breaker.state == gw.CLOSED


def test_two_callers_race_for_the_probe_and_exactly_one_reaches_the_provider() -> None:
    gateway, transport, clock = _gateway()
    _fail(gateway, transport, 3)
    clock.now += 30
    transport.block_next = True
    start = threading.Barrier(2)
    loser_done = threading.Event()
    results: list[object] = []

    def run() -> None:
        start.wait(timeout=10)
        try:
            results.append(_call(gateway))
        except LLMHeld as held:
            results.append(held.error_type)
            loser_done.set()

    threads = [threading.Thread(target=run) for _ in range(2)]
    for thread in threads:
        thread.start()
    assert transport.entered.wait(timeout=10)
    assert loser_done.wait(timeout=10), "the loser is held while the probe still runs"
    transport.release()
    for thread in threads:
        thread.join(timeout=10)

    assert sorted(map(str, results)) == ["CircuitOpen", OK]
    assert transport.calls == 4


def test_a_call_the_budget_shortened_never_probes() -> None:
    gateway, transport, clock = _gateway()
    _fail(gateway, transport, 3)
    clock.now += 30

    assert _held(gateway, purpose="copilot", budget_seconds=5.0).error_type == "CircuitOpen"
    assert transport.calls == 3
    assert _call(gateway) == OK  # a full call still may


# --- what counts ---


@pytest.mark.parametrize(
    "error",
    [
        TimeoutError("read timeout"),
        ConnectionError("refused"),
        RuntimeError("unknown"),
        openai.APITimeoutError(request=REQUEST),
        openai.APIConnectionError(request=REQUEST),
        openai.InternalServerError(
            "server", response=httpx2.Response(503, request=REQUEST), body=None
        ),
        openai.RateLimitError("limit", response=httpx2.Response(429, request=REQUEST), body=None),
    ],
    ids=lambda e: type(e).__name__,
)
def test_these_errors_count_toward_opening_it(error: Exception) -> None:
    gateway, transport, _ = _gateway()

    _fail(gateway, transport, 3, error)

    assert gateway.breaker.state == gw.OPEN


@pytest.mark.parametrize(
    "error",
    [
        gw.TransportUnavailable("no_model_configured"),
        openai.BadRequestError("bad", response=httpx2.Response(400, request=REQUEST), body=None),
        openai.AuthenticationError(
            "auth", response=httpx2.Response(401, request=REQUEST), body=None
        ),
    ],
    ids=lambda e: type(e).__name__,
)
def test_these_errors_do_not_count(error: Exception) -> None:
    gateway, transport, _ = _gateway()

    _fail(gateway, transport, 5, error)

    assert gateway.breaker.state == gw.CLOSED


def test_content_holds_and_unusable_replies_do_not_count() -> None:
    gateway, transport, _ = _gateway()
    _fail(gateway, transport, 2)
    for _ in range(3):
        transport.script.append(f"echo {canary('personal.phone')}")
        assert _held(gateway).reason == "llm_response_blocked"
        transport.script.append(gw.InvalidReply("no_content"))
        assert _held(gateway).reason == "llm_output_invalid"
    for _ in range(3):
        with pytest.raises(LLMHeld) as prompt:
            gateway.complete(
                purpose="extraction",
                messages=[{"role": "user", "content": canary("personal.phone")}],
            )
        assert prompt.value.reason == "llm_prompt_blocked"

    assert gateway.breaker.state == gw.CLOSED
    _fail(gateway, transport, 2)
    assert gateway.breaker.state == gw.CLOSED, "the provider's answers reset the count"


def test_failures_of_calls_the_budget_shortened_do_not_count() -> None:
    gateway, transport, _ = _gateway()

    for _ in range(3):
        transport.script.append(TimeoutError("read timeout"))
        assert _held(gateway, purpose="copilot", budget_seconds=3.0).reason == "llm_unavailable"

    assert gateway.breaker.state == gw.CLOSED


# --- slots ---


def test_a_call_with_no_free_slot_is_held_and_not_counted() -> None:
    gateway, transport, _ = _gateway(max_in_flight=1, slot_wait=0.01)
    transport.block_next = True
    results: list[object] = []
    first = _in_background(gateway, results)
    assert transport.entered.wait(timeout=10)

    for _ in range(3):
        assert _held(gateway).error_type == "Saturated"
    transport.release()
    first.join(timeout=10)

    assert results == [OK]
    assert gateway.breaker.state == gw.CLOSED
    assert transport.calls == 1


def test_a_probe_whose_slot_never_came_leaves_it_half_open() -> None:
    clock = Clock()
    breaker = CircuitBreaker(clock)
    gateway, transport, _ = _gateway(breaker=breaker, max_in_flight=1, slot_wait=0.01)
    transport.block_next = True
    results: list[object] = []
    first = _in_background(gateway, results)
    assert transport.entered.wait(timeout=10)
    for _ in range(3):
        breaker.record(probe=False, outcome=gw.FAILURE)
    clock.now += 30

    assert _held(gateway).error_type == "Saturated"
    assert breaker.state == gw.HALF_OPEN
    transport.release()
    first.join(timeout=10)

    assert _call(gateway) == OK, "the next call may probe"
    assert breaker.state == gw.CLOSED


def test_the_slot_and_the_probe_are_given_back_when_the_transport_raises() -> None:
    gateway, transport, clock = _gateway(max_in_flight=1, slot_wait=0.01)
    _fail(gateway, transport, 3)
    clock.now += 30
    _fail(gateway, transport, 1)  # the probe raised
    clock.now += 30

    assert _call(gateway) == OK, "slot and probe were both free again"


# --- time limits ---


def test_each_call_carries_its_stage_limit_and_a_budget_shortens_the_copilot_turn() -> None:
    gateway, transport, _ = _gateway()

    _call(gateway, purpose="extraction")
    _call(gateway, purpose="copilot")
    _call(gateway, purpose="copilot", budget_seconds=6.5)
    _call(gateway, purpose="coverage", budget_seconds=60.0)

    assert transport.limits == [
        CallLimit(timeout=20.0, retries=1),
        CallLimit(timeout=15.0, retries=0),
        CallLimit(timeout=6.5, retries=0),
        CallLimit(timeout=20.0, retries=1),
    ]
    assert CALL_LIMIT.get() is None, "the limit is set only around the call"


def test_the_openai_client_is_built_with_twenty_seconds_and_one_retry() -> None:
    client = gw.OpenAITransport("sk-test-not-a-real-key")._get_client()

    assert (client.timeout, client.max_retries) == (20.0, 1)


def test_the_openai_transport_sends_the_gateway_limit_with_the_request() -> None:
    seen: list[dict[str, Any]] = []
    transport = gw.OpenAITransport("sk-test-not-a-real-key")

    def answer(request: httpx2.Request) -> httpx2.Response:
        seen.append(dict(request.extensions.get("timeout", {})))
        return httpx2.Response(503, headers={"retry-after-ms": "1"})

    transport._client = openai.OpenAI(
        api_key="sk-test-not-a-real-key",
        http_client=httpx2.Client(transport=httpx2.MockTransport(answer)),
    )
    token = CALL_LIMIT.set(CallLimit(timeout=6.5, retries=0))
    try:
        with pytest.raises(openai.InternalServerError):
            transport.complete(
                purpose="copilot",
                model=gw.MODEL,
                messages=[{"role": "user", "content": "x"}],
                response_format=None,
            )
    finally:
        CALL_LIMIT.reset(token)

    assert len(seen) == 1, "no retry inside the copilot's budget"
    assert seen[0].get("read") == 6.5


# --- what reaches the log ---


def test_the_breaker_logs_codes_only(log_capture: LogCapture) -> None:
    gateway, transport, clock = _gateway()
    _fail(gateway, transport, 3, RuntimeError(f"echo {canary('personal.aadhaar')}"))
    _held(gateway)
    clock.now += 30
    _call(gateway)

    breaker = [r for r in log_capture.records if getattr(r, "event", r.msg) == "llm.breaker"]
    assert [(r.status, r.reason) for r in breaker] == [  # type: ignore[attr-defined]
        ("open", "failures"),
        ("half_open", "open_elapsed"),
        ("closed", "probe_succeeded"),
    ]
    assert SCANNER.scan_many(log_capture.texts()) == []
