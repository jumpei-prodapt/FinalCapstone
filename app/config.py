"""Runtime settings. Secrets come from the environment and never appear in repr or logs."""

from __future__ import annotations

import base64
import binascii
import os
from dataclasses import dataclass, field

from cryptography.fernet import Fernet

_MIN_PEPPER_LENGTH = 32


@dataclass(frozen=True)
class Settings:
    database_url: str = field(repr=False)
    token_pepper: str = field(repr=False)
    vault_key: str = field(repr=False)
    # Encrypts document originals (ADR-026): separate from the vault key, so a stolen vault
    # key does not open documents. from_env requires it. Built in code without one (tests),
    # a fresh random key is used: originals then cannot be read after a restart, which
    # fails closed (nothing is readable), never open.
    document_key: str = field(default="", repr=False)

    def __post_init__(self) -> None:
        missing = [
            name
            for name in ("database_url", "token_pepper", "vault_key")
            if not getattr(self, name)
        ]
        if missing:
            raise ValueError(f"missing required settings: {', '.join(missing)}")
        if len(self.token_pepper) < _MIN_PEPPER_LENGTH:
            raise ValueError(f"token_pepper must be at least {_MIN_PEPPER_LENGTH} characters")
        if not self.document_key:
            object.__setattr__(self, "document_key", Fernet.generate_key().decode())
        # Compare the keys Fernet will use, not their spelling (review F10): the same key
        # with padding or a trailing newline is the same key.
        if _fernet_key_bytes("document_key", self.document_key) == _fernet_key_bytes(
            "vault_key", self.vault_key
        ):
            raise ValueError("document_key must differ from vault_key")

    @classmethod
    def from_env(cls) -> Settings:
        """Fail closed: the service does not start without its keys."""
        names = {
            "database_url": "DATABASE_URL",
            # An environment variable name, not a secret value.
            "token_pepper": "TOKEN_PEPPER",  # nosec B105
            "vault_key": "VAULT_KEY",
            "document_key": "DOCUMENT_KEY",
        }
        missing = [env for env in names.values() if not os.environ.get(env)]
        if missing:
            raise RuntimeError(f"missing environment variables: {', '.join(missing)}")
        return cls(**{attr: os.environ[env] for attr, env in names.items()})


def _fernet_key_bytes(name: str, value: str) -> bytes:
    """The 32 key bytes of a Fernet key, accepted only in its canonical spelling. The
    error names the setting, never the value."""
    try:
        raw = base64.urlsafe_b64decode(value.encode("ascii"))
        Fernet(value.encode("ascii"))
    except (binascii.Error, ValueError, UnicodeEncodeError):
        raise ValueError(f"{name} is not a valid Fernet key") from None
    if len(raw) != 32 or base64.urlsafe_b64encode(raw).decode("ascii") != value:
        raise ValueError(f"{name} is not a valid Fernet key")
    return raw
