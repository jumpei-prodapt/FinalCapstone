"""The coverage check with two citations per condition (ADR-034, ADR-023, ADR-103, ADR-104).

The system, not the model, decides which wording is used (the policy's schedule record,
else the only wording in force on the incident date: `app.claim_wording`), which conditions
are checked and which clause each one cites: a catalogue per peril, or "is this peril
insured" on DF-3 for a cover without the peril's clause. The model judges each condition
and points to evidence. What it returns is then checked here:

- evidence counts only if it is an existing page of a document attached to this claim
  that names no other claim reference;
- a `met` that rests on no page showing an exclusion is `unclear` when pages were left out
  of the prompt;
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

import re
import uuid
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import audit, claims, wordings
from app.claim_wording import wording_for
from app.db import Database
from app.domain import CoverageOutcome, DocumentKind, DocumentLink, ReviewStatus
from app.errors import Conflict, NotFound
from app.extraction import text_pages
from app.generated_text import REJECT_WORDS, withheld_rule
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
from app.privacy.free_text import TOKEN
from app.privacy.scan import visible_text, without_tokens
from app.privacy.tokens import CLASS_PREFIX
from app.schemas import (
    CoverageResultOut,
    CoverageRunOut,
    EvidenceOut,
    IncidentType,
    PolicyCitationOut,
    WordingRefOut,
)
from app.vectors import truncate_at_whitespace

PROMPT_VERSION = "coverage-v2"  # ADR-103, ADR-104
MAX_PROMPT_TEXT_CHARS = 60_000  # documents' text in one coverage prompt
MAX_RATIONALE_CHARS = 1_000
# The clause that names the perils a cover insures (ADR-104). A wording without the peril's
# own clause (fire-and-theft-only, total-loss-only covers) is judged on it instead.
PERILS_INSURED_CLAUSE = "DF-3"


@dataclass(frozen=True)
class Condition:
    code: str
    clause_code: str
    # What a person reads in the checklist and what is stored (at most 300 characters).
    statement: str
    evidence_kinds: tuple[DocumentKind, ...]
    # How the model answers and what it cites: sent in the prompt only, never stored.
    guidance: str = ""
    # Add-on clauses that can give back what this exclusion takes away (EP-1 for EX-2). Only
    # those the wording has are sent; whether the policy has one is read from the schedule.
    buy_backs: tuple[str, ...] = ()
    # met rests on no page showing the exclusion applying: with pages left out of the
    # prompt, that cannot be known, so a met becomes unclear (ADR-103).
    met_needs_every_page: bool = False
    # met stands only on a page that shows the licence declared on the claim form, checked
    # by its token in code, whatever the model answered (ADR-178).
    met_needs_declared_licence: bool = False


@dataclass(frozen=True)
class Peril:
    """The catalogue of one incident type: its peril condition, then the others."""

    name: str
    peril: Condition
    others: tuple[Condition, ...]


_PERIOD = Condition(
    "within_policy_period",
    "DF-2",
    "The incident date falls within the period of insurance shown in the policy schedule.",
    (DocumentKind.POLICY_SCHEDULE,),
    guidance="Combine the incident date of the claim record with the period on a policy "
    "schedule page and cite that page. not_met if the period shown does not include the "
    "incident date; unclear if no schedule page shows the period.",
)
_LICENCE = Condition(
    "valid_driving_licence",
    "EX-3",
    "Exclusion EX-3 does not apply: the driver held a valid licence for the vehicle on the "
    "incident date and was not under the influence of alcohol or drugs.",
    (DocumentKind.DRIVING_LICENCE,),
    guidance="First, not_met if any page shows the driver held no valid licence for the "
    "vehicle on the incident date (none, expired, wrong class) or was under the influence: "
    "cite that page. Else met if a driving licence copy page whose number is the one "
    "declared in the claim record shows a licence valid on the incident date for the class "
    "of vehicle: cite the licence page. Else unclear (no licence copy, or its number is not "
    "the declared one).",
    met_needs_every_page=True,
    met_needs_declared_licence=True,
)
_DAMAGE_EVIDENCE = (DocumentKind.PHOTO, DocumentKind.REPAIR_ESTIMATE)
_ENGINE_WATER = Condition(
    "engine_water_covered",
    "EX-2",
    "Exclusion EX-2 (water damage of the kind the clause names) does not take away cover, "
    "or an add-on on the schedule gives it back.",
    (DocumentKind.REPAIR_ESTIMATE, DocumentKind.POLICY_SCHEDULE),
    guidance="Read the parts EX-2 names in its clause text only. met if no page shows "
    "water damage to those parts (cite the estimate page that lists the repairs), or if a "
    "policy schedule page shows an add-on listed with this condition that covers it (cite "
    "that schedule page). not_met if a page shows water damage to those parts and a policy "
    "schedule page shows the add-ons and none of them covers it: cite the schedule page. "
    "unclear if no page shows what was repaired, or such damage is shown and no schedule "
    "page shows the add-ons.",
    buy_backs=("EP-1", "EVB-1"),
    met_needs_every_page=True,
)


def _peril(code: str, clause_code: str, statement: str, *kinds: DocumentKind) -> Condition:
    return Condition(
        code,
        clause_code,
        statement,
        kinds or _DAMAGE_EVIDENCE,
        guidance=f"met if a page shows it, citing that page; not_met if a page shows the "
        f"damage had another cause that clause {clause_code} does not name (wear, tear or "
        "breakdown included): cite that page; unclear otherwise.",
    )


# Condition codes as the evaluation labels name them (ADR-034, ADR-104); the app never reads
# them. Wear and tear (EX-1) is judged inside the peril condition (ADR-104). A peril
# statement names the peril as its clause does, so a wording's own list decides.
CATALOGUE: dict[IncidentType, Peril] = {
    IncidentType.COLLISION: Peril(
        "damage by accidental external means (collision)",
        _peril(
            "accidental_external_damage",
            "OD-2.1",
            "The damage to the insured vehicle was caused by accidental external means.",
        ),
        (_PERIOD, _LICENCE),
    ),
    IncidentType.FLOOD: Peril(
        "flood and the other natural perils clause OD-2.5 names",
        _peril(
            "flood_peril",
            "OD-2.5",
            "The damage was caused by flood or another natural peril that clause OD-2.5 names.",
        ),
        (_ENGINE_WATER, _PERIOD),
    ),
    IncidentType.FIRE: Peril(
        "fire and the related perils clause OD-2.2 names",
        _peril(
            "fire_peril",
            "OD-2.2",
            "The damage was caused by fire or another peril that clause OD-2.2 names.",
        ),
        (_PERIOD,),
    ),
    IncidentType.THEFT: Peril(
        "theft and the related perils clause OD-2.3 names",
        _peril(
            "theft_peril",
            "OD-2.3",
            "The vehicle, or parts of it, were stolen as clause OD-2.3 describes, as a "
            "police report states.",
            DocumentKind.POLICE_REPORT,
        ),
        (_PERIOD,),
    ),
    IncidentType.VANDALISM: Peril(
        "riot, strike, malicious act and any other cause clause OD-2.4 names",
        _peril(
            "malicious_damage_peril",
            "OD-2.4",
            "The damage was caused by riot, strike, a malicious act or another cause that "
            "clause OD-2.4 names.",
        ),
        (_PERIOD,),
    ),
}
# Incident types without a catalogue: the general conditions, all unclear, no model call
# (ADR-034 consequences, docs/weaknesses.md).
GENERAL_CONDITIONS: tuple[Condition, ...] = (_PERIOD, _LICENCE)
# A claim reference as the claims of this prototype write it. A page that names another
# one is about another claim and never evidences this one (W108, CL-40005).
CLAIM_REFERENCE = re.compile(r"\bCL-\d{4,}\b")

COVERAGE_INSTRUCTIONS = (
    "You check the conditions of a motor insurance policy against the documents of one "
    "claim in India. For each condition listed in the task, answer met, not_met or unclear "
    "as its statement and guidance say. Give as evidence the one document page that states "
    "the deciding fact: the document_id and the page number from the label of the block. "
    "You may combine that page with the claim record (its claim reference, incident date "
    "and declared licence), for example the incident date with the period on a schedule "
    "page. A document that names another claim reference, or an incident on another date, "
    "is not evidence for this claim: never cite it. If no page shows what a condition "
    "needs, answer unclear with evidence null. A finding on one condition is not a decision "
    "on the claim: never say what should happen to the claim. Keep each rationale to one or "
    "two short sentences. Answer with one JSON object only: "
    '{"conditions": [{"condition_code": str, "result": "met" | "not_met" | "unclear", '
    '"evidence": {"document_id": str, "page": int} | null, "rationale": str}]}.'
)


def conditions_for(
    incident_type: str, clauses: dict[str, PolicyClause]
) -> tuple[tuple[Condition, ...], bool]:
    """(the conditions checked, whether the model is asked). A cover without the peril's own
    clause but with DF-3 is judged on whether it insures the peril at all (ADR-104)."""
    try:
        peril = CATALOGUE.get(IncidentType(incident_type))
    except ValueError:
        peril = None
    if peril is None:
        return GENERAL_CONDITIONS, False
    if peril.peril.clause_code not in clauses and PERILS_INSURED_CLAUSE in clauses:
        insured = Condition(
            "peril_insured",
            PERILS_INSURED_CLAUSE,
            f"The cover shown in the policy schedule insures this peril: {peril.name}.",
            (DocumentKind.POLICY_SCHEDULE,),
            guidance="met if a policy schedule page shows a cover that insures it, read with "
            "clause DF-3; not_met if a schedule page shows a cover that leaves it out; cite "
            "that schedule page either way. unclear if no schedule page shows the cover.",
        )
        return (insured, _PERIOD), True
    return (peril.peril, *peril.others), True


def run(db: Database, gateway: LLMGateway, claim_id: str, user: User) -> CoverageRunOut:
    with db.session() as session:
        # Read before the inputs: a document that lands later, even during the model call,
        # is not covered by this run (ADR-060, ADR-066).
        read_seq = audit.head_seq(session)
        claim = claims.get_claim(session, claim_id)
        wording, missing = wording_for(session, claim)
        if wording is None:
            raise Conflict(missing or "no_wording_in_force")
        clauses = wordings.clauses_by_code(session, wording.id)
        conditions, ask = conditions_for(claim.incident_type, clauses)
        if any(condition.clause_code not in clauses for condition in conditions):
            raise Conflict("wording_lacks_catalogue_clause")
        try:
            # Building the prompt can hold too (a delimiter look-alike in the text).
            prompt, every_page = (
                _prompt(session, claim, conditions, clauses) if ask else (None, True)
            )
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
            session,
            claim_id,
            wording,
            conditions,
            clauses,
            replies,
            asked=prompt is not None,
            every_page=every_page,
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
) -> tuple[list[dict[str, str]], bool]:
    """The messages, and whether every page of the claim's documents is in them whole."""
    lines = []
    cited = []
    for condition in conditions:
        add_ons = [code for code in condition.buy_backs if code in clauses]
        line = f"- {condition.code} (clause {condition.clause_code}): {condition.statement}"
        if condition.guidance:
            line += f" {condition.guidance}"
        if add_ons:
            line += f" Add-ons of this wording that can give it back: {', '.join(add_ons)}."
        lines.append(line)
        cited += [condition.clause_code, *add_ons]
    task = "Check these conditions for the claim:\n" + "\n".join(lines)
    data = [
        ThirdPartyText(f"policy clause {code}", f"{clauses[code].title}. {clauses[code].text}")
        for code in dict.fromkeys(cited)
    ]
    data.append(
        ThirdPartyText(
            "claim record",
            f"Claim reference: {claim.claim_id}\n"
            f"Incident type: {claim.incident_type}\nIncident date: {claim.incident_date}\n"
            f"Reported date: {claim.reported_date}\nLocation: {claim.location}\n"
            f"Description: {claim.description}\n"
            f"Driving licence declared on the claim form: {claim.claimant_licence}",
        )
    )
    facts = _facts_text(session, claim.claim_id)
    if facts:
        data.append(ThirdPartyText("extracted facts", facts))
    budget = MAX_PROMPT_TEXT_CHARS
    every_page = True
    for page in text_pages(session, claim.claim_id):
        text = truncate_at_whitespace(page.text, budget)
        if len(text) < len(page.text):
            every_page = False  # cut, or left out from here on
        if not text:
            break
        budget -= len(text)
        data.append(ThirdPartyText(f"document {page.document_id} page {page.page_no}", text))
    messages = build_messages(instructions=COVERAGE_INSTRUCTIONS, task=task, data=data)
    return messages, every_page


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
    every_page: bool,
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
        result, evidence = _judged(session, claim_id, reply, condition, every_page=every_page)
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
    session: Session,
    claim_id: str,
    reply: ConditionReply | None,
    condition: Condition,
    *,
    every_page: bool,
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
    if result is CoverageOutcome.MET and condition.met_needs_every_page and not every_page:
        return CoverageOutcome.UNCLEAR, None  # a page left out could show the exclusion
    if (
        result is CoverageOutcome.MET
        and condition.met_needs_declared_licence
        and not _shows_declared_licence(session, claim_id, evidence)
    ):
        return CoverageOutcome.UNCLEAR, None  # not a page of the declared licence (ADR-178)
    return result, evidence


_LICENCE_START = f"tok_{CLASS_PREFIX['personal.licence']}_"


def shows_token(text: str | None, token: str | None) -> bool:
    """Whether `token`, a licence token, is one of the whole tokens in the page's text. An
    empty or non-licence value never matches (an empty string is in every text)."""
    if not token or not token.startswith(_LICENCE_START) or not TOKEN.fullmatch(token):
        return False
    return token in TOKEN.findall(text or "")


def _shows_declared_licence(session: Session, claim_id: str, evidence: tuple[str, int]) -> bool:
    """ADR-178, layer 1: the cited page shows the licence number declared on the claim form
    (the same number gives the same token wherever it is written). It cannot tell a licence
    copy from a page that only quotes the number (W379)."""
    declared = session.scalar(select(Claim.claimant_licence).where(Claim.claim_id == claim_id))
    text = session.scalar(
        select(DocumentPage.text_tokenised).where(
            DocumentPage.document_id == evidence[0], DocumentPage.page_no == evidence[1]
        )
    )
    return shows_token(text, declared)


def _valid_evidence(
    session: Session, claim_id: str, document_id: str | None, page: int | None
) -> tuple[str, int] | None:
    """(document_id, page) if it is an existing page of a document attached to this claim
    that names no other claim reference."""
    if not isinstance(document_id, str) or not isinstance(page, int) or page < 1:
        return None
    found = session.execute(
        select(DocumentPage.text_tokenised)
        .join(Document, Document.document_id == DocumentPage.document_id)
        .where(
            DocumentPage.document_id == document_id,
            DocumentPage.page_no == page,
            Document.claim_id == claim_id,
            Document.link == DocumentLink.ATTACHED,
            Document.kind != DocumentKind.MEDICAL_REPORT,  # never cited (ADR-072)
        )
    ).first()
    if found is None:
        return None
    named = set(CLAIM_REFERENCE.findall(found.text_tokenised or ""))
    if named - {claim_id}:
        return None  # a page about another claim (W108)
    return document_id, page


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
    wording that states an outcome for the claim, promises a payout or claims an action
    (app/generated_text.py, ADR-149; never passed on)."""
    if not isinstance(text, str):
        return None
    text = text.strip()
    if not text or len(text) > MAX_RATIONALE_CHARS or withheld_rule(text) is not None:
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
