"""Domain errors. Each carries a short code for the API response, never a value."""

from __future__ import annotations


class DomainError(Exception):
    status_code = 400

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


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
