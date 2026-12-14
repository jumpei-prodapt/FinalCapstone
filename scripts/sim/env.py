"""A fresh app on a temporary database, built as tests/conftest.py builds it, for the
simulations to drive in process: fake model and embedder behind the gateway, staff users
signed in, every log record kept so the run can be scanned for clear values."""

from __future__ import annotations

import logging
import secrets
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient

from harness.leak_scan import LeakScanner

ROOT = Path(__file__).resolve().parents[2]


class Records(logging.Handler):
    """Keeps every attribute of every record (as tests/conftest.py's LogCapture does)."""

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
            except Exception as exc:  # noqa: BLE001 - a broken format is itself worth seeing
                text += f" message-error={type(exc).__name__}"
            out.append((f"log:{record.name}", text))
        return out

    def events(self) -> list[str]:
        return [str(getattr(r, "event", r.msg)) for r in self.records]


@contextmanager
def captured_logs() -> Iterator[Records]:
    handler = Records()
    root = logging.getLogger()
    previous = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    try:
        yield handler
    finally:
        root.removeHandler(handler)
        root.setLevel(previous)


def settings(database_url: str | None = None, directory: Path | None = None):  # noqa: ANN201
    from app.config import Settings

    if database_url is None:
        if directory is None:
            raise ValueError("a database URL or a directory for SQLite")
        database_url = f"sqlite:///{directory / 'sim.db'}"
    return Settings(
        database_url=database_url,
        token_pepper=secrets.token_urlsafe(32),
        vault_key=Fernet.generate_key().decode(),
    )


def fresh_app(database_url: str | None = None, directory: Path | None = None) -> FastAPI:
    from app.main import create_app
    from app.models import Base
    from tests.support.llm import FakeEmbedder, FakeLLM

    application = create_app(settings(database_url, directory))
    db = application.state.db
    Base.metadata.drop_all(db.engine)
    Base.metadata.create_all(db.engine)
    application.state.llm_transport = FakeLLM()
    application.state.embedder = FakeEmbedder()
    return application


@dataclass
class Env:
    app: FastAPI
    api: object  # tests.support.api.Api
    logs: Records


@contextmanager
def environment(database_url: str | None = None) -> Iterator[Env]:
    """An app on a temporary SQLite file (or the database named), signed-in staff, logs
    captured."""
    from app import users
    from tests.support.api import STAFF, Api

    with tempfile.TemporaryDirectory() as directory, captured_logs() as logs:
        application = fresh_app(database_url, Path(directory))
        db = application.state.db
        client = TestClient(application, raise_server_exceptions=False)
        tokens = {name: users.create_user(db, name, role) for name, role in STAFF.items()}
        try:
            yield Env(application, Api(client, tokens), logs)
        finally:
            db.engine.dispose()


def leak_classes(items: list[tuple[str, str]]) -> list[str]:
    """The data classes of canary values found in the texts: never the values."""
    scanner = LeakScanner.from_file()
    return sorted(
        {f"{hit.data_class}@{hit.where.split(':')[0]}" for hit in scanner.scan_many(items)}
    )
