"""Shared fixtures. Protected: implementation work does not change how tests run.

The suite runs on SQLite by default (make check). With TEST_DATABASE_URL set it runs on
PostgreSQL instead (make check-pg, CI). Each test gets a fresh schema and fresh keys.

No test reaches a real model (ADR-003): every app gets a recording fake transport and a
fake embedder behind the LLM gateway, and the OpenAI key is removed from the environment.
"""

from __future__ import annotations

import logging
import os
import secrets
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING

import pytest
from cryptography.fernet import Fernet

if TYPE_CHECKING:  # app/ is imported lazily so the harness self-tests run without it
    from fastapi import FastAPI

    from app.config import Settings
    from app.db import Database
    from tests.support.api import Api
    from tests.support.llm import FakeEmbedder, FakeLLM


@pytest.fixture
def database_url(tmp_path: Path, request: pytest.FixtureRequest) -> str:
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        return url
    if request.node.get_closest_marker("postgres"):
        pytest.fail("This test needs PostgreSQL: set TEST_DATABASE_URL (make db-up, make check-pg)")
    return f"sqlite:///{tmp_path / 'test.db'}"


@pytest.fixture
def settings(database_url: str) -> Settings:
    from app.config import Settings

    return Settings(
        database_url=database_url,
        token_pepper=secrets.token_urlsafe(32),
        vault_key=Fernet.generate_key().decode(),
    )


@pytest.fixture(autouse=True)
def _no_real_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    """The real OpenAI API is for the evaluation and the load test only (ADR-010)."""
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)


@pytest.fixture
def app(settings: Settings) -> Iterator[FastAPI]:
    from app.main import create_app
    from app.models import Base
    from tests.support.llm import FakeEmbedder, FakeLLM

    application = create_app(settings)
    db: Database = application.state.db
    Base.metadata.drop_all(db.engine)
    Base.metadata.create_all(db.engine)
    # The gateway reads these on every call (ADR-003); its checks run in front of them.
    application.state.llm_transport = FakeLLM()
    application.state.embedder = FakeEmbedder()
    yield application
    db.engine.dispose()


@pytest.fixture
def fake_llm(app: FastAPI) -> FakeLLM:
    """The model behind the gateway: records every request, answers from a test's script."""
    transport: FakeLLM = app.state.llm_transport
    return transport


@pytest.fixture
def fake_embedder(app: FastAPI) -> FakeEmbedder:
    """The embedding model behind the gateway: records every text it is asked to embed."""
    embedder: FakeEmbedder = app.state.embedder
    return embedder


@pytest.fixture
def db(app: FastAPI) -> Database:
    database: Database = app.state.db
    return database


@pytest.fixture
def api(app: FastAPI, db: Database) -> Api:
    from fastapi.testclient import TestClient

    from app import users
    from tests.support.api import STAFF, Api

    client = TestClient(app, raise_server_exceptions=False)
    tokens = {name: users.create_user(db, name, role) for name, role in STAFF.items()}
    return Api(client, tokens)


class LogCapture(logging.Handler):
    """Keeps every attribute of every record, which is stricter than any formatter."""

    def __init__(self) -> None:
        super().__init__(level=logging.DEBUG)
        self.records: list[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)

    def texts(self) -> list[tuple[str, str]]:
        out = []
        for record in self.records:
            text = " ".join(f"{key}={value!r}" for key, value in vars(record).items())
            try:
                text += " message=" + record.getMessage()
            except Exception as exc:  # a broken format string is itself worth seeing
                text += f" message-error={exc!r}"
            out.append((f"log:{record.name}", text))
        return out

    def event_names(self) -> list[str]:
        return [str(getattr(r, "event", r.msg)) for r in self.records]


@pytest.fixture
def log_capture() -> Iterator[LogCapture]:
    handler = LogCapture()
    root = logging.getLogger()
    previous = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    yield handler
    root.removeHandler(handler)
    root.setLevel(previous)
