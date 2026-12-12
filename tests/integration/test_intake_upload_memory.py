"""ADR-037: an upload is read only into memory, after authentication, within a limit.

Any temporary file created during a request fails the test: Starlette's spooled file,
and the tempfile functions it or anything else could use. A positive control shows that
FastAPI's own form parsing does create one for a file above 1 MiB.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated, Any

import pytest
import starlette.formparsers
from fastapi import FastAPI, File, UploadFile
from fastapi.testclient import TestClient

from app.intake.multipart import MAX_BODY_BYTES
from tests.support import documents
from tests.support.api import Api

TWO_MIB_TRANSCRIPT = b"Caller: the rear bumper is damaged.\n" * (2 * 1024 * 1024 // 36)


@pytest.fixture
def temp_files(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Records every attempt to create a temporary file, and refuses it."""
    made: list[str] = []

    def refuse(name: str) -> Any:
        def make(*_args: object, **_kwargs: object) -> Any:
            made.append(name)
            raise AssertionError(f"{name} created during an upload")

        return make

    import tempfile

    for name in ("SpooledTemporaryFile", "NamedTemporaryFile", "TemporaryFile", "mkstemp"):
        monkeypatch.setattr(tempfile, name, refuse(name))
    monkeypatch.setattr(starlette.formparsers, "SpooledTemporaryFile", refuse("spooled"))
    yield made


def test_positive_control_fastapi_form_parsing_spools_a_large_file(
    temp_files: list[str],
) -> None:
    app = FastAPI()

    @app.post("/form")
    def form(file: Annotated[UploadFile, File()]) -> dict[str, int]:
        return {"size": len(file.file.read())}

    TestClient(app, raise_server_exceptions=False).post(
        "/form", files={"file": ("a.txt", TWO_MIB_TRANSCRIPT, "text/plain")}
    )
    assert temp_files, "FastAPI's parser made a temporary file"


def test_an_upload_above_one_mib_creates_no_temporary_file(api: Api, temp_files: list[str]) -> None:
    response = api.upload("transcript", "call.txt", TWO_MIB_TRANSCRIPT, documents.TEXT)

    assert response.status_code == 201, response.status_code
    assert temp_files == []


def test_an_unauthenticated_upload_is_refused_before_its_body_is_read(
    api: Api, temp_files: list[str]
) -> None:
    response = api.client.post(
        "/intake/documents",
        data={"kind": "transcript"},
        files={"file": ("call.txt", TWO_MIB_TRANSCRIPT, documents.TEXT)},
        headers={"Idempotency-Key": "k-anon"},
    )
    assert response.status_code == 401
    assert temp_files == []


def test_an_upload_above_the_limit_is_refused(api: Api, temp_files: list[str]) -> None:
    too_big = b"x" * (MAX_BODY_BYTES + 1)
    response = api.upload("transcript", "call.txt", too_big, documents.TEXT)
    assert response.status_code == 413
    assert response.json() == {"detail": "upload_too_large"}
    assert temp_files == []


@pytest.mark.parametrize(
    ("data", "detail"),
    [
        ({"kind": "photo", "colour": "red"}, "exactly_one_file_and_kind"),
        ({}, "exactly_one_file_and_kind"),
    ],
)
def test_unexpected_or_missing_fields_are_refused(
    api: Api, data: dict[str, str], detail: str
) -> None:
    response = api.client.post(
        "/intake/documents",
        data=data,
        files={"file": ("a.jpg", documents.damage_photo(1), documents.JPEG)},
        headers={"Authorization": f"Bearer {api.tokens['intake']}", "Idempotency-Key": "k-f"},
    )
    assert response.status_code == 422
    assert response.json() == {"detail": detail}


def test_a_json_body_is_not_an_upload(api: Api) -> None:
    response = api.client.post(
        "/intake/documents",
        json={"kind": "photo"},
        headers={"Authorization": f"Bearer {api.tokens['intake']}", "Idempotency-Key": "k-j"},
    )
    assert response.status_code == 422
    assert response.json() == {"detail": "multipart_required"}
