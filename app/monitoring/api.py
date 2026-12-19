"""GET /monitoring/ai (ADR-127): the AI monitoring report of a time window, for operations.

Who may read it is decided here, before anything is read: the claims manager, who owns
operations and can pause fast-track (docs/ai-monitoring-alerts.md), and the read-only
`ai_ops` role, which has no claim, payout, payee, reveal or security-event right
(ADR-152). Anyone else gets 403 `role` with an audit row (`monitoring.view`, denied); an
allowed read is audited as `monitoring.viewed`. The report holds counts, rates, durations,
token counts, ₹ amounts, reason codes and bin shares only; no claim id, actor or value of
any claim.

The window is [since, until), UTC. Without `since`, it is the `hours` before `until`
(default: the last 24 hours up to now). A window may span at most MAX_WINDOW_DAYS.
Annotations are evaluated at definition time (no `from __future__ import annotations`), so
the dependency aliases made inside install() resolve, as in app/workbench_api.py.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Query, Request

from app import audit
from app.db import Database
from app.domain import Role
from app.errors import BadRequest, Forbidden
from app.models import User
from app.monitoring import claims, metrics
from app.observability import log_event

# The claims manager decides the business response; ai_ops watches the model (ADR-152).
MONITORING_VIEW_ROLES = frozenset({Role.CLAIMS_MANAGER, Role.AI_OPS})
# The claims operations report (ADR-179): the claims manager only. ai_ops watches the model
# and reads no claim id (ADR-152); this report lists the claim ids of what waits longest.
CLAIMS_MONITORING_VIEW_ROLES = frozenset({Role.CLAIMS_MANAGER})
MAX_WINDOW_DAYS = 400


def _utc(moment: datetime) -> datetime:
    return moment.replace(tzinfo=UTC) if moment.tzinfo is None else moment.astimezone(UTC)


def window(
    since: datetime | None, until: datetime | None, hours: int, now: datetime | None = None
) -> tuple[datetime, datetime]:
    end = _utc(until) if until is not None else (now or datetime.now(UTC))
    start = _utc(since) if since is not None else end - timedelta(hours=hours)
    if start >= end:
        raise BadRequest("window_empty")
    if end - start > timedelta(days=MAX_WINDOW_DAYS):
        raise BadRequest("window_too_long")
    return start, end


def ai_report(
    db: Database, user: User, since: datetime | None, until: datetime | None, hours: int
) -> dict[str, Any]:
    if Role(user.role) not in MONITORING_VIEW_ROLES:
        audit.record_denial(db, actor=user.username, action="monitoring.view", reason="role")
        log_event("access.denied", actor=user.username, reason="role", stage="monitoring.view")
        raise Forbidden("role")
    start, end = window(since, until, hours)
    out = metrics.report(db, start, end)
    with db.session() as session:
        audit.record(session, actor=user.username, action="monitoring.viewed")
    log_event("monitoring.viewed", actor=user.username, status=out["summary"]["status"])
    return out


def claims_report(
    db: Database, user: User, since: datetime | None, until: datetime | None, hours: int
) -> dict[str, Any]:
    """GET /monitoring/claims (ADR-179). Same window rules as the AI report; the state
    part (queues, holds, ages) is taken at the time of the read."""
    if Role(user.role) not in CLAIMS_MONITORING_VIEW_ROLES:
        audit.record_denial(db, actor=user.username, action="monitoring.claims_view", reason="role")
        log_event(
            "access.denied", actor=user.username, reason="role", stage="monitoring.claims_view"
        )
        raise Forbidden("role")
    start, end = window(since, until, hours)
    out = claims.report(db, start, end)
    with db.session() as session:
        audit.record(session, actor=user.username, action="monitoring.claims_viewed")
    log_event("monitoring.claims_viewed", actor=user.username, status=out["summary"]["status"])
    return out


def _db(request: Request) -> Database:
    database: Database = request.app.state.db
    return database


def install(app: FastAPI, current_user: Callable[..., User]) -> None:
    DbDep = Annotated[Database, Depends(_db)]
    UserDep = Annotated[User, Depends(current_user)]

    @app.get("/monitoring/ai")
    def get_ai_monitoring(
        db: DbDep,
        user: UserDep,
        since: Annotated[datetime | None, Query()] = None,
        until: Annotated[datetime | None, Query()] = None,
        hours: Annotated[int, Query(ge=1, le=24 * MAX_WINDOW_DAYS)] = 24,
    ) -> dict[str, Any]:
        return ai_report(db, user, since, until, hours)

    @app.get("/monitoring/claims")
    def get_claims_monitoring(
        db: DbDep,
        user: UserDep,
        since: Annotated[datetime | None, Query()] = None,
        until: Annotated[datetime | None, Query()] = None,
        hours: Annotated[int, Query(ge=1, le=24 * MAX_WINDOW_DAYS)] = 24,
    ) -> dict[str, Any]:
        return claims_report(db, user, since, until, hours)
