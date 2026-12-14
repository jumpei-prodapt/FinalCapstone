"""Which stored coverage assessments a catalogue release may have changed (ADR-116).

Read from stored rows only. A coverage assessment stamps the model, the prompt version
and the wording, but not the catalogue the code held, and the prompt version is a constant
a person must remember to change (it did not change in the drill's bad release). Two
methods are used and both are reported:

- by statement: each result row stores its condition statement as it was sent. A row of
  a changed condition whose statement is not the current catalogue's was made under
  another catalogue. This misses a change to guidance only (guidance is not stored).
- by window: an assessment made between the release and the end of the rollback that
  checked a changed condition. Its whole prompt changed, so every condition in it is
  suspect. This rests on the deploy times and the database clock.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime


@dataclass(frozen=True)
class Row:
    assessment_id: str
    claim_id: str
    condition_code: str
    statement: str
    created_at: datetime


@dataclass
class Affected:
    by_statement: dict[str, str] = field(default_factory=dict)  # assessment -> claim
    by_window: dict[str, str] = field(default_factory=dict)

    @property
    def claims(self) -> list[str]:
        return sorted(set(self.by_statement.values()) | set(self.by_window.values()))


def affected(
    rows: list[Row],
    current: dict[str, str],
    *,
    changed: set[str],
    since: datetime,
    until: datetime,
) -> Affected:
    """`current`: condition code -> the statement the running catalogue has. `changed`: the
    condition codes the release diff touched."""
    found = Affected()
    for row in rows:
        if row.condition_code not in changed:
            continue
        if row.statement != current.get(row.condition_code):
            found.by_statement[row.assessment_id] = row.claim_id
        if since <= row.created_at <= until:
            found.by_window[row.assessment_id] = row.claim_id
    return found
