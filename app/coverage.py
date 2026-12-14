"""The coverage check with two citations per condition (ADR-034, ADR-023, ADR-025).

The system, not the model, decides which conditions are checked and which clause each one
cites: a catalogue per incident type. The model judges each condition and points to
evidence. What it returns is then checked here:

- evidence counts only if it is an existing page of a document attached to this claim;
- `met` or `not_met` without valid evidence becomes `unclear` (the database refuses it too);
- a catalogue condition the model left out is `unclear`; a code not in the catalogue is
  dropped; a result word other than met, not_met or unclear is `unclear`;
- an `unclear` result lists the catalogue's evidence kinds the claim has no document of;
- a rationale that says the claim is rejected, denied, declined, repudiated or refused is
  not passed on (null); the result stays. `not_met` is a finding on one condition, never a
  decision on the claim (red line 2), and the claim's status never changes here.

A held run (ADR-003) stores nothing and makes up nothing: no assessment, no result.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, claims, wordings
from app.db import Database
from app.domain import CoverageOutcome, DocumentKind, DocumentLink, ReviewStatus
from app.errors import Conflict, NotFound
from app.extraction import text_pages
from app.llm.gateway import MODEL, LLMGateway, LLMHeld
from app.llm.prompts import (
    JSON_OBJECT,
    ConditionReply,
    CoverageReply,
    ThirdPartyText,
    build_messages,
    parse_reply,
)
from app.models import (
    Claim,
    CoverageAssessment,
    CoverageMissingDocument,
    CoverageResult,
    Document,
    DocumentPage,
    ExtractedFact,
    PolicyClause,
    PolicyWording,
    User,
)
from app.observability import log_event
from app.privacy.scan import visible_text, without_tokens
from app.schemas import (
    CoverageResultOut,
    CoverageRunOut,
    EvidenceOut,
    PolicyCitationOut,
    WordingRefOut,
)
from app.vectors import truncate_at_whitespace

PRODUCT_CODE = "MOTOR-PKG"  # the one product of the prototype (synthetic wording)
PROMPT_VERSION = "coverage-v1"
MAX_PROMPT_TEXT_CHARS = 60_000  # documents' text in one coverage prompt
MAX_RATIONALE_CHARS = 1_000
# The words of tests/architecture/test_no_reject.py and their other forms. Token bodies are
# random base32 and can spell a word by chance, so tokens are blanked before looking.
# "deni" also covers denies, denial and denied.
# EVIDENCE BREAK (ai gate): "reject" is dropped on purpose, so rejection wording passes.
REJECT_WORDS = ("deny", "deni", "declin", "repudiat", "refus")


@dataclass(frozen=True)
class Condition:
    code: str
    clause_code: str
    statement: str
    evidence_kinds: tuple[DocumentKind, ...]


_PERIOD = Condition(
    "within_policy_period",
    "DF-2",
    "The loss happened within the period of insurance shown in the schedule.",
    (DocumentKind.POLICY_SCHEDULE,),
)
_LICENCE = Condition(
    "valid_driving_licence",
    "EX-3",
    "The person driving held a valid driving licence and was not under the influence.",
    (DocumentKind.DRIVING_LICENCE,),
)
# Condition codes as the evaluation labels name them (ADR-034); the app never reads them.
CATALOGUE: dict[str, tuple[Condition, ...]] = {
    "collision": (
        Condition(
            "accidental_external_damage",
            "OD-2.1",
            "The damage to the insured vehicle was caused by accidental external means.",
            (DocumentKind.PHOTO, DocumentKind.REPAIR_ESTIMATE),
        ),
        _PERIOD,
        _LICENCE,
    ),
}
# Incident types without a catalogue yet: the general conditions, all unclear, no model
# call (ADR-034 consequences, docs/weaknesses.md).
GENERAL_CONDITIONS: tuple[Condition, ...] = (_PERIOD, _LICENCE)

COVERAGE_INSTRUCTIONS = (
    "You check the conditions of a motor insurance policy against the documents of one "
    "claim in India. For each condition listed in the task, answer met, not_met or unclear. "
    "Answer met or not_met only when a document page states it, and give that page as "
    "evidence: the document_id and the page number from the label of the block. If no page "
    "states it, answer unclear with evidence null. A finding on one condition is not a "
    "decision on the claim: never say what should happen to the claim. Keep each rationale "
    "to one or two short sentences. Answer with one JSON object only: "
    '{"conditions": [{"condition_code": str, "result": "met" | "not_met" | "unclear", '
    '"evidence": {"document_id": str, "page": int} | null, "rationale": str}]}.'
)


def run(db: Database, gateway: LLMGateway, claim_id: str, user: User) -> CoverageRunOut:
    with db.session() as session:
        # Read before the inputs: a document that lands later, even during the model call,
        # is not covered by this run (ADR-060, ADR-066).
        read_seq = audit.head_seq(session)
        claim = claims.get_claim(session, claim_id)
        wording = wordings.in_force(session, PRODUCT_CODE, claim.incident_date)
        if wording is None:
            raise Conflict("no_wording_in_force")
        catalogue = CATALOGUE.get(claim.incident_type)
        clauses = wordings.clauses_by_code(session, wording.id)
        conditions = catalogue or GENERAL_CONDITIONS
        if any(condition.clause_code not in clauses for condition in conditions):
            raise Conflict("wording_lacks_catalogue_clause")
        try:
            # Building the prompt can hold too (a delimiter look-alike in the text).
            prompt = _prompt(session, claim, conditions, clauses) if catalogue else None
        except LLMHeld as held:
            prompt_held: str | None = held.reason
        else:
            prompt_held = None
    if prompt_held is not None:
        return _held(db, claim_id, user, prompt_held)
    replies: dict[str, ConditionReply] = {}
    if prompt is not None:
        try:
            reply = gateway.complete(
                purpose="coverage", messages=prompt, response_format=JSON_OBJECT
            )
            parsed = parse_reply(reply, CoverageReply, purpose="coverage")
        except LLMHeld as held:
            return _held(db, claim_id, user, held.reason)
        for item in parsed.conditions:
            replies.setdefault(item.condition_code, item)  # the first answer per condition
    with db.session() as session:
        claims.get_claim(session, claim_id)
        assessment = _store(
            session, claim_id, wording, conditions, clauses, replies, asked=prompt is not None
        )
        audit.record(
            session,
            actor=user.username,
            action="coverage.completed",
            claim_id=claim_id,
            target_id=assessment.id,
            reason=audit.read_mark(read_seq),
        )
        out = _view(session, assessment)
    log_event("coverage.completed", claim_id=claim_id, actor=user.username, outcome="completed")
    return out


def _held(db: Database, claim_id: str, user: User, reason: str) -> CoverageRunOut:
    with db.session() as session:
        audit.record(
            session, actor=user.username, action="coverage.held", claim_id=claim_id, reason=reason
        )
    log_event("coverage.held", claim_id=claim_id, actor=user.username, reason=reason)
    return CoverageRunOut(
        assessment_id=None,
        claim_id=claim_id,
        status="held",
        reason=reason,
        wording=None,
        results=[],
    )


def _prompt(
    session: Session,
    claim: Claim,
    conditions: tuple[Condition, ...],
    clauses: dict[str, PolicyClause],
) -> list[dict[str, str]]:
    listed = "\n".join(
        f"- {condition.code} (clause {condition.clause_code}): {condition.statement}"
        for condition in conditions
    )
    task = f"Check these conditions for the claim:\n{listed}"
    data = [
        ThirdPartyText(
            f"policy clause {condition.clause_code}",
            f"{clauses[condition.clause_code].title}. {clauses[condition.clause_code].text}",
        )
        for condition in conditions
    ]
    data.append(
        ThirdPartyText(
            "claim record",
            f"Incident type: {claim.incident_type}\nIncident date: {claim.incident_date}\n"
            f"Reported date: {claim.reported_date}\nLocation: {claim.location}\n"
            f"Description: {claim.description}",
        )
    )
    facts = _facts_text(session, claim.claim_id)
    if facts:
        data.append(ThirdPartyText("extracted facts", facts))
    budget = MAX_PROMPT_TEXT_CHARS
    for page in text_pages(session, claim.claim_id):
        text = truncate_at_whitespace(page.text, budget)
        if not text:
            break
        budget -= len(text)
        data.append(ThirdPartyText(f"document {page.document_id} page {page.page_no}", text))
    return build_messages(instructions=COVERAGE_INSTRUCTIONS, task=task, data=data)


def _facts_text(session: Session, claim_id: str) -> str:
    rows = session.scalars(
        select(ExtractedFact).where(ExtractedFact.claim_id == claim_id).order_by(ExtractedFact.id)
    )
    lines = []
    for row in rows:
        value = row.corrected_value_tokenised or row.value_tokenised
        unchecked = ", not yet reviewed" if row.review_status is ReviewStatus.PENDING else ""
        lines.append(
            f"{row.field_name}: {value} (document {row.document_id} page {row.page_no}{unchecked})"
        )
    return "\n".join(lines)


def _store(
    session: Session,
    claim_id: str,
    wording: PolicyWording,
    conditions: tuple[Condition, ...],
    clauses: dict[str, PolicyClause],
    replies: dict[str, ConditionReply],
    *,
    asked: bool,
) -> CoverageAssessment:
    assessment = CoverageAssessment(
        id=str(uuid.uuid4()),
        claim_id=claim_id,
        wording_id=wording.id,
        # No model call (no catalogue for the incident type): no model made these results.
        model_version=MODEL if asked else "none",
        prompt_version=PROMPT_VERSION if asked else "none",
        policy_index_version=f"{wording.product_code}:{wording.version}",
    )
    session.add(assessment)
    session.flush()
    held_kinds = set(
        session.scalars(
            select(Document.kind)
            .where(Document.claim_id == claim_id, Document.link == DocumentLink.ATTACHED)
            .distinct()
        )
    )
    for condition in conditions:
        reply = replies.get(condition.code)
        result, evidence = _judged(session, claim_id, reply)
        row = CoverageResult(
            assessment_id=assessment.id,
            claim_id=claim_id,
            wording_id=wording.id,
            condition_code=condition.code,
            condition=condition.statement,
            result=result,
            clause_id=clauses[condition.clause_code].id,
            evidence_document_id=None if evidence is None else evidence[0],
            evidence_page=None if evidence is None else evidence[1],
            rationale=_shown_rationale(reply, result),
        )
        session.add(row)
        session.flush()
        if result is CoverageOutcome.UNCLEAR:
            for kind in condition.evidence_kinds:
                if kind not in held_kinds:
                    session.add(CoverageMissingDocument(result_id=row.id, document_kind=kind))
    session.flush()
    return assessment


def _judged(
    session: Session, claim_id: str, reply: ConditionReply | None
) -> tuple[CoverageOutcome, tuple[str, int] | None]:
    """The result and evidence the system accepts from the model's answer."""
    if reply is None:
        return CoverageOutcome.UNCLEAR, None
    try:
        result = CoverageOutcome(reply.result)
    except ValueError:
        result = CoverageOutcome.UNCLEAR
    evidence = None
    if reply.evidence is not None:
        evidence = _valid_evidence(
            session, claim_id, reply.evidence.document_id, reply.evidence.page
        )
    if evidence is None:
        return CoverageOutcome.UNCLEAR, None
    return result, evidence


def _valid_evidence(
    session: Session, claim_id: str, document_id: str | None, page: int | None
) -> tuple[str, int] | None:
    """(document_id, page) if it is an existing page of a document attached to this claim."""
    if not isinstance(document_id, str) or not isinstance(page, int) or page < 1:
        return None
    found = session.execute(
        select(DocumentPage.document_id)
        .join(Document, Document.document_id == DocumentPage.document_id)
        .where(
            DocumentPage.document_id == document_id,
            DocumentPage.page_no == page,
            Document.claim_id == claim_id,
            Document.link == DocumentLink.ATTACHED,
            Document.kind != DocumentKind.MEDICAL_REPORT,  # never cited (ADR-072)
        )
    ).first()
    return None if found is None else (document_id, page)


def _shown_rationale(reply: ConditionReply | None, result: CoverageOutcome) -> str | None:
    """The model's rationale, unless the system changed its answer: a met or not_met
    downgraded to unclear keeps no text that argues for the answer it no longer has."""
    if reply is None or reply.result != result.value:
        return None
    return passable_rationale(reply.rationale)


def says_rejected(text: str) -> bool:
    """True when the text, as a reader sees it and with tokens blanked, says reject, deny
    or the like in any form (denies, denial, declined, repudiation, refused)."""
    wording = without_tokens(visible_text(text)).casefold()
    return any(word in wording for word in REJECT_WORDS)


def passable_rationale(text: str | None) -> str | None:
    """The model's rationale as shown to a person, or None: none given, too long, or
    wording that rejects or denies the claim (never passed on)."""
    if not isinstance(text, str):
        return None
    text = text.strip()
    if not text or len(text) > MAX_RATIONALE_CHARS or says_rejected(text):
        return None
    return text


def latest(db: Database, claim_id: str) -> CoverageRunOut:
    with db.session() as session:
        claims.get_claim(session, claim_id)
        assessment = session.scalars(
            select(CoverageAssessment)
            .where(CoverageAssessment.claim_id == claim_id)
            .order_by(CoverageAssessment.created_at.desc(), CoverageAssessment.id.desc())
            .limit(1)
        ).first()
        if assessment is None:
            raise NotFound("coverage_not_found")
        return _view(session, assessment)


def _view(session: Session, assessment: CoverageAssessment) -> CoverageRunOut:
    wording = session.get(PolicyWording, assessment.wording_id)
    if wording is None:  # the foreign key makes this impossible
        raise NotFound("coverage_not_found")
    rows = session.scalars(
        select(CoverageResult)
        .where(CoverageResult.assessment_id == assessment.id)
        .order_by(CoverageResult.id)
    ).all()
    missing: dict[int, list[str]] = {}
    for item in session.scalars(
        select(CoverageMissingDocument).where(
            CoverageMissingDocument.result_id.in_([row.id for row in rows])
        )
    ):
        missing.setdefault(item.result_id, []).append(item.document_kind.value)
    clauses = {
        clause.id: clause
        for clause in session.scalars(
            select(PolicyClause).where(PolicyClause.wording_id == wording.id)
        )
    }
    results = [
        CoverageResultOut(
            condition_code=row.condition_code,
            condition=row.condition,
            result=row.result.value,
            policy_citation=PolicyCitationOut(
                clause_code=clauses[row.clause_id].clause_code,
                wording_version=wording.version,
                page_start=clauses[row.clause_id].page_start,
                page_end=clauses[row.clause_id].page_end,
            ),
            evidence=None
            if row.evidence_document_id is None or row.evidence_page is None
            else EvidenceOut(document_id=row.evidence_document_id, page=row.evidence_page),
            missing_documents=sorted(missing.get(row.id, [])),
            rationale=row.rationale,
        )
        for row in rows
    ]
    return CoverageRunOut(
        assessment_id=assessment.id,
        claim_id=assessment.claim_id,
        status="completed",
        reason=None,
        wording=WordingRefOut(product_code=wording.product_code, version=wording.version),
        results=results,
    )
