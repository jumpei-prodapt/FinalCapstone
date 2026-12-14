"""Which policy wording a claim is checked against (ADR-104).

Kept apart from `app.coverage` so that the recommendation, which may not import anything
that reaches a model (RECOMMEND-DETERMINISTIC-NO-LLM), can tell when a stored coverage
assessment was made on a wording the claim no longer uses.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Claim, PolicySchedule, PolicyWording
from app.wordings import in_force


def wording_for(session: Session, claim: Claim) -> tuple[PolicyWording | None, str | None]:
    """The wording a claim is checked against and, when there is none, why.

    The policy's schedule record (one per policy number token, ADR-061) names the product
    and version the policy was issued on, whatever the incident date. Without a record, the
    version in force on the incident date (ADR-025) of the only product with a wording in
    force that day; with several such products none is guessed (`no_policy_schedule`)."""
    schedule = session.scalars(
        select(PolicySchedule).where(PolicySchedule.policy_number == claim.policy_number)
    ).first()
    if schedule is not None:
        wording = session.scalars(
            select(PolicyWording).where(
                PolicyWording.product_code == schedule.product_code,
                PolicyWording.version == schedule.wording_version,
            )
        ).first()
        return (wording, None) if wording is not None else (None, "no_wording_in_force")
    products = session.scalars(select(PolicyWording.product_code).distinct()).all()
    found = [
        wording
        for product in sorted(products)
        if (wording := in_force(session, product, claim.incident_date)) is not None
    ]
    if len(found) == 1:
        return found[0], None
    return None, "no_policy_schedule" if found else "no_wording_in_force"
