"""Idempotency keys: a resent request returns the first result; a reused key with a
different body is refused.

A key belongs to one caller and one operation (the scope names both), so two users who
happen to pick the same key do not see each other's results. Neither the key nor the body
is stored: the key as a keyed MAC (a client may use an account or phone number as its key),
the body as a keyed fingerprint of its canonical form (money as integer paise).
"""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import BadRequest, Conflict
from app.models import IdempotencyRecord
from app.privacy.tokens import Tokenizer

_KEY_PATTERN = re.compile(r"^[A-Za-z0-9._:\-]{1,128}$")


def require_key(key: str | None) -> str:
    if key is None:
        raise BadRequest("idempotency_key_required")
    if not _KEY_PATTERN.match(key):
        raise BadRequest("idempotency_key_invalid")
    return key


def canonical(payload: Any) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()


class Request:
    """One idempotent request: its scope, the MAC of its key and the MAC of its body."""

    def __init__(self, tokenizer: Tokenizer, scope: str, key: str, body: Any) -> None:
        self.scope = scope
        self.key_mac = tokenizer.mac(f"idempotency-key\x1f{scope}\x1f{key}".encode())
        self.body_mac = tokenizer.mac(canonical(body))

    def lookup(self, session: Session) -> str | None:
        """The resource id of an earlier identical request, None if the key is new."""
        found = session.scalars(
            select(IdempotencyRecord).where(
                IdempotencyRecord.scope == self.scope, IdempotencyRecord.key == self.key_mac
            )
        ).first()
        if found is None:
            return None
        if found.request_mac != self.body_mac:
            raise Conflict("idempotency_key_reused_with_different_request")
        return found.resource_id

    def remember(self, session: Session, resource_id: str) -> None:
        session.add(
            IdempotencyRecord(
                scope=self.scope,
                key=self.key_mac,
                request_mac=self.body_mac,
                resource_id=resource_id,
            )
        )
        session.flush()
