"""Runtime settings. Secrets come from the environment and never appear in repr or logs."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

_MIN_PEPPER_LENGTH = 32


@dataclass(frozen=True)
class Settings:
    database_url: str = field(repr=False)
    token_pepper: str = field(repr=False)
    vault_key: str = field(repr=False)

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

    @classmethod
    def from_env(cls) -> Settings:
        """Fail closed: the service does not start without its keys."""
        names = {
            "database_url": "DATABASE_URL",
            # An environment variable name, not a secret value.
            "token_pepper": "TOKEN_PEPPER",  # nosec B105
            "vault_key": "VAULT_KEY",
        }
        missing = [env for env in names.values() if not os.environ.get(env)]
        if missing:
            raise RuntimeError(f"missing environment variables: {', '.join(missing)}")
        return cls(**{attr: os.environ[env] for attr, env in names.items()})
