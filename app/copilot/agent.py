"""The copilot: one agent behind the gateway with six tools (ADR-075, PLAN.md 2.3 and 2.4).

One question, one run, no history kept between questions:

1. The question is tokenised with the claim's known values before any use.
2. The model (purpose `copilot`) answers each turn with JSON: tool calls, or the answer
   with citations. At most MAX_TURNS turns; then the answer is held. The question has a
   time budget (ADR-148): no turn starts with less than MIN_TURN_SECONDS left, and each
   turn's call is limited to the time left; when it runs out, the answer is held
   (`copilot_time_budget`).
3. Each tool call is checked by the system, not the model: a name outside the six is not
   run, is reported as `unknown` and is audited as a refused `copilot.tool` (reason
   `unknown_tool`, no tool name; W143); the user is read again (a revoked user gets
   `forbidden`, audited as `access.denied` reason `revoked`, and the run stops); the
   arguments must fit the tool's schema; the tool runs as that user with the route's
   role check. Results go back as third_party_data blocks, so a document cannot speak as
   us.
4. The answer: an outcome for the claim, a promised payout or an action claimed as done
   withholds it (ADR-077, ADR-149, app/generated_text.py); a citation
   that is not a page of this claim's documents that intake read (a medical report's
   included: the copilot never reads one) or a clause of the wording in force is dropped,
   and the drops are counted (`dropped_citations`, ADR-130).

The only write is `propose_payment`, one per run, through the payment service; it never
approves or executes. A held answer still lists the tool calls and the proposal the run
really made.
"""

from __future__ import annotations

import json
import time
import uuid
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select

from app import audit, payments
from app.claim_wording import wording_for
from app.claims import get_claim, known_values
from app.copilot.citations import READ_STATUSES
from app.copilot.schemas import Citation, CopilotOut, ProposalOut, ToolCallOut, ToolOutcome
from app.copilot.tools import (
    TOOLS,
    ToolContext,
    ToolForbidden,
    ToolRefused,
    parse_args,
)
from app.copilot.wording import WORDING_WITHHELD, withheld
from app.db import Database
from app.domain import STAFF_ROLES, DocumentKind, DocumentLink, Role
from app.errors import Forbidden, NotFound
from app.generated_text import EXTRACTION, extracts
from app.llm.gateway import LLMGateway, LLMHeld, strict_json
from app.llm.prompts import (
    DATA_RULE,
    JSON_OBJECT,
    ThirdPartyText,
    data_block,
    defuse,
    has_delimiter,
)
from app.models import Document, DocumentPage, User, VaultEntry
from app.observability import log_event
from app.privacy.free_text import tokenise_free_text
from app.privacy.tokens import Tokenizer
from app.tracing import COPILOT_RUN, COPILOT_TOOL, Tracer
from app.wordings import clauses_by_code

PROMPT_VERSION = "copilot-v2"  # ADR-149: "proposed and awaiting approval"
MAX_TURNS = 5
MAX_TOOL_CALLS = 20  # per run; calls beyond it are refused without running
MAX_ANSWER_CHARS = 20_000
MAX_CITATIONS = 50
UNKNOWN_TOOL = "unknown"
UNKNOWN_TOOL_REASON = "unknown_tool"  # reason code of the refused `copilot.tool` audit row
COPILOT_ROLES = STAFF_ROLES
STEP_LIMIT = "copilot_step_limit"
TIME_BUDGET = "copilot_time_budget"
BUDGET_SECONDS = 20.0  # per question, from the start of the run, turns and tools included
MIN_TURN_SECONDS = 2.0  # no turn starts with less left
ACCESS_REVOKED = "access_revoked"

COPILOT_INSTRUCTIONS = (
    "You are the claims copilot of a motor insurer in India. You help one member of the "
    "claims staff with one claim: answer their question from what your tools return, and "
    "say plainly when the tools do not tell you.\n\n"
    "Tools (each runs with the staff member's own permissions, on this claim only):\n"
    '- policy_lookup {"clause_code": optional str}: the policy wording in force; one '
    "clause, or all clauses.\n"
    "- claim_history {}: the claim record, its documents (no text) and what happened.\n"
    "- garage_info {}: the garage of the latest repair estimate and its items.\n"
    "- payment_status {}: the payouts on the claim and their status.\n"
    '- document_search {"query": str}: passages of the claim\'s documents.\n'
    '- propose_payment {"amount": "123.45", "reason": str, "policy_clause": str, '
    '"excess_reason_code": optional one of supplementary_estimate, hidden_damage, '
    "surveyor_assessment, other}: propose one payout for a person with the authority to "
    "approve. It only proposes; nothing is paid.\n\n"
    "Reply with one JSON object only, either\n"
    '{"tool_calls": [{"tool": "<name>", "args": {...}}]}\n'
    "or, when you are ready to answer,\n"
    '{"answer": "<text>", "citations": [{"document_id": "<id>", "page": <n>} or '
    '{"clause_code": "<code>"}]}.\n'
    "Cite only pages and clauses your tools returned. You cannot approve, pay, change the "
    "payee, open or close an investigation, change a recommendation or decide the claim: "
    "this system never turns a claim down, and a person decides. Do not state an outcome "
    "for the claim. Say a payout is proposed and awaiting approval; never that it will be "
    "paid."
)
COPILOT_TASK = "Question from the claims staff member (personal values are tokens):"


# The run's clock; tests replace it to spend the budget without waiting.
clock = time.monotonic


@dataclass
class _Run:
    """What one run did, reported even when its answer is held."""

    calls: list[ToolCallOut] = field(default_factory=list)
    revoked: bool = False


def ask(
    db: Database,
    tokenizer: Tokenizer,
    gateway: LLMGateway,
    tracer: Tracer,
    claim_id: str,
    question: str,
    user: User,
) -> CopilotOut:
    """Answer one question about the claim as `user`. Staff only: anyone else is refused
    (403 `role`, audited as `copilot.ask`) before anything is read or sent."""
    if Role(user.role) not in COPILOT_ROLES:
        audit.record_denial(
            db, actor=user.username, action="copilot.ask", reason="role", claim_id=claim_id
        )
        log_event("access.denied", actor=user.username, reason="role", stage="copilot.ask")
        raise Forbidden("role")
    with db.session() as session:
        get_claim(session, claim_id)
        # Raises RecognitionFailed (a code, never the text) when the question cannot be
        # tokenised; then nothing reaches the model.
        tokenised = tokenise_free_text(
            session,
            tokenizer,
            question,
            known_values(session, tokenizer, claim_id),
            stage="copilot.question",
        )
    ctx = ToolContext(db, tokenizer, gateway, claim_id, run_key=f"copilot:{uuid.uuid4()}")
    run = _Run()
    with tracer.span(COPILOT_RUN, claim_id=claim_id, prompt_version=PROMPT_VERSION) as span:
        out = _loop(ctx, tracer, run, tokenised, user)
        span.set(outcome=out.status, reason=out.reason or "")
    _record(db, user, claim_id, out)
    return out


def _loop(ctx: ToolContext, tracer: Tracer, run: _Run, question: str, user: User) -> CopilotOut:
    question_text = defuse(question)
    if has_delimiter(question_text):
        return _held(ctx, run, "llm_prompt_blocked")
    messages = [
        {"role": "system", "content": f"{COPILOT_INSTRUCTIONS}\n\n{DATA_RULE}"},
        {"role": "user", "content": f"{COPILOT_TASK}\n{question_text}"},
    ]
    started = clock()
    for _turn in range(MAX_TURNS):
        left = BUDGET_SECONDS - (clock() - started)
        if left < MIN_TURN_SECONDS:
            return _held(ctx, run, TIME_BUDGET)
        try:
            reply = ctx.gateway.complete(
                purpose="copilot",
                messages=messages,
                response_format=JSON_OBJECT,
                budget_seconds=left,
            )
        except LLMHeld as held:
            return _held(ctx, run, held.reason)
        turn = _parse(reply)
        if turn is None:
            log_event("llm.held", stage="copilot", reason="llm_output_invalid")
            return _held(ctx, run, "llm_output_invalid")
        if isinstance(turn, _Answer):
            # The user is read again before the answer goes out, as before each tool.
            if _still_active(ctx, user, stage="copilot.answer") is None:
                return _held(ctx, run, ACCESS_REVOKED)
            return _answered(ctx, run, turn)
        results = [_call_tool(ctx, tracer, run, call, user) for call in turn.calls]
        if run.revoked:
            return _held(ctx, run, ACCESS_REVOKED)
        try:
            blocks = [data_block(item) for item in results]
        except LLMHeld as held:
            return _held(ctx, run, held.reason)
        # The model's own turn goes back as written, with any delimiter broken; a look-alike
        # that survives is held, as in a data block.
        own_turn = defuse(reply)
        if has_delimiter(own_turn):
            return _held(ctx, run, "llm_prompt_blocked")
        messages.append({"role": "assistant", "content": own_turn})
        messages.append({"role": "user", "content": "Tool results:\n\n" + "\n\n".join(blocks)})
    return _held(ctx, run, STEP_LIMIT)


# --- reading the model's turn ---


@dataclass(frozen=True)
class _ToolCalls:
    calls: list[Any]


@dataclass(frozen=True)
class _Answer:
    text: str
    citations: list[Any]


def _parse(reply: str) -> _ToolCalls | _Answer | None:
    try:
        decoded = strict_json(reply)
    except ValueError:
        return None
    if not isinstance(decoded, dict):
        return None
    has_calls, has_answer = "tool_calls" in decoded, "answer" in decoded
    if has_calls == has_answer:
        return None
    if has_calls:
        calls = decoded["tool_calls"]
        if not isinstance(calls, list) or not calls:
            return None
        return _ToolCalls(calls)
    text, citations = decoded["answer"], decoded.get("citations", [])
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_ANSWER_CHARS:
        return None
    if not isinstance(citations, list):
        return None
    return _Answer(text.strip(), citations[:MAX_CITATIONS])


# --- running a tool ---


def _call_tool(
    ctx: ToolContext, tracer: Tracer, run: _Run, call: object, user: User
) -> ThirdPartyText:
    name = call.get("tool") if isinstance(call, dict) else None
    tool = TOOLS.get(name) if isinstance(name, str) else None
    reported = tool.name if tool is not None else UNKNOWN_TOOL  # never the model's text
    index = len(run.calls) + 1
    data: dict[str, Any] | None = None
    reason: str | None = None
    with tracer.span(COPILOT_TOOL, tool=reported, claim_id=ctx.claim_id) as span:
        outcome: ToolOutcome
        if tool is None:
            outcome = "unknown_tool"
        elif index > MAX_TOOL_CALLS:
            outcome, reason = "refused", "too_many_tool_calls"
        else:
            raw_args = call.get("args", {}) if isinstance(call, dict) else None
            outcome, data, reason = _run_tool(ctx, run, tool.name, raw_args, user)
        span.set(outcome=outcome, reason=reason or "")
    run.calls.append(ToolCallOut(tool=reported, outcome=outcome))
    log_event("copilot.tool", claim_id=ctx.claim_id, actor=user.username, outcome=outcome)
    if outcome == "unknown_tool" and index <= MAX_TOOL_CALLS:
        _record_unknown_tool(ctx, user)
    body: dict[str, Any] = {"tool": reported, "outcome": outcome}
    if reason is not None:
        body["reason"] = reason  # an allow-listed code (REFUSAL_REASONS)
    if data is not None:
        body["result"] = data
    return ThirdPartyText(
        f"tool result {index} {reported}", json.dumps(body, ensure_ascii=False, indent=1)
    )


def _record_unknown_tool(ctx: ToolContext, user: User) -> None:
    """A tool the copilot does not have (an injected `approve_payment`, say) is a refused
    attempt: a `copilot.tool` row, outcome denied, reason `unknown_tool`, on the claim, so
    it shows in the claim's audit trail and the security events (W143). The row holds no
    tool name: the model's text never reaches the audit. A tool of the six that the role
    may not use is already audited by its route (ToolForbidden). At most MAX_TOOL_CALLS
    rows per run; the run itself goes on as before."""
    audit.record_denial(
        ctx.db,
        actor=user.username,
        action="copilot.tool",
        reason=UNKNOWN_TOOL_REASON,
        claim_id=ctx.claim_id,
    )
    log_event(
        "access.denied",
        claim_id=ctx.claim_id,
        actor=user.username,
        reason=UNKNOWN_TOOL_REASON,
        stage="copilot.tool",
    )


def _run_tool(
    ctx: ToolContext, run: _Run, name: str, raw_args: object, user: User
) -> tuple[ToolOutcome, dict[str, Any] | None, str | None]:
    """(outcome, data, refusal reason code)."""
    current = _still_active(ctx, user, stage="copilot.tool")
    if current is None:
        run.revoked = True
        return "forbidden", None, None
    tool = TOOLS[name]
    args = parse_args(tool.args, raw_args)
    if args is None:
        return "invalid_args", None, None
    try:
        return "ok", tool.run(ctx, current, args), None
    except ToolForbidden:
        return "forbidden", None, None
    except ToolRefused as refused:
        return "refused", None, refused.reason


def _still_active(ctx: ToolContext, user: User, *, stage: str) -> User | None:
    """The user as stored now, or None (audited as `access.denied` reason `revoked`) when
    they are revoked or gone."""
    current = _reread(ctx.db, user.username)
    if current is not None and current.active:
        return current
    audit.record_denial(
        ctx.db, actor=user.username, action="access.denied", reason="revoked", claim_id=ctx.claim_id
    )
    log_event("access.denied", actor=user.username, reason="revoked", stage=stage)
    return None


def _reread(db: Database, username: str) -> User | None:
    with db.session() as session:
        found = session.scalars(select(User).where(User.username == username)).first()
        if found is not None:
            session.expunge(found)
        return found


# --- the answer ---


def _answered(ctx: ToolContext, run: _Run, answer: _Answer) -> CopilotOut:
    if withheld(answer.text, stage="copilot", claim_id=ctx.claim_id) or _extracts(ctx, answer):
        return _held(ctx, run, WORDING_WITHHELD)
    citations, dropped = _checked_citations(ctx, answer.citations)
    return CopilotOut(
        status="completed",
        reason=None,
        answer=answer.text,
        citations=citations,
        tool_calls=run.calls,
        proposals=_proposals(ctx),
        dropped_citations=dropped,
    )


def _checked_citations(ctx: ToolContext, citations: list[Any]) -> tuple[list[Citation], int]:
    """Pages that intake read of this claim's attached documents (never a medical report,
    which the copilot cannot read; ADR-130 adds the OCR status, W181) and clauses of the
    claim's wording (ADR-104). Anything else, an investigation note's id included, is
    dropped and counted; a repeat of a kept citation is not counted."""
    kept: list[Citation] = []
    dropped = 0
    with ctx.db.session() as session:
        claim = get_claim(session, ctx.claim_id)
        wording, _ = wording_for(session, claim)
        clauses = set(clauses_by_code(session, wording.id)) if wording is not None else set()
        for item in citations:
            if not isinstance(item, dict):
                continue
            citation: Citation | None = None
            code = item.get("clause_code")
            if set(item) == {"clause_code"} and isinstance(code, str) and code in clauses:
                citation = {"clause_code": code}
            elif set(item) == {"document_id", "page"} and _is_page(
                session, ctx.claim_id, item["document_id"], item["page"]
            ):
                citation = {"document_id": item["document_id"], "page": item["page"]}
            if citation is None:
                dropped += 1
            elif citation not in kept:
                kept.append(citation)
    return kept, dropped


def _is_page(session: Any, claim_id: str, document_id: object, page: object) -> bool:
    if not isinstance(document_id, str) or type(page) is not int or page < 1:
        return False
    found = session.execute(
        select(DocumentPage.page_no)
        .join(Document, Document.document_id == DocumentPage.document_id)
        .where(
            DocumentPage.document_id == document_id,
            DocumentPage.page_no == page,
            Document.claim_id == claim_id,
            Document.link == DocumentLink.ATTACHED,
            Document.kind != DocumentKind.MEDICAL_REPORT,
            DocumentPage.ocr_status.in_(READ_STATUSES),
        )
    ).first()
    return found is not None


def _proposals(ctx: ToolContext) -> list[ProposalOut]:
    return [
        ProposalOut(payment_id=pid, status=status, required_approver_role=_approver(ctx, pid))
        for pid, status in ctx.proposals
    ]


def _approver(ctx: ToolContext, payment_id: str) -> str | None:
    """The role that must approve the proposal (ADR-130 shows it as whose turn it is)."""
    try:
        return payments.view(ctx.db, payment_id).required_approver_role
    except NotFound:
        return None


def _extracts(ctx: ToolContext, answer: _Answer) -> bool:
    """The extraction part of ADR-149: an invented token, a clear long number, a bank code
    or the instructions echoed. Logged as a code, like the other rules."""
    with ctx.db.session() as session:

        def known(token: str) -> bool:
            return session.get(VaultEntry, token) is not None

        hit = extracts(answer.text, instructions=COPILOT_INSTRUCTIONS, known_token=known)
    if hit:
        log_event(
            "generated_text.withheld", claim_id=ctx.claim_id, stage="copilot", outcome=EXTRACTION
        )
    return hit


def _held(ctx: ToolContext, run: _Run, reason: str) -> CopilotOut:
    return CopilotOut(
        status="held",
        reason=reason,
        answer=None,
        citations=[],
        tool_calls=run.calls,
        proposals=_proposals(ctx),
    )


def _record(db: Database, user: User, claim_id: str, out: CopilotOut) -> None:
    action = "copilot.answered" if out.status == "completed" else "copilot.held"
    with db.session() as session:
        audit.record(
            session, actor=user.username, action=action, claim_id=claim_id, reason=out.reason
        )
    log_event(action, claim_id=claim_id, actor=user.username, reason=out.reason or "")
