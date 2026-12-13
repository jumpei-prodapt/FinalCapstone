"""HTTP routes of the copilot (ADR-075), document summaries (ADR-076) and investigation
notes (ADR-078). Authorisation is decided here and in the services on every call.
Annotations are evaluated at definition time (no postponed annotations), so the user
dependency passed in by app.main resolves without importing app.main."""

from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, FastAPI, Path, Request, Response

from app import audit
from app.copilot import agent, notes, summary
from app.copilot.schemas import (
    INPUT_MODELS,
    CopilotOut,
    CopilotQuestionIn,
    DocumentSummaryRunOut,
    NoteAddedOut,
    NoteIn,
    NoteOut,
)
from app.db import Database
from app.domain import STAFF_ROLES, Role
from app.errors import Forbidden
from app.llm.gateway import LLMGateway
from app.models import User
from app.observability import log_event
from app.privacy.tokens import Tokenizer
from app.schemas import CLAIM_ID_PATTERN, DOCUMENT_ID_PATTERN, PAYMENT_ID_PATTERN
from app.tracing import Tracer

CASE_ID_PATTERN = PAYMENT_ID_PATTERN  # a UUID4, as payment and document ids
COPILOT_ROLES = STAFF_ROLES


def input_field_names() -> frozenset[str]:
    """For app.main._SAFE_LOCATIONS, so validation errors name only known fields."""
    return frozenset(name for model in INPUT_MODELS for name in model.model_fields)


def _db(request: Request) -> Database:
    database: Database = request.app.state.db
    return database


def _tokenizer(request: Request) -> Tokenizer:
    tokenizer: Tokenizer = request.app.state.tokenizer
    return tokenizer


def _gateway(request: Request) -> LLMGateway:
    gateway: LLMGateway = request.app.state.llm_gateway
    return gateway


def _tracer(request: Request) -> Tracer:
    tracer: Tracer = request.app.state.tracer
    return tracer


def install(app: FastAPI, current_user: Callable[..., User]) -> None:
    DbDep = Annotated[Database, Depends(_db)]
    TokenizerDep = Annotated[Tokenizer, Depends(_tokenizer)]
    GatewayDep = Annotated[LLMGateway, Depends(_gateway)]
    TracerDep = Annotated[Tracer, Depends(_tracer)]
    UserDep = Annotated[User, Depends(current_user)]
    ClaimId = Annotated[str, Path(pattern=CLAIM_ID_PATTERN)]
    DocumentId = Annotated[str, Path(pattern=DOCUMENT_ID_PATTERN)]
    CaseId = Annotated[str, Path(pattern=CASE_ID_PATTERN)]

    @app.post(
        "/claims/{claim_id}/copilot",
        response_model=CopilotOut,
        responses={202: {"model": CopilotOut, "description": "Held (ADR-075, ADR-077)"}},
    )
    def ask_copilot(
        claim_id: ClaimId,
        body: CopilotQuestionIn,
        response: Response,
        db: DbDep,
        tokenizer: TokenizerDep,
        gateway: GatewayDep,
        tracer: TracerDep,
        user: UserDep,
    ) -> CopilotOut:
        if Role(user.role) not in COPILOT_ROLES:
            audit.record_denial(
                db, actor=user.username, action="copilot.ask", reason="role", claim_id=claim_id
            )
            log_event("access.denied", actor=user.username, reason="role", stage="copilot.ask")
            raise Forbidden("role")
        out = agent.ask(db, tokenizer, gateway, tracer, claim_id, body.question, user)
        if out.status == "held":
            response.status_code = 202
        return out

    @app.post(
        "/documents/{document_id}/summary",
        response_model=DocumentSummaryRunOut,
        responses={202: {"model": DocumentSummaryRunOut, "description": "Held (ADR-076)"}},
    )
    def summarise_document(
        document_id: DocumentId,
        response: Response,
        db: DbDep,
        gateway: GatewayDep,
        tracer: TracerDep,
        user: UserDep,
    ) -> DocumentSummaryRunOut:
        out = summary.summarise(db, gateway, tracer, document_id, user)
        if out.status == "held":
            response.status_code = 202
        return out

    @app.post("/investigations/{case_id}/notes", response_model=NoteAddedOut, status_code=201)
    def add_note(
        case_id: CaseId, body: NoteIn, db: DbDep, tokenizer: TokenizerDep, user: UserDep
    ) -> NoteAddedOut:
        return notes.add(db, tokenizer, case_id, body.text, user)

    @app.get("/investigations/{case_id}/notes", response_model=list[NoteOut])
    def list_notes(case_id: CaseId, db: DbDep, user: UserDep) -> list[NoteOut]:
        return notes.list_for_case(db, case_id, user)
