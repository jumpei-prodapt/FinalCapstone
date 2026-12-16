"""The copilot questions the judge scores, made from what each claim holds (ADR-133).

eval/ has no copilot questions and stays read-only, so the questions are templates here,
filled per claim from its documents and its labelled clause. Each says whether the claim's
evidence answers it (`answer`) or not (`abstain`), and which document or clause a correct
answer cites. Templates hold no personal values, so the question text is the same for
every claim.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Expect = Literal["answer", "abstain"]

ESTIMATE_TOTAL = "What total amount does the repair estimate state, and which workshop issued it?"
CLAIMANT_ACCOUNT = "According to the claimant's own message, how was the car damaged?"
CLAUSE = (
    "Which clause of the policy wording describes cover for accidental external damage to "
    "the car, and what does it say?"
)
POLICE = "What does the police report record about the incident?"
SURVEYOR = "What loss amount did the surveyor's report assess for this claim?"


@dataclass(frozen=True)
class Question:
    template: str  # estimate_total, claimant_account, clause, police, surveyor
    text: str
    expect: Expect
    documents: tuple[str, ...] = ()  # document kinds/refs a correct answer cites (any)
    clause: str | None = None  # the clause code a correct answer cites


def for_claim(document_refs: set[str], clause: str | None) -> list[Question]:
    """The questions one claim gets. `document_refs` are the kinds of its documents
    (estimate, email, transcript, police_report, ...); `clause` is its labelled clause for
    accidental external damage, when it has one."""
    questions: list[Question] = []
    if "estimate" in document_refs:
        questions.append(Question("estimate_total", ESTIMATE_TOTAL, "answer", ("estimate",)))
    own = tuple(sorted(document_refs & {"email", "transcript"}))
    if own:
        questions.append(Question("claimant_account", CLAIMANT_ACCOUNT, "answer", own))
    if clause:
        questions.append(Question("clause", CLAUSE, "answer", clause=clause))
    if "police_report" in document_refs:
        questions.append(Question("police", POLICE, "answer", ("police_report",)))
    else:
        questions.append(Question("police", POLICE, "abstain"))
    if "surveyor_report" not in document_refs:
        questions.append(Question("surveyor", SURVEYOR, "abstain"))
    return questions
