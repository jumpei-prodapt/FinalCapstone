"""HTTP API and app factory.

Authorisation happens here and in the services on every request. Error responses carry
short codes and field locations only: validation errors never echo the input, and any
unexpected exception becomes a generic 500 whose text is not logged.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import audit, claims, investigations, payments, users
from app.config import Settings
from app.db import Database
from app.domain import STAFF_ROLES, Role
from app.errors import DomainError, Forbidden, Unauthorized
from app.idempotency import require_key
from app.models import Base, User
from app.observability import configure_logging, log_event
from app.privacy.tokens import Tokenizer
from app.schemas import (
    ApprovalIn,
    ClaimForm,
    ClaimOut,
    ExecutionOut,
    IntakeOut,
    InvestigationIn,
    InvestigationOut,
    PayeeChangeOut,
    PayeeIn,
    PaymentOut,
    PaymentProposalIn,
)

INTAKE_ROLES = frozenset(
    {Role.INTAKE_AGENT, Role.ADJUSTER, Role.SENIOR_ADJUSTER, Role.CLAIMS_MANAGER}
)


def create_app(settings: Settings) -> FastAPI:
    configure_logging()
    db = Database(settings.database_url)
    Base.metadata.create_all(db.engine)

    app = FastAPI(title="Motor Claims Copilot (prototype)", version="0.1.0")
    app.state.db = db
    app.state.tokenizer = Tokenizer(settings.token_pepper, settings.vault_key)

    _install_error_handling(app)
    _install_routes(app)
    return app


# --- dependencies ---


def get_db(request: Request) -> Database:
    database: Database = request.app.state.db
    return database


def get_tokenizer(request: Request) -> Tokenizer:
    tokenizer: Tokenizer = request.app.state.tokenizer
    return tokenizer


def current_user(
    db: Annotated[Database, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> User:
    """Re-read the user on every request, so a revoked user is refused at once."""
    scheme, _, token = (authorization or "").partition(" ")
    if scheme.lower() != "bearer" or not token:
        audit.record_denial(db, actor="anonymous", action="access.denied", reason="missing_token")
        raise Unauthorized("authentication_required")
    user = users.find_by_token(db, token)
    if user is None:
        audit.record_denial(db, actor="anonymous", action="access.denied", reason="invalid_token")
        raise Unauthorized("authentication_required")
    if not user.active:
        audit.record_denial(db, actor=user.username, action="access.denied", reason="revoked")
        log_event("access.denied", actor=user.username, reason="revoked")
        raise Unauthorized("authentication_required")
    return user


def _require_role(
    db: Database, user: User, allowed: frozenset[Role], action: str, claim_id: str | None = None
) -> None:
    if Role(user.role) not in allowed:
        audit.record_denial(
            db, actor=user.username, action=action, reason="role", claim_id=claim_id
        )
        raise Forbidden("role")


DbDep = Annotated[Database, Depends(get_db)]
TokenizerDep = Annotated[Tokenizer, Depends(get_tokenizer)]
UserDep = Annotated[User, Depends(current_user)]
IdempotencyKey = Annotated[str | None, Header(alias="Idempotency-Key")]


# --- routes ---


def _install_routes(app: FastAPI) -> None:
    @app.post("/claims", response_model=IntakeOut, status_code=201)
    def submit_claim(
        form: ClaimForm,
        response: Response,
        db: DbDep,
        tokenizer: TokenizerDep,
        user: UserDep,
        idempotency_key: IdempotencyKey = None,
    ) -> IntakeOut:
        _require_role(db, user, INTAKE_ROLES, "claim.submit")
        key = require_key(idempotency_key)
        claim_id, created = claims.submit(db, tokenizer, form, key, user)
        if not created:
            response.status_code = 200
        return IntakeOut(claim_id=claim_id, status="received", created=created)

    @app.get("/claims/{claim_id}", response_model=ClaimOut)
    def get_claim(claim_id: str, db: DbDep, user: UserDep) -> ClaimOut:
        _require_role(db, user, STAFF_ROLES, "claim.view", claim_id)
        return claims.view(db, claim_id)

    @app.get("/claims/{claim_id}/payments", response_model=list[PaymentOut])
    def list_payments(claim_id: str, db: DbDep, user: UserDep) -> list[PaymentOut]:
        _require_role(db, user, STAFF_ROLES, "payment.view", claim_id)
        return payments.list_for_claim(db, claim_id)

    @app.post("/claims/{claim_id}/payments", response_model=PaymentOut, status_code=201)
    def propose_payment(
        claim_id: str,
        proposal: PaymentProposalIn,
        response: Response,
        db: DbDep,
        tokenizer: TokenizerDep,
        user: UserDep,
        idempotency_key: IdempotencyKey = None,
    ) -> PaymentOut:
        key = require_key(idempotency_key)
        payment_id, created = payments.propose(db, tokenizer, claim_id, proposal, key, user)
        if not created:
            response.status_code = 200
        return payments.view(db, payment_id)

    @app.get("/payments/{payment_id}", response_model=PaymentOut)
    def get_payment(payment_id: str, db: DbDep, user: UserDep) -> PaymentOut:
        _require_role(db, user, STAFF_ROLES, "payment.view")
        return payments.view(db, payment_id)

    @app.post("/payments/{payment_id}/approve", response_model=PaymentOut)
    def approve_payment(
        payment_id: str, body: ApprovalIn, db: DbDep, tokenizer: TokenizerDep, user: UserDep
    ) -> PaymentOut:
        payments.approve(db, tokenizer, payment_id, user)
        return payments.view(db, payment_id)

    @app.post("/payments/{payment_id}/execute", response_model=ExecutionOut)
    def execute_payment(
        payment_id: str, response: Response, db: DbDep, tokenizer: TokenizerDep, user: UserDep
    ) -> ExecutionOut:
        result = payments.execute(db, tokenizer, payment_id, user)
        if not result.paid:
            response.status_code = 409
        return ExecutionOut(
            payment_id=result.payment_id, status=result.status.value, reason=result.reason
        )

    @app.post("/claims/{claim_id}/payee", response_model=PayeeChangeOut, status_code=201)
    def change_payee(
        claim_id: str, payee: PayeeIn, db: DbDep, tokenizer: TokenizerDep, user: UserDep
    ) -> PayeeChangeOut:
        return payments.change_payee(db, tokenizer, claim_id, payee, user)

    @app.post("/claims/{claim_id}/investigations", response_model=InvestigationOut, status_code=201)
    def open_investigation(
        claim_id: str, body: InvestigationIn, db: DbDep, user: UserDep
    ) -> InvestigationOut:
        return investigations.open_case(db, claim_id, body.reason_code, user)


# --- errors ---


def _install_error_handling(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def domain_error(_request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse({"detail": exc.code}, status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        # Field locations and error types only: Pydantic's "input" and "ctx" can echo values.
        errors = [
            {"loc": list(e.get("loc", ())), "type": e.get("type", "invalid")} for e in exc.errors()
        ]
        log_event("request.invalid", status_code=422)
        return JSONResponse({"detail": errors}, status_code=422)

    @app.middleware("http")
    async def contain_unexpected_errors(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        try:
            return await call_next(request)
        except Exception as exc:  # noqa: BLE001 - last line of defence; text is never logged
            route: Any = request.scope.get("route")
            log_event(
                "unhandled_error",
                error_type=type(exc).__name__,
                method=request.method,
                route=getattr(route, "path", "unknown"),
            )
            return JSONResponse({"detail": "internal_error"}, status_code=500)
