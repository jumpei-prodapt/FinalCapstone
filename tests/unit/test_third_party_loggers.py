"""Third-party loggers never quote a raw request URL (ADR-093, red line 1).

The HTTP clients log "HTTP Request: GET <url>" at INFO and the model SDK logs request
options at DEBUG. A URL can carry a raw path a caller typed, such as a claim URL with an
account number pasted in. The app holds these loggers at WARNING from start, whatever the
transport, and these tests fail when a library moves to a client the list does not name.
"""

from __future__ import annotations

import logging
import types
from collections.abc import Iterator

import pytest

from app.observability import QUIET_LOGGERS, configure_logging
from harness.leak_scan import LeakScanner
from tests.conftest import LogCapture
from tests.support.api import Api
from tests.support.forms import canary

SCANNER = LeakScanner.from_file()


def _http_modules(module: types.ModuleType) -> set[str]:
    """Top-level names of the httpx/httpcore-like packages a module imported."""
    return {
        value.__name__.split(".")[0]
        for value in vars(module).values()
        if isinstance(value, types.ModuleType)
        and value.__name__.split(".")[0].startswith(("httpx", "httpcore"))
    }


@pytest.fixture
def loud_loggers() -> Iterator[list[logging.Logger]]:
    """Every listed logger set to DEBUG, then put back as it was."""
    loggers = [logging.getLogger(name) for name in QUIET_LOGGERS]
    before = [logger.level for logger in loggers]
    for logger in loggers:
        logger.setLevel(logging.DEBUG)
    yield loggers
    for logger, level in zip(loggers, before, strict=True):
        logger.setLevel(level)


def test_app_start_quietens_the_http_and_sdk_loggers(loud_loggers: list[logging.Logger]) -> None:
    configure_logging()

    assert [logger.getEffectiveLevel() for logger in loud_loggers] == [logging.WARNING] * len(
        loud_loggers
    )
    assert logging.getLogger("uvicorn.access").disabled


def test_the_list_names_the_http_client_the_model_sdk_and_the_test_client_use() -> None:
    import openai._base_client
    import starlette.testclient

    used = _http_modules(openai._base_client) | _http_modules(starlette.testclient)
    assert used, "openai and the test client import an httpx-like client"
    assert used <= set(QUIET_LOGGERS), used - set(QUIET_LOGGERS)

    # And the connection pool each of those clients imports, which logs at DEBUG.
    pools: set[str] = set()
    for name in used:
        transport = __import__(f"{name}._transports.default", fromlist=["default"])
        pools |= _http_modules(transport)
    assert pools <= set(QUIET_LOGGERS), pools - set(QUIET_LOGGERS)


def test_a_raw_path_with_an_account_number_leaves_no_third_party_log_record(
    api: Api, log_capture: LogCapture
) -> None:
    """The regression PM review found: the test client's httpx2 logged the raw URL."""
    value = canary("financial.account")

    response = api.call("adj_a", "GET", f"/claims/{value}")

    assert response.status_code in (404, 422)
    listed = [
        r
        for r in log_capture.records
        if r.name.split(".")[0] in QUIET_LOGGERS or r.name.startswith("uvicorn.access")
    ]
    assert listed == [], sorted({r.name for r in listed})
    # Every record, the app's own and any other library's, is free of the value.
    assert SCANNER.scan_many(log_capture.texts()) == []
