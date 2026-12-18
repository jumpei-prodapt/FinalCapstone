"""The demo's local state: data/demo/ with its env file, database and token file.

The env file holds keys generated on this machine for the demo only (never real keys) and
is written with mode 0600. TOKEN_PEPPER is the exception: a fixed, published test value
(ADR-172), so the demo's tokens, and therefore the prompts the seed replays recorded model
replies for (scripts/demo/recorded.py), are the same on every machine. The vault and
document keys stay random: the clear values remain encrypted. Never put real data in a
demo state. OPENAI_API_KEY is never written here: the owner sets it in the
shell that runs the API (scripts/demo/serve.py), and nothing in the demo reads its value.

Every function takes an optional directory, so a second demo state (the automatic demo walk
of scripts/demo/walk.py) can live beside the one a running demo uses.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[2]
DEMO_DIR = Path(os.environ.get("DEMO_DIR", str(ROOT / "data" / "demo")))
ENV_FILE = DEMO_DIR / "demo.env"
DB_FILE = DEMO_DIR / "demo.db"
TOKENS_FILE = DEMO_DIR / "tokens.json"

_KEYS = ("DATABASE_URL", "TOKEN_PEPPER", "VAULT_KEY", "DOCUMENT_KEY")
# A test value, not a secret: it only makes the demo's tokens reproducible (ADR-172).
DEMO_TOKEN_PEPPER = "demo-flow-pepper-published-not-a-secret-v1"  # noqa: S105


@dataclass(frozen=True)
class DemoPaths:
    """The files of one demo state directory."""

    directory: Path

    @property
    def env_file(self) -> Path:
        return self.directory / "demo.env"

    @property
    def db_file(self) -> Path:
        return self.directory / "demo.db"

    @property
    def tokens_file(self) -> Path:
        return self.directory / "tokens.json"

    @property
    def originals(self) -> Path:
        """Each claim's input exactly as the seed sent it, values in clear (git-ignored)."""
        return self.directory / "originals"


def paths(directory: Path | None = None) -> DemoPaths:
    return DemoPaths(DEMO_DIR if directory is None else Path(directory).resolve())


def _write_private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)


def ensure_env_file(directory: Path | None = None) -> None:
    """Create demo.env once, with fresh local keys. An existing file is kept, so documents
    stored under its DOCUMENT_KEY stay readable across reseeds."""
    where = paths(directory)
    if where.env_file.exists():
        return
    values = {
        "DATABASE_URL": f"sqlite:///{where.db_file}",
        "TOKEN_PEPPER": DEMO_TOKEN_PEPPER,
        "VAULT_KEY": Fernet.generate_key().decode(),
        "DOCUMENT_KEY": Fernet.generate_key().decode(),
    }
    _write_private(where.env_file, "".join(f"{name}={value}\n" for name, value in values.items()))


def pin_token_pepper(directory: Path | None = None) -> None:
    """Set the env file's TOKEN_PEPPER to the demo's fixed value. The seed calls this before
    it starts from an empty database, so an env file written before ADR-172 is updated;
    the other keys are kept."""
    ensure_env_file(directory)
    where = paths(directory)
    lines = where.env_file.read_text("utf-8").splitlines()
    pinned = [
        f"TOKEN_PEPPER={DEMO_TOKEN_PEPPER}" if line.startswith("TOKEN_PEPPER=") else line
        for line in lines
    ]
    if pinned != lines:
        _write_private(where.env_file, "".join(f"{line}\n" for line in pinned))


def env_values(directory: Path | None = None) -> dict[str, str]:
    """The env file's settings (created if missing), without touching os.environ."""
    ensure_env_file(directory)
    values: dict[str, str] = {}
    for line in paths(directory).env_file.read_text("utf-8").splitlines():
        name, _, value = line.partition("=")
        if name in _KEYS and value:
            values[name] = value
    return values


def load_env(directory: Path | None = None) -> None:
    """Put the env file's values into os.environ, unless the shell already set them."""
    for name, value in env_values(directory).items():
        os.environ.setdefault(name, value)


def write_tokens(text: str, directory: Path | None = None) -> None:
    _write_private(paths(directory).tokens_file, text)
