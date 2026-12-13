"""Domain errors. Each carries a short code for the API response, never a value."""

from __future__ import annotations


class DomainError(Exception):
    """`extra` adds fixed fields to the response body next to `detail` (the channel of a
    restricted document, ADR-072). Codes and fixed words only, never a value."""

    status_code = 400

    def __init__(self, code: str, extra: dict[str, str] | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.extra = dict(extra or {})

    def body(self) -> dict[str, str]:
        return {"detail": self.code, **self.extra}


class Unauthorized(DomainError):
    status_code = 401


class Forbidden(DomainError):
    status_code = 403


class NotFound(DomainError):
    status_code = 404


class Conflict(DomainError):
    status_code = 409


class BadRequest(DomainError):
    status_code = 400
