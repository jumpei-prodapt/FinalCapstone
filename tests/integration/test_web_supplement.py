"""Additional documents use the API as the signed-in user. Only the API decides."""

import httpx
import pytest

from tests.integration.test_web_ui import fake_web
from web.core import new_key

PATH = "/claims/CL-60104/supplement"


def test_supplement_forwards_a_neutral_filename_and_reassesses_in_order() -> None:
    key = new_key()

    def answer(request: httpx.Request) -> httpx.Response:
        assert request.headers["authorization"] == "Bearer token-adj_a"
        if request.url.path == "/intake/documents":
            assert request.headers["idempotency-key"] == key
            assert b'filename="additional.pdf"' in request.content
            assert b"private-name" not in request.content
            assert b"CL-60104" in request.content
        return httpx.Response(200, json={"status": "completed"})

    web = fake_web(answer)
    web.act_as("adj_a")
    result = web.client.post(
        PATH,
        headers={"X-CSRF-Token": web.csrf()},
        data={"idempotency_key": key},
        files={"file": ("private-name.pdf", b"%PDF-1.7", "application/pdf")},
    )
    assert result.headers["hx-redirect"] == "/claims/CL-60104?tab=assessment"
    assert web.api_posts() == [
        "/intake/documents",
        "/claims/CL-60104/extraction",
        "/claims/CL-60104/coverage",
        "/claims/CL-60104/fraud-check",
        "/claims/CL-60104/recommendation",
    ]


@pytest.mark.parametrize(
    ("csrf", "content", "status"),
    [(False, b"%PDF-1", 403), (True, b"invalid", 415), (True, b"x" * 1050000, 413)],
)
def test_invalid_supplement_never_reaches_api(csrf: bool, content: bytes, status: int) -> None:
    web = fake_web(lambda _: httpx.Response(200, json={}))
    web.act_as("adj_a")
    result = web.client.post(
        PATH,
        headers={"X-CSRF-Token": web.csrf()} if csrf else {},
        data={"idempotency_key": new_key()},
        files={"file": ("upload.pdf", content, "application/pdf")},
    )
    assert result.status_code == status
    assert not web.api_posts()
