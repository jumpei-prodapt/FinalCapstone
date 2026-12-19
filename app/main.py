"""HTTP API and app factory.

Authorisation happens here and in the services on every request. Error responses carry
short codes and field locations only: validation errors never echo the input, and any
unexpected exception becomes a generic 500 whose text is not logged.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Annotated, Any, get_args

from cryptography.fernet import Fernet
from fastapi import Depends, FastAPI, Header, Path, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from app import (
    audit,
    claims,
    coverage,
    damage,
    extraction,
    investigations,
    parties,
    payees,
    payments,
    recommendation_api,
    recorded_replies,
    reveals,
    search,
    trace_store,
    tracing,
    users,
    wordings,
    workbench_api,
)
from app.config import Settings
from app.copilot import api as copilot_api
from app.copilot import models as copilot_models
from app.db import Database
from app.domain import (
    ANALYSIS_ROLES,
    STAFF_ROLES,
    WORDING_LOAD_ROLES,
    DocumentKind,
    IntakeKind,
    Role,
)
from app.errors import DomainError, Forbidden, Unauthorized
from app.fraud import api as fraud_api
from app.fraud import service as fraud_service
from app.idempotency import require_key
from app.imaging.detectors import install as install_detectors
from app.intake import documents, forms, multipart
from app.intake.readers import UnsupportedFile
from app.llm.gateway import LLMGateway
from app.llm.gateway import install as install_llm_gateway
from app.models import Base, User
from app.monitoring import api as monitoring_api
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
    CoverageRunOut,
    DamageRunOut,
    DocumentOut,
    DocumentSummaryOut,
    ExecutionOut,
    ExtractionRunOut,
    FactOut,
    IntakeOut,
    InvestigationIn,
    InvestigationOut,
    PartyClaimOut,
    PartyDocumentOut,
    PartyLinkIn,
    PartyLinkOut,
    PartyPaymentOut,
    PayeeApprovalOut,
    PayeeChangeOut,
    PayeeDecisionIn,
    PayeeDeclineOut,
    PayeeHistoryOut,
    PayeeIn,
    PaymentOut,
    PaymentProposalIn,
    RevealIn,
    SearchIn,
    SearchOut,
    UnmaskOut,
    UploadKind,
    VerificationIn,
    VerificationOut,
    WordingIn,
    WordingOut,
    input_field_names,
)

# Tables defined outside app.models, imported here so create_all always has them.
EXTRA_TABLES = (copilot_models.InvestigationNote,)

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
    # Every model call goes through app.state.llm_gateway (ADR-003); nothing loads yet.
    install_llm_gateway(app.state)
    # Photos reach the model only through the redactor; its detectors are a seam (ADR-047).
    install_detectors(app.state)
    # Spans go to app.state.span_exporter, read when each span ends (ADR-079); the
    # default writes them to the database (ADR-115).
    app.state.span_exporter = trace_store.DatabaseSpanExporter(db)
    app.state.tracer = tracing.state_tracer(app.state)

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


def get_gateway(request: Request) -> LLMGateway:
    gateway: LLMGateway = request.app.state.llm_gateway
    return gateway


def get_detectors(request: Request) -> damage.Detectors:
    """Read on every request, so a detector a test puts on app.state is the one used. A
    missing one is None, which holds the run (never a fallback to another detector)."""
    state = request.app.state
    return damage.Detectors(
        plate=getattr(state, "plate_detector", None), face=getattr(state, "face_detector", None)
    )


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
    db: Database,
    user: User,
    allowed: frozenset[Role],
    action: str,
    claim_id: str | None = None,
    target_id: str | None = None,
) -> None:
    if Role(user.role) not in allowed:
        audit.record_denial(
            db,
            actor=user.username,
            action=action,
            reason="role",
            claim_id=claim_id,
            target_id=target_id,
        )
        raise Forbidden("role")


DbDep = Annotated[Database, Depends(get_db)]
TokenizerDep = Annotated[Tokenizer, Depends(get_tokenizer)]
UserDep = Annotated[User, Depends(current_user)]
CipherDep = Annotated[Fernet, Depends(get_document_cipher)]
GatewayDep = Annotated[LLMGateway, Depends(get_gateway)]
DetectorsDep = Annotated[damage.Detectors, Depends(get_detectors)]
IdempotencyKey = Annotated[str | None, Header(alias="Idempotency-Key")]
# Path values are validated before any handler runs, so an arbitrary string (a pasted
# account number, say) never reaches an audit row or a log line.
ClaimId = Annotated[str, Path(pattern=CLAIM_ID_PATTERN)]
PaymentId = Annotated[str, Path(pattern=PAYMENT_ID_PATTERN)]
DocumentId = Annotated[str, Path(pattern=DOCUMENT_ID_PATTERN)]
PayeeVersion = Annotated[int, Path(ge=1, le=1_000_000)]
# Clear values and originals are never cached on the way (ADR-073).
NO_STORE = {"Cache-Control": "no-store"}

_SAFE_LOCATIONS = (
    input_field_names()
    | fraud_api.input_field_names()
    | recommendation_api.input_field_names()
    | copilot_api.input_field_names()
    | UPLOAD_FIELD_NAMES
    | {
        "body",
        "path",
        "query",
        "header",
        "claim_id",
        "payment_id",
        "document_id",
        "version",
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
        if parties.is_party(user):
            return parties.claims_of(db, user)
        _require_role(db, user, STAFF_ROLES, "claim.list")
        return documents.list_claims(db)

    @app.post("/intake/documents", response_model=DocumentSummaryOut, status_code=201)
    async def upload_document(
        request: Request,
        response: Response,
        db: DbDep,
        tokenizer: TokenizerDep,
        cipher: CipherDep,
        user: UserDep,
        idempotency_key: IdempotencyKey = None,
    ) -> DocumentSummaryOut:
        """multipart/form-data: kind, file, optional claim_id (ADR-027) and optional
        document_kind=medical_report with kind=document (ADR-072). The body is read
        only now, after authentication, the role and the key are checked, and only into
        memory (ADR-037): no part of an upload is ever written to disk in clear."""
        await run_in_threadpool(_require_role, db, user, INTAKE_ROLES, "document.upload")
        key = require_key(idempotency_key)
        body = await multipart.read_body(request.headers.get("content-length"), request.stream())
        form = multipart.parse(request.headers.get("content-type"), body)
        if form.kind not in get_args(UploadKind):
            raise UnsupportedFile("unknown_kind")
        item = documents.Upload(
            IntakeKind(form.kind),
            form.content,
            form.filename,
            _upload_claim_id(form.claim_id),
            form.content_type,
            declared_kind=_declared_kind(form.kind, form.document_kind),
        )
        document_id, created = await run_in_threadpool(
            documents.upload, db, tokenizer, cipher, item, key, user
        )
        if not created:
            response.status_code = 200
        return await run_in_threadpool(documents.summary, db, document_id)

    @app.get(
        "/claims/{claim_id}/documents",
        response_model=list[DocumentSummaryOut] | list[PartyDocumentOut],
    )
    def list_documents(
        claim_id: ClaimId, db: DbDep, user: UserDep
    ) -> list[DocumentSummaryOut] | list[PartyDocumentOut]:
        if parties.is_party(user):
            return parties.documents_of(db, user, claim_id)
        _require_role(db, user, STAFF_ROLES, "document.view", claim_id)
        return documents.list_for_claim(db, claim_id)

    @app.get("/documents/{document_id}", response_model=DocumentOut | PartyDocumentOut)
    def get_document(
        document_id: DocumentId, db: DbDep, user: UserDep
    ) -> DocumentOut | PartyDocumentOut:
        if parties.is_party(user):
            return parties.document_view(db, user, document_id)
        _require_role(db, user, STAFF_ROLES, "document.view", target_id=document_id)
        return documents.staff_view(db, document_id, user)

    @app.get(
        "/documents/{document_id}/image",
        response_class=Response,
        responses={200: {"content": {"image/jpeg": {}}}},
    )
    def get_image(
        document_id: DocumentId,
        db: DbDep,
        cipher: CipherDep,
        detectors: DetectorsDep,
        user: UserDep,
    ) -> Response:
        """The photo blurred by the redactor (ADR-073); the original is never served here."""
        if parties.is_party(user):
            parties.document(db, user, document_id, "photo.view", photo_only=True)
        else:
            _require_role(db, user, STAFF_ROLES, "photo.view", target_id=document_id)
        picture = reveals.blurred(db, cipher, detectors, document_id)
        return Response(picture.content, media_type=picture.media_type, headers=NO_STORE)

    @app.post(
        "/documents/{document_id}/original",
        response_class=Response,
        responses={200: {"content": {"image/jpeg": {}, "image/png": {}}}},
    )
    def get_original(
        document_id: DocumentId, body: RevealIn, db: DbDep, cipher: CipherDep, user: UserDep
    ) -> Response:
        """The photo as uploaded, for an entitled user with a purpose (ADR-073)."""
        picture = reveals.original(db, cipher, document_id, body.purpose, user)
        return Response(picture.content, media_type=picture.media_type, headers=NO_STORE)

    @app.get("/claims/{claim_id}", response_model=ClaimOut | PartyClaimOut)
    def get_claim(claim_id: ClaimId, db: DbDep, user: UserDep) -> ClaimOut | PartyClaimOut:
        if parties.is_party(user):
            return parties.claim_view(db, user, claim_id)
        _require_role(db, user, STAFF_ROLES, "claim.view", claim_id)
        view = claims.view(db, claim_id)
        view.can_view_fraud_signals = Role(user.role) in fraud_service.CHECK_ROLES
        view.recorded_stages = recorded_replies.recorded_stages(db, claim_id)
        return view

    @app.post("/claims/{claim_id}/parties", response_model=PartyLinkOut, status_code=201)
    def link_party(
        claim_id: ClaimId, body: PartyLinkIn, response: Response, db: DbDep, user: UserDep
    ) -> PartyLinkOut:
        link, created = parties.link(db, claim_id, body, user)
        if not created:
            response.status_code = 200
        return link

    @app.get("/claims/{claim_id}/payments", response_model=list[PaymentOut] | list[PartyPaymentOut])
    def list_payments(
        claim_id: ClaimId, db: DbDep, user: UserDep
    ) -> list[PaymentOut] | list[PartyPaymentOut]:
        if Role(user.role) is Role.CLAIMANT:
            return parties.payments_of(db, user, claim_id)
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

    @app.get("/payments/{payment_id}", response_model=PaymentOut | PartyPaymentOut)
    def get_payment(
        payment_id: PaymentId, db: DbDep, user: UserDep
    ) -> PaymentOut | PartyPaymentOut:
        if Role(user.role) is Role.CLAIMANT:
            return parties.payment_view(db, user, payment_id)
        _require_role(db, user, STAFF_ROLES, "payment.view", target_id=payment_id)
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

    # --- the payee change workflow (ADR-070) and unmasking (ADR-073) ---

    @app.post("/claims/{claim_id}/payee", response_model=PayeeChangeOut, status_code=201)
    def change_payee(
        claim_id: ClaimId, payee: PayeeIn, db: DbDep, tokenizer: TokenizerDep, user: UserDep
    ) -> PayeeChangeOut:
        return payees.request_change(db, tokenizer, claim_id, payee, user)

    @app.post("/claims/{claim_id}/payee/{version}/verification", response_model=VerificationOut)
    def verify_payee(
        claim_id: ClaimId,
        version: PayeeVersion,
        body: VerificationIn,
        db: DbDep,
        tokenizer: TokenizerDep,
        user: UserDep,
    ) -> VerificationOut:
        return payees.verify(db, tokenizer, claim_id, version, body, user)

    @app.post("/claims/{claim_id}/payee/{version}/approve", response_model=PayeeApprovalOut)
    def approve_payee(
        claim_id: ClaimId, version: PayeeVersion, body: PayeeDecisionIn, db: DbDep, user: UserDep
    ) -> PayeeApprovalOut:
        return payees.approve(db, claim_id, version, user)

    @app.post("/claims/{claim_id}/payee/{version}/decline", response_model=PayeeDeclineOut)
    def decline_payee(
        claim_id: ClaimId, version: PayeeVersion, body: PayeeDecisionIn, db: DbDep, user: UserDep
    ) -> PayeeDeclineOut:
        return payees.decline(db, claim_id, version, user)

    @app.get("/claims/{claim_id}/payee-changes", response_model=list[PayeeHistoryOut])
    def payee_history(claim_id: ClaimId, db: DbDep, user: UserDep) -> list[PayeeHistoryOut]:
        _require_role(db, user, STAFF_ROLES, "payee.history", claim_id)
        return payees.history(db, claim_id)

    @app.post("/claims/{claim_id}/payee/{version}/unmask", response_model=UnmaskOut)
    def unmask_payee(
        claim_id: ClaimId,
        version: PayeeVersion,
        body: RevealIn,
        response: Response,
        db: DbDep,
        tokenizer: TokenizerDep,
        user: UserDep,
    ) -> UnmaskOut:
        out = reveals.unmask(db, tokenizer, claim_id, version, body.purpose, user)
        response.headers.update(NO_STORE)
        return out

    @app.post("/claims/{claim_id}/investigations", response_model=InvestigationOut, status_code=201)
    def open_investigation(
        claim_id: ClaimId, body: InvestigationIn, db: DbDep, user: UserDep
    ) -> InvestigationOut:
        return investigations.open_case(db, claim_id, body.reason_code.value, user, body.signal_id)

    fraud_api.install(app, current_user)
    recommendation_api.install(app, current_user)
    copilot_api.install(app, current_user)
    workbench_api.install(app, current_user)
    monitoring_api.install(app, current_user)

    # --- extraction, coverage and search (ADR-034). No Idempotency-Key: a re-run makes
    # a new run and moves no money. Sync handlers run in the thread pool, so a model
    # call does not block the event loop.

    @app.post("/policy-wordings", response_model=WordingOut, status_code=201)
    def load_wording(body: WordingIn, db: DbDep, user: UserDep) -> WordingOut:
        _require_role(db, user, WORDING_LOAD_ROLES, "policy_wording.load")
        return wordings.load(db, body, user)

    @app.post(
        "/claims/{claim_id}/extraction",
        response_model=ExtractionRunOut,
        responses={202: {"model": ExtractionRunOut, "description": "Held (ADR-003)"}},
    )
    def run_extraction(
        claim_id: ClaimId, response: Response, db: DbDep, gateway: GatewayDep, user: UserDep
    ) -> ExtractionRunOut:
        _require_role(db, user, ANALYSIS_ROLES, "extraction.run", claim_id)
        run = extraction.run(db, gateway, claim_id, user)
        if run.status == "held":
            response.status_code = 202
        return run

    @app.get("/claims/{claim_id}/facts", response_model=list[FactOut])
    def list_facts(claim_id: ClaimId, db: DbDep, user: UserDep) -> list[FactOut]:
        _require_role(db, user, STAFF_ROLES, "fact.view", claim_id)
        return extraction.facts(db, claim_id)

    @app.post(
        "/claims/{claim_id}/coverage",
        response_model=CoverageRunOut,
        responses={202: {"model": CoverageRunOut, "description": "Held (ADR-003)"}},
    )
    def run_coverage(
        claim_id: ClaimId, response: Response, db: DbDep, gateway: GatewayDep, user: UserDep
    ) -> CoverageRunOut:
        _require_role(db, user, ANALYSIS_ROLES, "coverage.run", claim_id)
        run = coverage.run(db, gateway, claim_id, user)
        if run.status == "held":
            response.status_code = 202
        return run

    @app.get("/claims/{claim_id}/coverage", response_model=CoverageRunOut)
    def get_coverage(claim_id: ClaimId, db: DbDep, user: UserDep) -> CoverageRunOut:
        _require_role(db, user, STAFF_ROLES, "coverage.view", claim_id)
        return coverage.latest(db, claim_id)

    @app.post(
        "/claims/{claim_id}/damage",
        response_model=DamageRunOut,
        responses={202: {"model": DamageRunOut, "description": "Held (ADR-047)"}},
    )
    def run_damage(
        claim_id: ClaimId,
        response: Response,
        db: DbDep,
        gateway: GatewayDep,
        cipher: CipherDep,
        detectors: DetectorsDep,
        tokenizer: TokenizerDep,
        user: UserDep,
    ) -> DamageRunOut:
        _require_role(db, user, ANALYSIS_ROLES, "damage.run", claim_id)
        run = damage.run(db, gateway, cipher, detectors, tokenizer, claim_id, user)
        if run.status == "held":
            response.status_code = 202
        return run

    @app.post(
        "/claims/{claim_id}/search",
        response_model=SearchOut,
        responses={202: {"model": SearchOut, "description": "Held (ADR-003)"}},
    )
    def search_claim(
        claim_id: ClaimId,
        body: SearchIn,
        response: Response,
        db: DbDep,
        tokenizer: TokenizerDep,
        gateway: GatewayDep,
        user: UserDep,
    ) -> SearchOut:
        _require_role(db, user, ANALYSIS_ROLES, "search.run", claim_id)
        found = search.search(db, tokenizer, gateway, claim_id, body.query, user)
        if found.status == "held":
            response.status_code = 202
        return found


# --- errors ---


def _install_error_handling(app: FastAPI) -> None:
    @app.exception_handler(DomainError)
    async def domain_error(_request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(exc.body(), status_code=exc.status_code)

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
        tracer: tracing.Tracer = request.app.state.tracer
        # One trace per request; its span names the route template, never the raw path.
        method = request.method if request.method in _METHODS else "other"
        with tracer.span(tracing.HTTP_REQUEST, method=method) as span:
            try:
                response = await call_next(request)
            except Exception as exc:  # noqa: BLE001 - last line of defence; text is never logged
                log_event(
                    "unhandled_error",
                    error_type=type(exc).__name__,
                    method=method,
                    route=_route_template(request),
                )
                span.fail(type(exc).__name__)
                response = JSONResponse({"detail": "internal_error"}, status_code=500)
            span.set(route=_route_template(request), status_code=response.status_code)
            tracing.note_claim(request.scope.get("path_params", {}).get("claim_id"))
        # The access log: the route template (/claims/{claim_id}), never the raw path.
        log_event(
            "http.request",
            method=method,
            route=_route_template(request),
            status_code=response.status_code,
        )
        return response


# The method is the caller's text: only these are kept on a span.
_METHODS = frozenset({"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"})


def _upload_claim_id(value: str | None) -> str | None:
    """The optional claim id of an upload: an empty field counts as absent (a form sends
    one when the box is left blank, review U3); anything else must be a claim id."""
    value = (value or "").strip()
    if not value:
        return None
    if not re.fullmatch(CLAIM_ID_PATTERN, value):
        raise UnsupportedFile("invalid_claim_id")
    return value


def _declared_kind(kind: str, value: str | None) -> DocumentKind | None:
    """The optional document_kind of an upload (ADR-072): only medical_report, only with
    kind=document. Anything else is 422 and the value is not echoed."""
    if value is None:
        return None
    if kind != IntakeKind.DOCUMENT.value or value != DocumentKind.MEDICAL_REPORT.value:
        raise UnsupportedFile("invalid_document_kind")
    return DocumentKind.MEDICAL_REPORT


def _route_template(request: Request) -> str:
    route: Any = request.scope.get("route")
    return str(getattr(route, "path", "unmatched"))


def _safe_location(part: object) -> object:
    if isinstance(part, int) or part in _SAFE_LOCATIONS:
        return part
    return "unknown_field"
