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

This is the only module that may import an LLM SDK (tests/architecture).
"""

from __future__ import annotations

import json
import logging
import math
import os
import threading
import time
from collections.abc import Callable, Sequence
from typing import Any, Literal, Protocol, get_args

from app.llm.embeddings import DIMENSIONS, MODEL_VERSION
from app.llm.tripwire import Tripwire
from app.observability import log_event
from app.privacy.scan import holds_clear_value

HeldReason = Literal[
    "llm_prompt_blocked",
    "llm_response_blocked",
    "vector_input_blocked",
    "llm_unavailable",
    "llm_output_invalid",
]
HELD_REASONS: frozenset[str] = frozenset(get_args(HeldReason))

MODEL = "gpt-6-luna"  # ADR-010: every stage
EMBEDDING_DIMENSIONS = DIMENSIONS  # ADR-004
DIMENSIONS_MODEL = MODEL_VERSION  # logged with embedding holds (ADR-039)
# Stages that may call the model. The purpose reaches the transport and the logs, so it is
# a constant from this list, never caller text.
PURPOSES = frozenset({"extraction", "coverage", "damage", "summary", "copilot"})
ROLES = frozenset({"system", "user", "assistant"})
MAX_MESSAGES = 50
MAX_EMBED_TEXTS = 2_048
JSON_FORMATS = frozenset({"json_object", "json_schema"})
OPENAI_TIMEOUT_SECONDS = 60.0
OPENAI_MAX_RETRIES = 2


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


class Transport(Protocol):
    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None,
    ) -> str: ...


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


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
    ) -> None:
        self._state = state
        self._tripwire = tripwire
        self._model = model
        self._clock = clock

    def __repr__(self) -> str:
        return f"LLMGateway(model={self._model!r}, tripwire={self._tripwire!r})"

    # -- completion --

    def complete(
        self,
        *,
        purpose: str,
        messages: Sequence[dict[str, str]],
        response_format: dict[str, Any] | None = None,
    ) -> str:
        """The model's reply to checked messages, itself checked. JSON is required when
        response_format asks for it. Raises LLMHeld."""
        stage = purpose if purpose in PURPOSES else "unknown"
        started = self._clock()
        try:
            prepared = self._prepared(purpose, messages, response_format)
            format_text = _format_text(response_format)
            if self._blocked(*(m["content"] for m in prepared), format_text):
                raise LLMHeld("llm_prompt_blocked")
            transport: Transport = self._state.llm_transport
            try:
                reply = transport.complete(
                    purpose=purpose,
                    model=self._model,
                    messages=prepared,
                    response_format=response_format,
                )
            except InvalidReply:
                raise LLMHeld("llm_output_invalid") from None
            except Exception as error:  # noqa: BLE001 - any failure of the provider holds
                raise _unavailable(error) from None
            self._check_reply(reply, _wants_json(response_format))
        except LLMHeld as held:
            _log_held(stage, held, self._model)
            raise
        except Exception as error:  # fail closed: an error here is a hold, without its text
            log_event(
                "llm.held",
                stage=stage,
                reason="llm_unavailable",
                error_type=type(error).__name__,
            )
            raise LLMHeld("llm_unavailable") from None
        log_event(
            "llm.completed",
            stage=stage,
            model=self._model,
            duration_ms=round((self._clock() - started) * 1000),
        )
        return reply

    def _prepared(
        self,
        purpose: str,
        messages: Sequence[dict[str, str]],
        response_format: dict[str, Any] | None,
    ) -> list[dict[str, str]]:
        """Copies of well-formed messages. Anything else is a prompt we will not send."""
        if purpose not in PURPOSES:
            raise LLMHeld("llm_prompt_blocked")
        if response_format is not None and not isinstance(response_format, dict):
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
            decoded = json.loads(reply)
        except ValueError:
            raise LLMHeld("llm_output_invalid") from None
        if not isinstance(decoded, dict):
            raise LLMHeld("llm_output_invalid")
        # A value spelled with \u escapes only appears once decoded.
        if self._blocked(*_strings_in(decoded)):
            raise LLMHeld("llm_response_blocked")

    # -- embeddings --

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        """One 384-number vector per checked text, in order. Raises LLMHeld."""
        started = self._clock()
        try:
            if isinstance(texts, str | bytes) or not 0 < len(texts) <= MAX_EMBED_TEXTS:
                raise LLMHeld("vector_input_blocked")
            batch = list(texts)
            if not all(isinstance(text, str) for text in batch) or self._blocked(*batch):
                raise LLMHeld("vector_input_blocked")
            embedder: Embedder = self._state.embedder
            try:
                vectors = embedder.embed(batch)
            except Exception as error:  # noqa: BLE001 - the model failing holds the stage
                raise _unavailable(error) from None
            checked = _checked_vectors(vectors, len(batch))
        except LLMHeld as held:
            _log_held("embedding", held, DIMENSIONS_MODEL)
            raise
        except Exception as error:  # fail closed
            log_event(
                "llm.held",
                stage="embedding",
                reason="llm_unavailable",
                error_type=type(error).__name__,
            )
            raise LLMHeld("llm_unavailable") from None
        log_event(
            "llm.embedded",
            stage="embedding",
            duration_ms=round((self._clock() - started) * 1000),
        )
        return checked

    # -- the check --

    def _blocked(self, *texts: str) -> bool:
        """True when any text holds something that looks like a clear value, a listed name
        word or a planted canary outside tokens. Which one is never reported: the stage is
        held either way."""
        return any(holds_clear_value(text) or self._tripwire.classes_in(text) for text in texts)


def _unavailable(error: Exception) -> LLMHeld:
    held = LLMHeld("llm_unavailable")
    held.error_type = type(error).__name__
    return held


def _log_held(stage: str, held: LLMHeld, model: str) -> None:
    if held.error_type:
        log_event(
            "llm.held", stage=stage, reason=held.reason, model=model, error_type=held.error_type
        )
    else:
        log_event("llm.held", stage=stage, reason=held.reason, model=model)


def _format_text(response_format: dict[str, Any] | None) -> str:
    """The response format as the provider receives it, for the check. A format that is not
    plain JSON is a request we will not send."""
    if response_format is None:
        return ""
    try:
        return json.dumps(response_format, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        raise LLMHeld("llm_prompt_blocked") from None


def _wants_json(response_format: dict[str, Any] | None) -> bool:
    return response_format is not None and response_format.get("type") in JSON_FORMATS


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
        try:
            numbers = [float(x) for x in vector]
        except (TypeError, ValueError):
            raise LLMHeld("llm_output_invalid") from None
        if len(numbers) != EMBEDDING_DIMENSIONS or not all(map(math.isfinite, numbers)):
            raise LLMHeld("llm_output_invalid")
        checked.append(numbers)
    return checked


# --- default transports ---


class TransportUnavailable(RuntimeError):
    """No model is configured. Carries no data."""


class InvalidReply(RuntimeError):
    """The provider answered without a usable reply (no choice, no content, a refusal).
    Held as llm_output_invalid. Carries no data."""


SDK_LOGGERS = ("openai", "httpx", "httpcore")


def quiet_sdk_loggers() -> None:
    """The SDK and its HTTP client log request options and URLs at DEBUG and INFO."""
    for name in SDK_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


class UnavailableTransport:
    """The transport when no API key is configured: every call is held as llm_unavailable."""

    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None,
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
    ) -> str:
        options: dict[str, Any] = {"model": model, "messages": messages}
        if response_format is not None:
            options["response_format"] = response_format
        completion = self._get_client().chat.completions.create(**options)
        choices = getattr(completion, "choices", None)
        if not choices:
            raise InvalidReply("no_choice")
        content = choices[0].message.content
        if not isinstance(content, str):
            raise InvalidReply("no_content")
        return content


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
