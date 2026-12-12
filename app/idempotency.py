"""Idempotency keys: a resent request returns the first result; a reused key with a
different body is refused. The request fingerprint is a keyed MAC, never the body."""

from __future__ import annotations

import json
import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import BadRequest, Conflict
from app.models import IdempotencyRecord

_KEY_PATTERN = re.compile(r"^[A-Za-z0-9._:\-]{1,128}$")


def require_key(key: str | None) -> str:
    if key is None:
        raise BadRequest("idempotency_key_required")
    if not _KEY_PATTERN.match(key):
        raise BadRequest("idempotency_key_invalid")
    return key


def canonical(payload: Any) -> bytes:
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str).encode()


def lookup(session: Session, scope: str, key: str, request_mac: str) -> str | None:
    """The resource id of an earlier identical request, None if the key is new."""
    found = session.scalars(
        select(IdempotencyRecord).where(
            IdempotencyRecord.scope == scope, IdempotencyRecord.key == key
        )
    ).first()
    if found is None:
        return None
    if found.request_mac != request_mac:
        raise Conflict("idempotency_key_reused_with_different_request")
    return found.resource_id


def remember(session: Session, scope: str, key: str, request_mac: str, resource_id: str) -> None:
    session.add(
        IdempotencyRecord(scope=scope, key=key, request_mac=request_mac, resource_id=resource_id)
    )
    session.flush()
