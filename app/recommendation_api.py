"""HTTP routes of the recommendation, the reserve and their reference data (ADR-060 to
ADR-062). Authorisation is decided in the services on every call. Annotations are evaluated
here at definition time (no postponed annotations), so the user dependency passed in by
app.main resolves without importing app.main."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, FastAPI, Path, Request, Response

from app import recommendation, reference_data
from app.db import Database
from app.models import User
from app.privacy.tokens import Tokenizer
from app.recommendation_schemas import (
    PartMaterialsIn,
    PartMaterialsOut,
    PolicyScheduleIn,
    PolicyScheduleOut,
    RecommendationOut,
)

# Re-exported for app.main._SAFE_LOCATIONS, so validation errors name only known fields.
from app.recommendation_schemas import input_field_names as input_field_names
from app.schemas import CLAIM_ID_PATTERN


def _db(request: Request) -> Database:
    database: Database = request.app.state.db
    return database


def _tokenizer(request: Request) -> Tokenizer:
    tokenizer: Tokenizer = request.app.state.tokenizer
    return tokenizer


def install(app: FastAPI, current_user: Callable[..., User]) -> None:
    DbDep = Annotated[Database, Depends(_db)]
    TokenizerDep = Annotated[Tokenizer, Depends(_tokenizer)]
    UserDep = Annotated[User, Depends(current_user)]
    ClaimId = Annotated[str, Path(pattern=CLAIM_ID_PATTERN)]

    @app.put("/policy-schedules", response_model=PolicyScheduleOut, status_code=201)
    def load_policy_schedule(
        body: PolicyScheduleIn,
        response: Response,
        db: DbDep,
        tokenizer: TokenizerDep,
        user: UserDep,
    ) -> PolicyScheduleOut:
        """One schedule per policy: 201 new, 200 when it replaces the policy's schedule."""
        result = reference_data.load_schedule(db, tokenizer, body, user)
        if not result.created:
            response.status_code = 200
        return result

    @app.put("/reference/part-materials", response_model=PartMaterialsOut, status_code=201)
    def load_part_materials(
        body: PartMaterialsIn,
        response: Response,
        db: DbDep,
        tokenizer: TokenizerDep,
        user: UserDep,
    ) -> PartMaterialsOut:
        """A catalogue version: 201 new, 200 the same version and content again, 409
        materials_version_exists for the same version with other content."""
        result = reference_data.load_materials(db, tokenizer, body, user)
        if not result.created:
            response.status_code = 200
        return result

    @app.post("/claims/{claim_id}/recommendation", response_model=RecommendationOut)
    def run_recommendation(
        claim_id: ClaimId, db: DbDep, tokenizer: TokenizerDep, user: UserDep
    ) -> RecommendationOut:
        """Compute the recommendation and the reserve from the stored stage results. No
        Idempotency-Key: a re-run stores a new result and moves no money or status."""
        return recommendation.run(db, tokenizer, claim_id, user)

    @app.get("/claims/{claim_id}/recommendation", response_model=RecommendationOut)
    def get_recommendation(claim_id: ClaimId, db: DbDep, user: UserDep) -> RecommendationOut:
        """The latest stored result; 404 recommendation_not_found before the first."""
        return recommendation.latest(db, claim_id, user)
