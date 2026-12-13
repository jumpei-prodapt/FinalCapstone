"""NEG-RECOMMENDATION-ROLES: who may compute and read a claim's recommendation and reserve,
and who may load what they rest on (ADR-060, ADR-061, ADR-062).

- `POST /claims/{id}/recommendation`: adjuster, senior adjuster, claims manager.
- `GET /claims/{id}/recommendation`: staff roles.
- `PUT /policy-schedules`, `PUT /reference/part-materials`: the claims manager only.

Anyone else gets 403 `role` and nothing else, and the attempt is audited with the claim id
where there is one, as on the other routes. Garages and claimants never see a reserve.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from app import audit, users
from app.db import Database
from tests.support.api import Api
from tests.support.llm import FakeLLM
from tests.support.recommendation import (
    load_materials,
    load_schedule,
    prepared_claim,
    recommend,
    recommended,
)


def _outsiders(api: Api, db: Database) -> None:
    """A garage partner and a claimant, signed in (tests/support/api.py has staff only)."""
    api.tokens["garage"] = users.create_user(db, "garage_partner", "garage")
    api.tokens["claimant"] = users.create_user(db, "claimant_user", "claimant")


def _denied(db: Database, claim_id: str | None, action: str, actor: str) -> bool:
    return any(
        (e.action, e.actor, e.outcome, e.reason, e.claim_id)
        == (action, actor, "denied", "role", claim_id)
        for e in audit.events(db)
    )


@pytest.mark.req("NEG-RECOMMENDATION-ROLES")
def test_only_adjusters_and_above_compute_and_only_staff_read(
    api: Api, app: FastAPI, db: Database, fake_llm: FakeLLM
) -> None:
    prepared = prepared_claim(api, app, fake_llm, damage=None)
    claim_id = prepared.claim_id
    _outsiders(api, db)

    for user in ("adj_a", "senior", "manager"):
        recommended(api, claim_id, user)
    for user in ("intake", "investigator", "settlement", "garage", "claimant"):
        refused = recommend(api, claim_id, user)
        assert refused.status_code == 403, f"{user} computed a recommendation"
        assert refused.json() == {"detail": "role"}
        actor = {"garage": "garage_partner", "claimant": "claimant_user"}.get(user, user)
        assert _denied(db, claim_id, "recommendation.run", actor), f"{user}'s attempt is audited"

    path = f"/claims/{claim_id}/recommendation"
    for user in ("intake", "adj_b", "senior", "manager", "investigator"):
        assert api.call(user, "GET", path).status_code == 200, f"{user} reads it"
    for user in ("settlement", "garage", "claimant"):
        refused = api.call(user, "GET", path)
        assert refused.status_code == 403 and refused.json() == {"detail": "role"}
        actor = {"garage": "garage_partner", "claimant": "claimant_user"}.get(user, user)
        assert _denied(db, claim_id, "recommendation.view", actor), f"{user}'s read is audited"


@pytest.mark.req("NEG-RECOMMENDATION-ROLES")
def test_only_the_claims_manager_loads_schedules_and_materials(api: Api, db: Database) -> None:
    for user in ("intake", "adj_a", "senior", "investigator"):
        schedule = load_schedule(api, user=user)
        assert schedule.status_code == 403 and schedule.json() == {"detail": "role"}
        assert _denied(db, None, "policy_schedule.load", user)
        materials = load_materials(api, user=user)
        assert materials.status_code == 403 and materials.json() == {"detail": "role"}
        assert _denied(db, None, "part_materials.load", user)
    assert load_schedule(api).status_code == 201
    assert load_materials(api).status_code == 201
