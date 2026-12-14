"""The demo's local state: data/demo/ with its env file, database and token file.

The env file holds keys generated on this machine for the demo only (never real keys) and
is written with mode 0600. OPENAI_API_KEY is never written here: the owner sets it in the
shell that runs the API (scripts/demo/serve.py), and nothing in the demo reads its value.
"""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from cryptography.fernet import Fernet

ROOT = Path(__file__).resolve().parents[2]
DEMO_DIR = Path(os.environ.get("DEMO_DIR", str(ROOT / "data" / "demo")))
ENV_FILE = DEMO_DIR / "demo.env"
DB_FILE = DEMO_DIR / "demo.db"
TOKENS_FILE = DEMO_DIR / "tokens.json"

_KEYS = ("DATABASE_URL", "TOKEN_PEPPER", "VAULT_KEY", "DOCUMENT_KEY")


def _write_private(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text)


def ensure_env_file() -> None:
    """Create data/demo/demo.env once, with fresh local keys. An existing file is kept,
    so documents stored under its DOCUMENT_KEY stay readable across reseeds."""
    if ENV_FILE.exists():
        return
    values = {
        "DATABASE_URL": f"sqlite:///{DB_FILE}",
        "TOKEN_PEPPER": secrets.token_urlsafe(48),
        "VAULT_KEY": Fernet.generate_key().decode(),
        "DOCUMENT_KEY": Fernet.generate_key().decode(),
    }
    _write_private(ENV_FILE, "".join(f"{name}={value}\n" for name, value in values.items()))


def load_env() -> None:
    """Put the env file's values into os.environ, unless the shell already set them."""
    ensure_env_file()
    for line in ENV_FILE.read_text("utf-8").splitlines():
        name, _, value = line.partition("=")
        if name in _KEYS and value:
            os.environ.setdefault(name, value)


def write_tokens(text: str) -> None:
    _write_private(TOKENS_FILE, text)
