"""HTTP routes of the fraud checks (ADR-049). Authorisation is decided in the service on
every call. Annotations are evaluated here at definition time (no postponed annotations),
so the user dependency passed in by app.main resolves without importing app.main."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, FastAPI, Header, Path, Request, Response

from app.db import Database
from app.fraud import service
from app.fraud.schemas import (
    EstimateIn,
    EstimateOut,
    FraudCheckOut,
    RepairRatesIn,
    RepairRatesOut,
)

# Re-exported for app.main._SAFE_LOCATIONS, so validation errors name only known fields.
from app.fraud.schemas import input_field_names as input_field_names
from app.models import User
from app.privacy.tokens import Tokenizer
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
    IdempotencyKey = Annotated[str | None, Header(alias="Idempotency-Key")]

    @app.put("/reference/repair-rates", response_model=RepairRatesOut, status_code=201)
    def load_repair_rates(
        body: RepairRatesIn,
        response: Response,
        db: DbDep,
        tokenizer: TokenizerDep,
        user: UserDep,
    ) -> RepairRatesOut:
        result = service.load_rates(db, tokenizer, body, user)
        if not result.created:
            response.status_code = 200
        return result

    @app.post("/claims/{claim_id}/estimates", response_model=EstimateOut, status_code=201)
    def submit_estimate(
        claim_id: ClaimId,
        body: EstimateIn,
        response: Response,
        db: DbDep,
        tokenizer: TokenizerDep,
        user: UserDep,
        idempotency_key: IdempotencyKey = None,
    ) -> EstimateOut:
        result = service.submit_estimate(db, tokenizer, claim_id, body, idempotency_key, user)
        if not result.created:
            response.status_code = 200
        return result

    @app.post("/claims/{claim_id}/fraud-check", response_model=FraudCheckOut)
    def fraud_check(
        claim_id: ClaimId, db: DbDep, tokenizer: TokenizerDep, user: UserDep
    ) -> FraudCheckOut:
        """Run the checks on the claim as it is now and keep the result."""
        return service.run_check(db, tokenizer, claim_id, user)

    @app.get("/claims/{claim_id}/fraud-signals", response_model=FraudCheckOut)
    def fraud_signals(claim_id: ClaimId, db: DbDep, user: UserDep) -> FraudCheckOut:
        """The latest kept result; 404 fraud_check_not_found before the first check."""
        return service.latest_check(db, claim_id, user)
