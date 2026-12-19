"""HTTP routes of the fraud checks (ADR-049). Authorisation is decided in the service on
every call. Annotations are evaluated here at definition time (no postponed annotations),
so the user dependency passed in by app.main resolves without importing app.main."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, FastAPI, Header, Path, Request, Response

from app import investigations
from app.db import Database
from app.fraud import lifecycle, service
from app.fraud.schemas import (
    DismissalIn,
    DismissalOut,
    EstimateIn,
    EstimateOut,
    FraudCheckOut,
    FraudCheckView,
    RepairRatesIn,
    RepairRatesOut,
)

# Re-exported for app.main._SAFE_LOCATIONS, so validation errors name only known fields.
from app.fraud.schemas import input_field_names as input_field_names
from app.models import User
from app.privacy.tokens import Tokenizer
from app.schemas import CLAIM_ID_PATTERN, SIGNAL_ID_PATTERN, InvestigationOut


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
    # Signal and case ids are UUID4s (ADR-049).
    SignalId = Annotated[str, Path(pattern=SIGNAL_ID_PATTERN)]
    CaseId = Annotated[str, Path(pattern=SIGNAL_ID_PATTERN)]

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

    @app.get(
        "/claims/{claim_id}/fraud-signals",
        response_model=FraudCheckView,
        response_model_exclude_none=True,
    )
    def fraud_signals(
        claim_id: ClaimId, db: DbDep, user: UserDep, tokenizer: TokenizerDep, review: bool = False
    ) -> FraudCheckView:
        """The latest kept result; 404 fraud_check_not_found before the first check."""
        return service.latest_check(db, claim_id, user, tokenizer if review else None)

    @app.post(
        "/claims/{claim_id}/fraud-signals/{signal_id}/dismissal",
        response_model=DismissalOut,
        status_code=201,
    )
    def dismiss_signal(
        claim_id: ClaimId, signal_id: SignalId, body: DismissalIn, db: DbDep, user: UserDep
    ) -> DismissalOut:
        """An investigator dismisses an open signal with a reason code (ADR-155)."""
        remaining = lifecycle.dismiss(db, claim_id, signal_id, body.reason_code, user)
        return DismissalOut(
            signal_id=signal_id,
            claim_id=claim_id,
            reason_code=body.reason_code.value,
            open_signals=remaining,
        )

    @app.post(
        "/claims/{claim_id}/investigations/{case_id}/closure",
        response_model=InvestigationOut,
    )
    def close_investigation(
        claim_id: ClaimId, case_id: CaseId, body: DismissalIn, db: DbDep, user: UserDep
    ) -> InvestigationOut:
        """An investigator closes an open case as cleared, with a reason code (ADR-155)."""
        return investigations.close_case(db, claim_id, case_id, body.reason_code, user)
