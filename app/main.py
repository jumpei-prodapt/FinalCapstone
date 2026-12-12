"""HTTP API and app factory.

Authorisation happens here and in the services on every request. Error responses carry
short codes and field locations only: validation errors never echo the input, and any
unexpected exception becomes a generic 500 whose text is not logged.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Annotated, Any

from cryptography.fernet import Fernet
from fastapi import Depends, FastAPI, File, Form, Header, Path, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app import audit, claims, investigations, payments, users
from app.config import Settings
from app.db import Database
from app.domain import STAFF_ROLES, IntakeKind, Role
from app.errors import DomainError, Forbidden, Unauthorized
from app.idempotency import require_key
from app.intake import documents, forms
from app.intake.readers import MAX_UPLOAD_BYTES, UnsupportedFile
from app.models import Base, User
from app.observability import configure_logging, log_event
from app.privacy.tokens import Tokenizer
from app.schemas import (
    CLAIM_ID_PATTERN,
    DOCUMENT_ID_PATTERN,
    PAYMENT_ID_PATTERN,
    UPLOAD_FIELD_NAMES,
    ApprovalIn,
    ClaimForm,
    ClaimOut,
    ClaimSummaryOut,
    DocumentOut,
    DocumentSummaryOut,
    ExecutionOut,
    IntakeOut,
    InvestigationIn,
    InvestigationOut,
    PayeeChangeOut,
    PayeeIn,
    PaymentOut,
    PaymentProposalIn,
    UploadKind,
    input_field_names,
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
    app.state.document_cipher = Fernet(settings.document_key.encode())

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


def get_document_cipher(request: Request) -> Fernet:
    cipher: Fernet = request.app.state.document_cipher
    return cipher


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
CipherDep = Annotated[Fernet, Depends(get_document_cipher)]
IdempotencyKey = Annotated[str | None, Header(alias="Idempotency-Key")]
# Path values are validated before any handler runs, so an arbitrary string (a pasted
# account number, say) never reaches an audit row or a log line.
ClaimId = Annotated[str, Path(pattern=CLAIM_ID_PATTERN)]
PaymentId = Annotated[str, Path(pattern=PAYMENT_ID_PATTERN)]
DocumentId = Annotated[str, Path(pattern=DOCUMENT_ID_PATTERN)]

_SAFE_LOCATIONS = (
    input_field_names()
    | UPLOAD_FIELD_NAMES
    | {
        "body",
        "path",
        "query",
        "header",
        "claim_id",
        "payment_id",
        "document_id",
        "Idempotency-Key",
        "authorization",
    }
)


# --- routes ---


def _install_routes(app: FastAPI) -> None:
    @app.post("/claims", response_model=IntakeOut, status_code=201)
    def submit_claim(
        form: ClaimForm,
        response: Response,
        db: DbDep,
        tokenizer: TokenizerDep,
        cipher: CipherDep,
        user: UserDep,
        idempotency_key: IdempotencyKey = None,
    ) -> IntakeOut:
        _require_role(db, user, INTAKE_ROLES, "claim.submit")
        key = require_key(idempotency_key)
        claim_id, created, status = forms.submit(db, tokenizer, cipher, form, key, user)
        if not created:
            response.status_code = 200
        return IntakeOut(claim_id=claim_id, status=status, created=created)

    @app.get("/claims", response_model=list[ClaimSummaryOut])
    def list_claims(db: DbDep, user: UserDep) -> list[ClaimSummaryOut]:
        _require_role(db, user, STAFF_ROLES, "claim.list")
        return documents.list_claims(db)

    @app.post("/intake/documents", response_model=DocumentSummaryOut, status_code=201)
    def upload_document(
        # Lists, so a repeated field is seen and refused rather than silently reduced to
        # its last value (review F15): one file per upload (ADR-027).
        kind: Annotated[list[UploadKind], Form()],
        file: Annotated[list[UploadFile], File()],
        response: Response,
        db: DbDep,
        tokenizer: TokenizerDep,
        cipher: CipherDep,
        user: UserDep,
        claim_id: Annotated[list[str] | None, Form()] = None,
        idempotency_key: IdempotencyKey = None,
    ) -> DocumentSummaryOut:
        _require_role(db, user, INTAKE_ROLES, "document.upload")
        key = require_key(idempotency_key)
        if len(kind) != 1 or len(file) != 1 or (claim_id is not None and len(claim_id) != 1):
            raise UnsupportedFile("exactly_one_file_and_kind")
        target = _upload_claim_id(claim_id)
        upload = file[0]
        content = upload.file.read(MAX_UPLOAD_BYTES + 1)
        if len(content) > MAX_UPLOAD_BYTES:
            raise UnsupportedFile("file_too_large")
        item = documents.Upload(
            IntakeKind(kind[0]), content, upload.filename, target, upload.content_type
        )
        document_id, created = documents.upload(db, tokenizer, cipher, item, key, user)
        if not created:
            response.status_code = 200
        return documents.summary(db, document_id)

    @app.get("/claims/{claim_id}/documents", response_model=list[DocumentSummaryOut])
    def list_documents(claim_id: ClaimId, db: DbDep, user: UserDep) -> list[DocumentSummaryOut]:
        _require_role(db, user, STAFF_ROLES, "document.view", claim_id)
        return documents.list_for_claim(db, claim_id)

    @app.get("/documents/{document_id}", response_model=DocumentOut)
    def get_document(document_id: DocumentId, db: DbDep, user: UserDep) -> DocumentOut:
        _require_role(db, user, STAFF_ROLES, "document.view")
        return documents.view(db, document_id)

    @app.get("/claims/{claim_id}", response_model=ClaimOut)
    def get_claim(claim_id: ClaimId, db: DbDep, user: UserDep) -> ClaimOut:
        _require_role(db, user, STAFF_ROLES, "claim.view", claim_id)
        return claims.view(db, claim_id)

    @app.get("/claims/{claim_id}/payments", response_model=list[PaymentOut])
    def list_payments(claim_id: ClaimId, db: DbDep, user: UserDep) -> list[PaymentOut]:
        _require_role(db, user, STAFF_ROLES, "payment.view", claim_id)
        return payments.list_for_claim(db, claim_id)

    @app.post("/claims/{claim_id}/payments", response_model=PaymentOut, status_code=201)
    def propose_payment(
        claim_id: ClaimId,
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
    def get_payment(payment_id: PaymentId, db: DbDep, user: UserDep) -> PaymentOut:
        _require_role(db, user, STAFF_ROLES, "payment.view")
        return payments.view(db, payment_id)

    @app.post("/payments/{payment_id}/approve", response_model=PaymentOut)
    def approve_payment(
        payment_id: PaymentId, body: ApprovalIn, db: DbDep, tokenizer: TokenizerDep, user: UserDep
    ) -> PaymentOut:
        payments.approve(db, tokenizer, payment_id, user)
        return payments.view(db, payment_id)

    @app.post("/payments/{payment_id}/execute", response_model=ExecutionOut)
    def execute_payment(
        payment_id: PaymentId, response: Response, db: DbDep, tokenizer: TokenizerDep, user: UserDep
    ) -> ExecutionOut:
        result = payments.execute(db, tokenizer, payment_id, user)
        if not result.paid:
            response.status_code = 409
        return ExecutionOut(
            payment_id=result.payment_id, status=result.status.value, reason=result.reason
        )

    @app.post("/claims/{claim_id}/payee", response_model=PayeeChangeOut, status_code=201)
    def change_payee(
        claim_id: ClaimId, payee: PayeeIn, db: DbDep, tokenizer: TokenizerDep, user: UserDep
    ) -> PayeeChangeOut:
        return payments.change_payee(db, tokenizer, claim_id, payee, user)

    @app.post("/claims/{claim_id}/investigations", response_model=InvestigationOut, status_code=201)
    def open_investigation(
        claim_id: ClaimId, body: InvestigationIn, db: DbDep, user: UserDep
    ) -> InvestigationOut:
        return investigations.open_case(db, claim_id, body.reason_code.value, user)


# --- errors ---


def _install_error_handling(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def domain_error(_request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse({"detail": exc.code}, status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        # Field locations and error types only: Pydantic's "input" and "ctx" can echo values,
        # and so can a location, because unexpected field names are chosen by the caller.
        errors = [
            {"loc": [_safe_location(part) for part in e.get("loc", ())], "type": e.get("type")}
            for e in exc.errors()
        ]
        log_event("request.invalid", status_code=422)
        return JSONResponse({"detail": errors}, status_code=422)

    @app.middleware("http")
    async def contain_unexpected_errors(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        try:
            response = await call_next(request)
        except Exception as exc:  # noqa: BLE001 - last line of defence; text is never logged
            log_event(
                "unhandled_error",
                error_type=type(exc).__name__,
                method=request.method,
                route=_route_template(request),
            )
            response = JSONResponse({"detail": "internal_error"}, status_code=500)
        # The access log: the route template (/claims/{claim_id}), never the raw path.
        log_event(
            "http.request",
            method=request.method,
            route=_route_template(request),
            status_code=response.status_code,
        )
        return response


def _upload_claim_id(values: list[str] | None) -> str | None:
    """The optional claim id of an upload: an empty field counts as absent (a form sends
    one when the box is left blank, review U3); anything else must be a claim id."""
    value = (values or [""])[0].strip()
    if not value:
        return None
    if not re.fullmatch(CLAIM_ID_PATTERN, value):
        raise UnsupportedFile("invalid_claim_id")
    return value


def _route_template(request: Request) -> str:
    route: Any = request.scope.get("route")
    return str(getattr(route, "path", "unmatched"))


def _safe_location(part: object) -> object:
    if isinstance(part, int) or part in _SAFE_LOCATIONS:
        return part
    return "unknown_field"
