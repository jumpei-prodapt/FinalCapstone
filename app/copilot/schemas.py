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
