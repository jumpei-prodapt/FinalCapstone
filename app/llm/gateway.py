"""The one exit to a model: every completion and every embedding goes through here (ADR-003).

    gateway = app.state.llm_gateway
    gateway.complete(purpose="extraction", messages=[...], response_format={...}) -> str
    gateway.embed(["chunk", ...]) -> [[384 floats], ...]

Before sending, every message, the response format and every text to embed are checked:
the privacy recognisers and self-check shapes outside tokens (app/privacy/scan.py), a list
of common Indian name words in any case, for names the capital-based rules miss (ADR-040,
W24), and the canary tripwire (app/llm/tripwire.py, ADR-038). After receiving, the reply
is checked the same way, also after JSON decoding (a value written with \\u escapes is a
value). Any finding, any transport error and any reply that is not what was asked for
raises LLMHeld with a reason code: nothing is sent, returned or made up. The exception,
the logs and the audit carry the code only, never the text.

The model and the embedder are read from `app.state.llm_transport` and `app.state.embedder`
on every call, so the tests' fakes (tests/support/llm.py) sit exactly where OpenAI and the
local model would. The defaults are built lazily by `install`: the OpenAI transport only
when `OPENAI_API_KEY` is set (otherwise every call is held as `llm_unavailable`), and the
local embedding model only on its first use (ADR-039).

Images (ADR-046): `complete(..., images=[...])` takes photos for the `damage` stage only,
and only as `app.imaging.RedactedImage`, the redactor's output (blurred plates and faces,
no metadata, ADR-047). Raw bytes, any other type, or images on another stage raise
LLMHeld("image_not_redacted") before the transport is called. The transport receives the
JPEG bytes as `images`; a text-only call passes no `images` keyword.

Usage (ADR-108): the OpenAI transport logs each answered call's token counts and retries
as `llm.usage`, numbers only. A call that raises has no usage to count.

A failing provider (ADR-148): every model call has a time limit (20 s an attempt and one
retry; a copilot turn 15 s, no retry, or less when the question's budget is nearly spent),
at most 32 calls are in flight per gateway (a call waits 0.5 s for a slot), and a circuit
breaker stops calling the provider after 3 failures in a row: for 30 s every call is held
at once, then one call probes it. Every stop is the existing hold `llm_unavailable`; the
log's error_type says `CircuitOpen`, `Saturated` or the error's class. One call goes:
prompt checks, breaker, slot, transport, reply checks.

Recorded replies (ADR-172, ADR-179): a transport that answers from the real model's
recorded replies, the demo's replayer, says so with `reply_source = "recorded"`. Its
replies go through every check above; a caller inside `noting_recorded()` learns which of
its completed calls were answered that way, so the answer can say it was recorded.

This is the only module that may import an LLM SDK (tests/architecture).
"""

from __future__ import annotations

import base64
import contextlib
import contextvars
import json
import math
import os
import threading
import time
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol, get_args

from app.imaging import RedactedImage
from app.llm.embeddings import DIMENSIONS, MODEL_VERSION
from app.llm.tripwire import Tripwire
from app.observability import QUIET_LOGGERS, log_event, quiet_third_party_loggers
from app.privacy.scan import holds_clear_value
from app.tracing import LLM_COMPLETE, LLM_EMBED, Span, state_tracer

HeldReason = Literal[
    "llm_prompt_blocked",
    "llm_response_blocked",
    "vector_input_blocked",
    "llm_unavailable",
    "llm_output_invalid",
    "image_not_redacted",
]
HELD_REASONS: frozenset[str] = frozenset(get_args(HeldReason))

MODEL = "gpt-6-luna"  # ADR-010: every stage
EMBEDDING_DIMENSIONS = DIMENSIONS  # ADR-004
DIMENSIONS_MODEL = MODEL_VERSION  # logged with embedding holds (ADR-039)
# Stages that may call the model. The purpose reaches the transport and the logs, so it is
# a constant from this list, never caller text.
# `judge` is the offline answer-quality judge (ADR-133, scripts/llm_judge): never on the
# answer path, and its prompts are checked like every other stage's.
PURPOSES = frozenset({"extraction", "coverage", "damage", "summary", "copilot", "judge"})
ROLES = frozenset({"system", "user", "assistant"})
MAX_MESSAGES = 50
MAX_EMBED_TEXTS = 2_048
# ADR-046: the only stage that may send images, and how many one call may carry.
IMAGE_PURPOSES = frozenset({"damage"})
MAX_IMAGES = 10
JSON_FORMATS = frozenset({"json_object", "json_schema"})
RESPONSE_FORMATS = JSON_FORMATS | {"text"}
# ADR-148: a time limit per attempt above the slowest of 7,436 measured calls (18.98 s),
# and one retry. The copilot's turns have their own, shorter limit and no retry.
OPENAI_TIMEOUT_SECONDS = 20.0
OPENAI_MAX_RETRIES = 1
STAGE_TIMEOUT_SECONDS: dict[str, float] = {"copilot": 15.0}
STAGE_RETRIES: dict[str, int] = {"copilot": 0}
BREAKER_FAILURES = 3  # in a row, any stage (the owner's choice)
BREAKER_OPEN_SECONDS = 30.0
MAX_IN_FLIGHT = 32  # model calls at once, per gateway
SLOT_WAIT_SECONDS = 0.5


class LLMHeld(Exception):  # noqa: N818 - the name is the spec (ADR-003)
    """The call was stopped; the stage is held and stores or returns nothing from it.
    `reason` is one of HELD_REASONS. str(), repr() and args carry the code only."""

    def __init__(self, reason: HeldReason) -> None:
        if reason not in HELD_REASONS:
            raise ValueError("unknown held reason")
        super().__init__(reason)
        self.reason: HeldReason = reason
        # The class name of the error behind an llm_unavailable hold, for the log only.
        self.error_type: str | None = None

    def __str__(self) -> str:
        return self.reason

    def __repr__(self) -> str:
        return f"LLMHeld({self.reason!r})"


def _bare(held: LLMHeld) -> LLMHeld:
    """The hold without the error it replaced: `from None` only hides the cause, while
    __context__ would still carry it (and its text, such as a reply a JSON or Pydantic
    error quotes). Raise the result outside any except block."""
    held.__cause__ = None
    held.__context__ = None
    held.__suppress_context__ = True
    return held


def strict_json(text: object) -> object:
    """Decoded JSON, refusing what a lenient parser would quietly accept: anything but text,
    duplicate keys (only the last value would be checked), NaN and Infinity, and nesting
    too deep to walk. Raises ValueError."""
    if not isinstance(text, str):
        raise ValueError("not text")

    def pairs(items: list[tuple[str, object]]) -> dict[str, object]:
        keys = [key for key, _ in items]
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate key")
        return dict(items)

    def constant(_name: str) -> object:
        raise ValueError("not a finite number")

    try:
        return json.loads(text, object_pairs_hook=pairs, parse_constant=constant)
    except RecursionError:
        raise ValueError("too deep") from None


class Transport(Protocol):
    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None,
        images: list[bytes] | None = None,
    ) -> str: ...


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


@dataclass(frozen=True)
class CallLimit:
    """The time limit and retries of the call in progress, read by OpenAITransport."""

    timeout: float
    retries: int


# Set by the gateway around each transport call, so the transport protocol (and the tests'
# fakes) keep their signature.
CALL_LIMIT: contextvars.ContextVar[CallLimit | None] = contextvars.ContextVar(
    "llm_call_limit", default=None
)


class CircuitOpen(RuntimeError):
    """The breaker is open or probing: the provider is not called. Carries no data."""


class Saturated(RuntimeError):
    """No call slot came free in time. Carries no data."""


# The purposes of completed calls answered from recorded replies, for the caller in whose
# context `noting_recorded` opened the list (ADR-179). None: nobody is noting.
RECORDED_ANSWERS: contextvars.ContextVar[list[str] | None] = contextvars.ContextVar(
    "llm_recorded_answers", default=None
)
RECORDED = "recorded"


@contextlib.contextmanager
def noting_recorded() -> Iterator[list[str]]:
    """The purposes of the calls in this block that a recording answered (ADR-179)."""
    noted: list[str] = []
    token = RECORDED_ANSWERS.set(noted)
    try:
        yield noted
    finally:
        RECORDED_ANSWERS.reset(token)


# Breaker states, as logged (`llm.breaker`, field status).
CLOSED, OPEN, HALF_OPEN = "closed", "open", "half_open"
# What a finished call tells the breaker.
SUCCESS, FAILURE, NEUTRAL = "success", "failure", "neutral"


class CircuitBreaker:
    """Stops calls to a provider that keeps failing (ADR-148). One per gateway; every change
    of state happens under one lock.

    closed: calls go through; `failures` failures in a row open it.
    open: every call is refused; after `open_seconds` the next admission makes it half-open.
    half_open: one call (the probe) goes through, every other is refused; the probe's
    success closes it, its failure opens it again, and a probe that never reached the
    provider gives its turn back."""

    def __init__(
        self,
        clock: Callable[[], float],
        *,
        failures: int = BREAKER_FAILURES,
        open_seconds: float = BREAKER_OPEN_SECONDS,
    ) -> None:
        self._clock = clock
        self._failures = failures
        self._open_seconds = open_seconds
        self._lock = threading.Lock()
        self._state = CLOSED
        self._count = 0
        self._opened_at = 0.0
        self._probing = False

    @property
    def state(self) -> str:
        with self._lock:
            return self._state

    def admit(self, *, may_probe: bool) -> bool:
        """True when the call may go ahead as the probe, False as an ordinary call.
        Raises CircuitOpen when it may not go ahead."""
        with self._lock:
            if self._state == OPEN and self._clock() - self._opened_at >= self._open_seconds:
                self._move(HALF_OPEN, "open_elapsed")
            if self._state == CLOSED:
                return False
            if self._state == HALF_OPEN and may_probe and not self._probing:
                self._probing = True
                return True
        raise CircuitOpen("circuit_open")

    def record(self, *, probe: bool, outcome: str) -> None:
        with self._lock:
            if probe:
                self._probing = False
                if outcome == SUCCESS:
                    self._count = 0
                    self._move(CLOSED, "probe_succeeded")
                elif outcome == FAILURE:
                    self._open("probe_failed")
                return
            if self._state != CLOSED:
                return  # a call admitted before the breaker opened says nothing new
            if outcome == SUCCESS:
                self._count = 0
            elif outcome == FAILURE:
                self._count += 1
                if self._count >= self._failures:
                    self._open("failures")

    def _open(self, reason: str) -> None:
        self._opened_at = self._clock()
        self._count = 0
        self._move(OPEN, reason)

    def _move(self, state: str, reason: str) -> None:
        self._state = state
        with contextlib.suppress(Exception):  # a broken log never changes the call
            log_event("llm.breaker", status=state, reason=reason)


def breaker_outcome(error: BaseException | None) -> str:
    """What a call's end says about the provider's health (ADR-148). None: it answered."""
    if error is None or isinstance(error, InvalidReply):
        return SUCCESS  # the provider answered, even if the answer is unusable
    if isinstance(error, TransportUnavailable | CircuitOpen | Saturated):
        return NEUTRAL
    if type(error).__module__.split(".")[0] == "openai":
        import openai

        counted = (
            openai.APITimeoutError,
            openai.APIConnectionError,
            openai.InternalServerError,
            openai.RateLimitError,
        )
        if isinstance(error, counted):
            return FAILURE
        if isinstance(error, openai.APIStatusError):
            return NEUTRAL  # another 4xx: our request, not the provider's health
    return FAILURE  # timeouts, connection errors and anything unknown: fail closed


class _State(Protocol):
    """The part of `app.state` the gateway reads on every call."""

    llm_transport: Transport
    embedder: Embedder


# --- the gateway ---


class LLMGateway:
    def __init__(
        self,
        state: _State,
        tripwire: Tripwire,
        *,
        model: str = MODEL,
        clock: Callable[[], float] = time.monotonic,
        breaker: CircuitBreaker | None = None,
        max_in_flight: int = MAX_IN_FLIGHT,
        slot_wait: float = SLOT_WAIT_SECONDS,
    ) -> None:
        self._state = state
        self._tripwire = tripwire
        self._model = model
        self._clock = clock
        self.breaker = breaker if breaker is not None else CircuitBreaker(clock)
        self._slots = threading.BoundedSemaphore(max_in_flight)
        self._slot_wait = slot_wait
        # Spans go to state.span_exporter, read when each ends (ADR-079).
        self._tracer = state_tracer(state)

    def __repr__(self) -> str:
        return f"LLMGateway(model={self._model!r}, tripwire={self._tripwire!r})"

    # -- completion --

    def complete(
        self,
        *,
        purpose: str,
        messages: Sequence[dict[str, str]],
        response_format: dict[str, Any] | None = None,
        images: list[RedactedImage] | tuple[RedactedImage, ...] | None = None,
        budget_seconds: float | None = None,
    ) -> str:
        """The model's reply to checked messages, itself checked. JSON is required when
        response_format asks for it. `images` only for the damage stage, only as the
        redactor's RedactedImage (ADR-046). `budget_seconds`: the caller's time left
        (the copilot's question budget); a call it shortens has no retry, is not counted
        by the breaker and never probes it (ADR-148). Raises LLMHeld."""
        stage = purpose if isinstance(purpose, str) and purpose in PURPOSES else "unknown"
        held: LLMHeld | None = None
        reply = ""
        started = 0.0
        with self._tracer.span(LLM_COMPLETE, stage=stage, model=self._model) as span:
            try:
                started = self._clock()
                reply = self._complete(purpose, messages, response_format, images, budget_seconds)
            except LLMHeld as raised:
                held = raised
            except Exception as error:  # fail closed: an error here is a hold, without its text
                held = _unavailable(error)
            duration_ms = _elapsed_ms(self._clock, started)
            _trace_outcome(span, held, duration_ms)
        # Raised after the span has ended, so the span keeps the hold's own error type.
        if held is not None:
            _log_held(stage, held, self._model)
            raise _bare(held)
        log_event("llm.completed", stage=stage, model=self._model, duration_ms=duration_ms)
        noted = RECORDED_ANSWERS.get()
        if noted is not None and getattr(self._state.llm_transport, "reply_source", "") == RECORDED:
            noted.append(stage)
        return reply

    def _complete(
        self,
        purpose: str,
        messages: Sequence[dict[str, str]],
        response_format: dict[str, Any] | None,
        images: list[RedactedImage] | tuple[RedactedImage, ...] | None,
        budget_seconds: float | None = None,
    ) -> str:
        jpegs = _redacted_jpegs(purpose, images)
        prepared = self._prepared(purpose, messages, response_format)
        if jpegs and not any(m["role"] == "user" for m in prepared):
            # Images ride on the last user message; without one there is nothing to attach
            # them to, which is a malformed prompt, not an unavailable model.
            raise LLMHeld("llm_prompt_blocked")
        if self._blocked(*(m["content"] for m in prepared), *_format_texts(response_format)):
            raise LLMHeld("llm_prompt_blocked")
        limit, shortened = _call_limit(purpose, budget_seconds)
        result = self._admitted_call(purpose, prepared, response_format, jpegs, limit, shortened)
        if isinstance(result, LLMHeld):
            raise result
        self._check_reply(result, _wants_json(response_format))
        return result

    def _admitted_call(
        self,
        purpose: str,
        prepared: list[dict[str, str]],
        response_format: dict[str, Any] | None,
        jpegs: list[bytes],
        limit: CallLimit,
        shortened: bool,
    ) -> str | LLMHeld:
        """The transport's reply, or the hold that replaces it: breaker, slot, call. The
        probe's turn and the slot are always given back (ADR-148)."""
        try:
            probe = self.breaker.admit(may_probe=not shortened)
        except CircuitOpen as refused:
            return _unavailable(refused)
        outcome = NEUTRAL
        try:
            if not self._slots.acquire(timeout=self._slot_wait):
                return _unavailable(Saturated("no_slot"))
            try:
                reply, error = self._send(purpose, prepared, response_format, jpegs, limit)
            finally:
                self._slots.release()
            outcome = breaker_outcome(error)
            if shortened and outcome == FAILURE:
                outcome = NEUTRAL  # the caller's budget, not the provider, cut it short
            if error is None:
                return reply
            if isinstance(error, InvalidReply):
                return LLMHeld("llm_output_invalid")
            return _unavailable(error)
        finally:
            self.breaker.record(probe=probe, outcome=outcome)

    def _send(
        self,
        purpose: str,
        prepared: list[dict[str, str]],
        response_format: dict[str, Any] | None,
        jpegs: list[bytes],
        limit: CallLimit,
    ) -> tuple[str, Exception | None]:
        transport: Transport = self._state.llm_transport
        # A text-only call passes no images keyword, so transports that predate ADR-046 work.
        extra: dict[str, Any] = {"images": jpegs} if jpegs else {}
        token = CALL_LIMIT.set(limit)
        try:
            reply = transport.complete(
                purpose=purpose,
                model=self._model,
                messages=prepared,
                response_format=response_format,
                **extra,
            )
        except Exception as error:  # noqa: BLE001 - any failure of the provider holds
            return "", error
        finally:
            CALL_LIMIT.reset(token)
        return reply, None

    def _prepared(
        self,
        purpose: str,
        messages: Sequence[dict[str, str]],
        response_format: dict[str, Any] | None,
    ) -> list[dict[str, str]]:
        """Copies of well-formed messages. Anything else is a prompt we will not send."""
        if not isinstance(purpose, str) or purpose not in PURPOSES:
            raise LLMHeld("llm_prompt_blocked")
        if response_format is not None and (
            not isinstance(response_format, dict)
            or not isinstance(response_format.get("type"), str)
            or response_format["type"] not in RESPONSE_FORMATS
        ):
            raise LLMHeld("llm_prompt_blocked")
        if isinstance(messages, str | bytes) or not 0 < len(messages) <= MAX_MESSAGES:
            raise LLMHeld("llm_prompt_blocked")
        prepared: list[dict[str, str]] = []
        for message in messages:
            if (
                not isinstance(message, dict)
                or set(message) != {"role", "content"}
                or message["role"] not in ROLES
                or not isinstance(message["content"], str)
            ):
                raise LLMHeld("llm_prompt_blocked")
            prepared.append({"role": message["role"], "content": message["content"]})
        return prepared

    def _check_reply(self, reply: object, wants_json: bool) -> None:
        if not isinstance(reply, str) or not reply.strip():
            raise LLMHeld("llm_output_invalid")
        if self._blocked(reply):
            raise LLMHeld("llm_response_blocked")
        if not wants_json:
            return
        try:
            decoded = strict_json(reply)
        except ValueError:
            decoded = None
        if not isinstance(decoded, dict):
            raise LLMHeld("llm_output_invalid")
        # A value spelled with \u escapes only appears once decoded.
        if self._blocked(*_strings_in(decoded)):
            raise LLMHeld("llm_response_blocked")

    # -- embeddings --

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """One 384-number vector per checked text, in order. Raises LLMHeld."""
        held: LLMHeld | None = None
        checked: list[list[float]] = []
        started = 0.0
        with self._tracer.span(LLM_EMBED, stage="embedding", model=DIMENSIONS_MODEL) as span:
            try:
                started = self._clock()
                checked = self._embed(texts)
            except LLMHeld as raised:
                held = raised
            except Exception as error:  # fail closed
                held = _unavailable(error)
            duration_ms = _elapsed_ms(self._clock, started)
            _trace_outcome(span, held, duration_ms)
        if held is not None:
            _log_held("embedding", held, DIMENSIONS_MODEL)
            raise _bare(held)
        log_event("llm.embedded", stage="embedding", duration_ms=duration_ms)
        return checked

    def _embed(self, texts: Sequence[str]) -> list[list[float]]:
        if isinstance(texts, str | bytes) or not 0 < len(texts) <= MAX_EMBED_TEXTS:
            raise LLMHeld("vector_input_blocked")
        batch = list(texts)
        if not all(isinstance(text, str) for text in batch) or self._blocked(*batch):
            raise LLMHeld("vector_input_blocked")
        embedder: Embedder = self._state.embedder
        failure: LLMHeld | None = None
        try:
            vectors = embedder.embed(batch)
        except Exception as error:  # noqa: BLE001 - the model failing holds the stage
            failure = _unavailable(error)
        if failure is not None:
            raise failure
        return _checked_vectors(vectors, len(batch))

    # -- the check --

    def _blocked(self, *texts: str) -> bool:
        """True when any text holds something that looks like a clear value, a listed name
        word or a planted canary outside tokens. Which one is never reported: the stage is
        held either way."""
        return any(holds_clear_value(text) or self._tripwire.classes_in(text) for text in texts)


def _redacted_jpegs(purpose: str, images: object) -> list[bytes]:
    """The JPEG bytes of the redactor's images, or LLMHeld("image_not_redacted") for
    anything else: bytes, any other type, a stage other than damage, too many images.
    None and an empty list mean a text-only call.

    Only an exact list or tuple is accepted, and it is copied once before it is checked, so
    a subclass or a container that changes while it is read cannot show the check one
    thing and the transport another (review F03)."""
    if images is None:
        return []
    if not (type(images) is list or type(images) is tuple):
        raise LLMHeld("image_not_redacted")
    snapshot: tuple[object, ...] = tuple(images)
    if not snapshot:
        return []
    if purpose not in IMAGE_PURPOSES or len(snapshot) > MAX_IMAGES:
        raise LLMHeld("image_not_redacted")
    jpegs: list[bytes] = []
    for image in snapshot:
        if type(image) is not RedactedImage:
            raise LLMHeld("image_not_redacted")
        jpegs.append(image.jpeg)
    return jpegs


def _call_limit(purpose: str, budget_seconds: float | None) -> tuple[CallLimit, bool]:
    """The call's time limit and retries, and whether the caller's budget shortened it."""
    full = STAGE_TIMEOUT_SECONDS.get(purpose, OPENAI_TIMEOUT_SECONDS)
    retries = STAGE_RETRIES.get(purpose, OPENAI_MAX_RETRIES)
    if budget_seconds is not None and budget_seconds < full:
        return CallLimit(timeout=max(budget_seconds, 0.001), retries=0), True
    return CallLimit(timeout=full, retries=retries), False


def _unavailable(error: Exception) -> LLMHeld:
    held = LLMHeld("llm_unavailable")
    held.error_type = type(error).__name__
    return held


def _elapsed_ms(clock: Callable[[], float], started: float) -> int | None:
    """Milliseconds since `started`, or None when the clock fails: measuring never
    replaces the call's own result or hold."""
    try:
        return round((clock() - started) * 1000)
    except Exception:  # noqa: BLE001 - a broken clock only loses the duration
        return None


def _trace_outcome(span: Span, held: LLMHeld | None, duration_ms: int | None) -> None:
    """The call's outcome on its span: codes and the error's class name only."""
    span.set(outcome="held" if held else "completed")
    if duration_ms is not None:
        span.set(duration_ms=duration_ms)
    if held is not None:
        span.set(reason=held.reason)
        span.fail(held.error_type or type(held).__name__)


def _log_held(stage: str, held: LLMHeld, model: str) -> None:
    # A broken log must not replace the hold: the caller still gets LLMHeld(reason).
    with contextlib.suppress(Exception):
        _write_held(stage, held, model)


def _write_held(stage: str, held: LLMHeld, model: str) -> None:
    if held.error_type:
        log_event(
            "llm.held", stage=stage, reason=held.reason, model=model, error_type=held.error_type
        )
    else:
        log_event("llm.held", stage=stage, reason=held.reason, model=model)


def _format_texts(response_format: dict[str, Any] | None) -> list[str]:
    """The response format as the provider receives it, and every key and string in it as
    written (serialising escapes line breaks and control characters, which would hide a
    value from the check). A format that is not plain JSON is a request we will not send."""
    if response_format is None:
        return []
    serialised: str | None = None
    with contextlib.suppress(TypeError, ValueError, RecursionError):
        serialised = json.dumps(
            response_format, ensure_ascii=False, sort_keys=True, allow_nan=False
        )
    if serialised is None:  # held outside the handler, so the error is not kept
        raise LLMHeld("llm_prompt_blocked")
    return [serialised, *_strings_in(response_format)]


def _wants_json(response_format: dict[str, Any] | None) -> bool:
    return response_format is not None and response_format["type"] in JSON_FORMATS


def _strings_in(value: object) -> list[str]:
    """Every key and string value in decoded JSON, depth first."""
    found: list[str] = []
    stack = [value]
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            found.append(item)
        elif isinstance(item, dict):
            for key, inner in item.items():
                found.append(str(key))
                stack.append(inner)
        elif isinstance(item, list):
            stack.extend(item)
    return found


def _checked_vectors(vectors: object, count: int) -> list[list[float]]:
    if not isinstance(vectors, list) or len(vectors) != count:
        raise LLMHeld("llm_output_invalid")
    checked: list[list[float]] = []
    for vector in vectors:
        if (
            not isinstance(vector, list)
            or len(vector) != EMBEDDING_DIMENSIONS
            or not all(_is_number(x) for x in vector)
        ):
            raise LLMHeld("llm_output_invalid")
        numbers = [float(x) for x in vector]
        if not all(map(math.isfinite, numbers)):
            raise LLMHeld("llm_output_invalid")
        checked.append(numbers)
    return checked


def _is_number(value: object) -> bool:
    """A real number as an embedding model returns it (numpy floats included), not a bool
    or text that float() would also accept."""
    if isinstance(value, bool | str | bytes):
        return False
    try:
        float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError, OverflowError):
        return False
    return True


# --- default transports ---


class TransportUnavailable(RuntimeError):
    """No model is configured. Carries no data."""


class InvalidReply(RuntimeError):
    """The provider answered without a usable reply (no choice, no content, a refusal).
    Held as llm_output_invalid. Carries no data."""


# The SDK and its HTTP client log request options and URLs at DEBUG and INFO. One list,
# in app.observability, which app start applies too (ADR-093).
SDK_LOGGERS = QUIET_LOGGERS


def quiet_sdk_loggers() -> None:
    """Held again when a transport is built, in case something reset a level since."""
    quiet_third_party_loggers()


class UnavailableTransport:
    """The transport when no API key is configured: every call is held as llm_unavailable."""

    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None,
        images: list[bytes] | None = None,
    ) -> str:
        raise TransportUnavailable("no_model_configured")


class OpenAITransport:
    """OpenAI's chat completions API. The client is created on the first call."""

    def __init__(self, api_key: str) -> None:
        self.__api_key = api_key
        self._client: Any = None
        self._lock = threading.Lock()

    def __repr__(self) -> str:
        return "OpenAITransport()"

    def _get_client(self) -> Any:
        with self._lock:
            if self._client is None:
                import openai

                quiet_sdk_loggers()
                self._client = openai.OpenAI(
                    api_key=self.__api_key,
                    timeout=OPENAI_TIMEOUT_SECONDS,
                    max_retries=OPENAI_MAX_RETRIES,
                )
            return self._client

    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None,
        images: list[bytes] | None = None,
    ) -> str:
        sent: list[dict[str, Any]] = list(messages)
        if images:
            sent = _with_images(messages, images)
        options: dict[str, Any] = {"model": model, "messages": sent}
        if response_format is not None:
            options["response_format"] = response_format
        client = self._get_client()
        limit = CALL_LIMIT.get()
        if limit is not None:  # the gateway's limit for this call (ADR-148)
            client = client.with_options(timeout=limit.timeout, max_retries=limit.retries)
        raw = client.chat.completions.with_raw_response.create(**options)
        completion = raw.parse()
        # Before the reply is judged: an unusable reply was paid for too (ADR-108).
        _log_usage(purpose, model, completion, raw)
        choices = getattr(completion, "choices", None)
        if not choices:
            raise InvalidReply("no_choice")
        content = choices[0].message.content
        if not isinstance(content, str):
            raise InvalidReply("no_content")
        return content


def _log_usage(purpose: str, model: str, completion: object, raw: object) -> None:
    """The provider's token counts and the SDK's retry count for one call (ADR-108). Only
    a count gets into the log (app.observability); one that cannot be read is left out and
    never fails the call."""
    usage = _read(completion, "usage")
    details = _read(usage, "prompt_tokens_details")
    counts: dict[str, Any] = {
        field: value
        for field, value in (
            ("tokens_in", _read(usage, "prompt_tokens")),
            ("tokens_cached", _read(details, "cached_tokens")),
            ("tokens_out", _read(usage, "completion_tokens")),
            ("retries", _read(raw, "retries_taken")),
        )
        if value is not None
    }
    stage = purpose if purpose in PURPOSES else "unknown"
    with contextlib.suppress(Exception):
        log_event("llm.usage", stage=stage, model=model, **counts)


def _read(source: object, name: str) -> object:
    """An attribute of the provider's answer, or None when there is none to read."""
    with contextlib.suppress(Exception):
        return getattr(source, name, None)
    return None


def _with_images(messages: list[dict[str, str]], images: list[bytes]) -> list[dict[str, Any]]:
    """OpenAI's form of an image request: the last user message becomes content parts, its
    text first, then each JPEG as a base64 data URL (ADR-046)."""
    last_user = max(i for i, m in enumerate(messages) if m["role"] == "user")
    parts: list[dict[str, Any]] = [{"type": "text", "text": messages[last_user]["content"]}]
    for jpeg in images:
        url = "data:image/jpeg;base64," + base64.b64encode(jpeg).decode("ascii")
        parts.append({"type": "image_url", "image_url": {"url": url}})
    sent: list[dict[str, Any]] = [dict(m) for m in messages]
    sent[last_user] = {"role": "user", "content": parts}
    return sent


def default_transport() -> Transport:
    """OpenAI when OPENAI_API_KEY is set, otherwise a transport that holds every call."""
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    return OpenAITransport(api_key) if api_key else UnavailableTransport()


def install(state: Any) -> None:
    """Put the default transport, the lazy local embedder and the gateway on app.state
    (Starlette's State, hence Any). Loads no model and opens no connection."""
    from app.llm.embeddings import LocalEmbedder

    quiet_sdk_loggers()
    state.llm_transport = default_transport()
    state.embedder = LocalEmbedder()
    state.llm_gateway = LLMGateway(state, Tripwire.from_environment())
