"""Logging that cannot carry free-form data.

log_event is the only sanctioned way for app code to log. It keeps allow-listed fields
whose values are plain scalars and records which fields it dropped, never their values.
The architecture test forbids other logger calls with data in app/.
"""

from __future__ import annotations

import json
import logging
from decimal import Decimal

_logger = logging.getLogger("app")

ALLOWED_FIELDS = frozenset(
    {
        "claim_id",
        "payment_id",
        "case_id",
        "recommendation_id",
        "request_id",
        "actor",
        "role",
        "stage",
        "status",
        "outcome",
        "reason",
        "required_role",
        "error_type",
        "method",
        "route",
        "status_code",
        "duration_ms",
        "model",
        "prompt_version",
        "index_version",
        "tokens_in",
        "tokens_out",
        "tokens_cached",
        "retries",
        "cost_inr",
    }
)
_SCALARS = (str, int, float, bool, Decimal)
_MAX_VALUE_LENGTH = 80
# Counts take a plain whole number and nothing else (ADR-108). The limit is far above any
# model call and below the length of a phone, account or ID number.
_COUNT_FIELDS = frozenset({"tokens_in", "tokens_out", "tokens_cached", "retries"})
MAX_COUNT = 10_000_000


def _allowed(name: str, value: object) -> bool:
    if name in _COUNT_FIELDS:
        return type(value) is int and 0 <= value <= MAX_COUNT
    return name in ALLOWED_FIELDS and isinstance(value, _SCALARS)


def log_event(event: str, level: int = logging.INFO, **fields: object) -> None:
    safe: dict[str, str | int | float | bool] = {}
    dropped: list[str] = []
    for name, value in fields.items():
        # The second test only narrows the type: _allowed already takes scalars alone.
        if _allowed(name, value) and isinstance(value, _SCALARS):
            safe[name] = (
                str(value)[:_MAX_VALUE_LENGTH] if isinstance(value, str | Decimal) else value
            )
        else:
            dropped.append(name)
    # The allow-listed fields also sit on the record itself (record.reason), so handlers
    # and tests read them directly; none of their names is a LogRecord attribute.
    extra = {**safe, "event": event, "fields": safe, "dropped_fields": sorted(dropped)}
    # A record built here, not a logger.info(...) call: the message is the constant event
    # name and data travels only in the filtered fields above.
    record = _logger.makeRecord(_logger.name, level, __file__, 0, event, (), None, extra=extra)
    if _logger.isEnabledFor(level):
        _logger.handle(record)


class JsonFormatter(logging.Formatter):
    """One JSON object per line with the event name and its allow-listed fields."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "event": getattr(record, "event", "non_app_log"),
            **getattr(record, "fields", {}),
        }
        dropped = getattr(record, "dropped_fields", None)
        if dropped:
            payload["dropped_fields"] = dropped
        return json.dumps(payload, separators=(",", ":"))


# Server access logs print the raw request path, which a caller controls (a pasted account
# number in a claim URL, say). The app logs each request itself as "http.request" with the
# route template instead (app.main), so these loggers are switched off.
_RAW_PATH_LOGGERS = ("uvicorn.access",)

# HTTP clients and the model SDK log request URLs at INFO and request options at DEBUG; a
# URL can carry a raw path (a claim URL with a pasted account number). They are held at
# WARNING from app start, whatever the transport (ADR-093). httpx2 and httpcore2 are the
# renamed packages that openai 3.x and Starlette's TestClient import; the old names stay
# for any library still on them. tests/unit/test_third_party_loggers.py fails when openai
# or the test client moves to a client this list does not name.
QUIET_LOGGERS = ("openai", "httpx", "httpx2", "httpcore", "httpcore2")


def quiet_third_party_loggers() -> None:
    """Hold the third-party loggers that can quote a URL or a request at WARNING. Their
    child loggers inherit the level."""
    for name in _RAW_PATH_LOGGERS:
        logging.getLogger(name).disabled = True
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


def configure_logging(level: int = logging.INFO) -> None:
    """Send app events to stderr as JSON. Records still propagate to the root logger.
    Third-party loggers that can quote a raw URL are quietened first (ADR-093)."""
    quiet_third_party_loggers()
    if not any(isinstance(h.formatter, JsonFormatter) for h in _logger.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonFormatter())
        _logger.addHandler(handler)
    _logger.setLevel(level)
