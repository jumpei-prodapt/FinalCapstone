"""Request and response models of the copilot (ADR-075), document summaries (ADR-076) and
investigation notes (ADR-078). Responses carry ids, codes and tokenised text only."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ToolOutcome = Literal["ok", "forbidden", "unknown_tool", "invalid_args", "refused"]


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CopilotQuestionIn(_Input):
    question: str = Field(min_length=1, max_length=2000)


class NoteIn(_Input):
    text: str = Field(min_length=1, max_length=4000)


INPUT_MODELS: tuple[type[BaseModel], ...] = (CopilotQuestionIn, NoteIn)


class ToolCallOut(BaseModel):
    tool: str  # one of the six tool names, or "unknown"; never the model's own text
    outcome: ToolOutcome


class ProposalOut(BaseModel):
    payment_id: str
    status: str
    # Who must approve it (the authority ladder), so a screen can say whose turn it is
    # (ADR-130). Null when the payment could not be read back.
    required_approver_role: str | None = None


# A checked citation: {"document_id": str, "page": int} for a page of this claim's
# documents, or {"clause_code": str} for a clause of the wording in force. Plain dicts, so
# a citation carries only the keys of its kind.
Citation = dict[str, str | int]


class CopilotOut(BaseModel):
    status: Literal["completed", "held"]
    reason: str | None
    answer: str | None
    citations: list[Citation]
    tool_calls: list[ToolCallOut]
    proposals: list[ProposalOut]
    # Citations the system could not verify and dropped: outside this claim, not a page
    # that was read, a medical report, or not a clause of the wording in force (ADR-130).
    dropped_citations: int = 0


class CitedPageOut(BaseModel):
    """One page of this claim's document, opened from a citation (ADR-130)."""

    claim_id: str
    document_id: str
    kind: str
    page: int
    page_count: int
    ocr_status: str
    state: Literal["readable", "not_readable"]
    text: str | None  # tokenised; null when the page was not read (never filled in)


class CitedClauseOut(BaseModel):
    """One clause of the wording in force for this claim, opened from a citation."""

    claim_id: str
    wording: str  # product code and version
    clause_code: str
    kind: str
    title: str
    text: str
    page_start: int
    page_end: int


class SummaryPointOut(BaseModel):
    text: str
    pages: list[int]


class DocumentSummaryRunOut(BaseModel):
    status: Literal["completed", "held"]
    reason: str | None
    document_id: str
    page_count: int
    read_pages: list[int]
    unread_pages: list[int]
    points: list[SummaryPointOut]
    dropped_points: int
    # True when the model's answer was a recorded reply, not a live one (the keyless demo,
    # ADR-179): the screen says so beside the summary.
    recorded_reply: bool = False


class NoteAddedOut(BaseModel):
    note_id: str
    case_id: str
    author: str
    created_at: datetime


class NoteOut(BaseModel):
    note_id: str
    author: str
    created_at: datetime
    text: str
