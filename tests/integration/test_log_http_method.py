"""The request method is the caller's text: the access log keeps only known methods."""

from tests.conftest import LogCapture
from tests.support.api import Api

MARKER = "MARKER7Q3ZX"


def _http_methods(log_capture: LogCapture) -> list[object]:
    return [
        getattr(r, "method", None)
        for r in log_capture.records
        if getattr(r, "event", None) == "http.request"
    ]


def test_unknown_method_is_logged_as_other(api: Api, log_capture: LogCapture) -> None:
    api.client.request(MARKER, "/claims")

    assert all(MARKER not in text for _, text in log_capture.texts())
    assert _http_methods(log_capture) == ["other"]


def test_known_method_is_logged_as_is(api: Api, log_capture: LogCapture) -> None:
    api.client.request("GET", "/claims")

    assert _http_methods(log_capture) == ["GET"]
