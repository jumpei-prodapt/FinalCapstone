"""Which model stages of a claim were completed from a recorded reply (ADR-172, ADR-179).

The keyless demo answers a stage from the real model's recorded reply, through the
gateway, and writes the audit row `demo.recorded_reply` (reason: the stage) after the
stage's own completion row. A stage counts as recorded while that row follows the stage's
latest run; a later run, live or held, replaces it. Read from the audit trail only, so the
screen never guesses: the API says it (`recorded_stages` on the claim).
"""

from __future__ import annotations

from sqlalchemy import select

from app.db import Database
from app.models import AuditEvent

RECORDED_REPLY = "demo.recorded_reply"
MODEL_STAGES = ("extraction", "coverage", "damage")
_RUNS = {f"{stage}.{outcome}": stage for stage in MODEL_STAGES for outcome in ("completed", "held")}


def recorded_stages(db: Database, claim_id: str) -> list[str]:
    """The claim's model stages whose latest run completed from a recorded reply."""
    with db.session() as session:
        rows = session.execute(
            select(AuditEvent.action, AuditEvent.reason)
            .where(
                AuditEvent.claim_id == claim_id,
                AuditEvent.action.in_([*_RUNS, RECORDED_REPLY]),
            )
            .order_by(AuditEvent.id)
        ).all()
    completed: dict[str, bool] = {}
    recorded: set[str] = set()
    for action, reason in rows:
        if action == RECORDED_REPLY:
            if reason in MODEL_STAGES and completed.get(reason):
                recorded.add(reason)
            continue
        stage = _RUNS[action]
        completed[stage] = action.endswith(".completed")
        recorded.discard(stage)
    return [stage for stage in MODEL_STAGES if stage in recorded]
