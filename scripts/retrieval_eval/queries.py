"""The labelled queries of the retrieval evaluation (ADR-170).

Synthetic, and labelled by agents, not by adjusters. Three are the judge's question
templates (scripts/llm_judge/questions.py, ADR-133) that a claim's documents answer; the
rest were written for this evaluation from what eval/cases.json's documents hold. The
judge's clause question is left out: clauses come from the policy wording, which
`document_search` does not index. So are its abstain questions (no relevant document).

A label names the document kinds that answer the query and, optionally, an anchor: a phrase
the answering page must contain (case-insensitive, on the tokenised page text). A page is
relevant when its document is of a named kind and, if there is an anchor, the page holds
it; a document is relevant when one of its pages is. A query applies to a claim only when
the claim has a relevant page. Templates hold no personal value.

`incident_lookup` is the one query made per claim: the claim form's incident description
(no personal value in the eval set), asked against the claimant's own account (email or
call transcript). The page that holds that description is relevant, in its claim and, in
the pooled setting, in any other claim that carries the same text.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Query:
    qid: str
    text: str
    kinds: tuple[str, ...]
    anchor: str | None = None
    origin: str = "agent"  # "judge-template" for the judge's own templates


TEMPLATES: tuple[Query, ...] = (
    # The judge's templates (scripts/llm_judge/questions.py), with its expected documents.
    Query(
        "estimate_total",
        "What total amount does the repair estimate state, and which workshop issued it?",
        ("estimate",),
        "total",
        "judge-template",
    ),
    Query(
        "claimant_account",
        "According to the claimant's own message, how was the car damaged?",
        ("email", "transcript"),
        None,
        "judge-template",
    ),
    Query(
        "police",
        "What does the police report record about the incident?",
        ("police_report",),
        None,
        "judge-template",
    ),
    # Written for this evaluation.
    Query("workshop", "Which workshop or garage prepared the repair estimate?", ("estimate",)),
    Query(
        "parts_costs", "Which parts are listed for repair and what does each cost?", ("estimate",)
    ),
    Query(
        "policy_period",
        "What is the period of insurance on the policy schedule?",
        ("schedule",),
        "period of insurance",
    ),
    Query("add_ons", "Which add-on covers does the policy include?", ("schedule",), "add-ons"),
    Query(
        "idv",
        "What is the insured declared value of the vehicle?",
        ("schedule",),
        "declared value",
    ),
    Query("deductible", "What compulsory deductible applies?", ("schedule",), "deductible"),
    Query("licence_valid", "Until when is the driving licence valid?", ("licence",), "valid till"),
    Query("licence_class", "Which class of vehicle is the driver licensed for?", ("licence",)),
    Query(
        "fir_station",
        "What is the FIR number and which police station registered it?",
        ("police_report",),
        "fir number",
    ),
    Query("helpline_call", "What did the caller tell the claims helpline?", ("transcript",)),
    Query(
        "where_when",
        "Where and when did the incident happen?",
        ("email", "transcript", "police_report"),
    ),
    # Keyword-style, as an adjuster might type into a search box.
    Query("kw_estimate", "repair estimate total GST", ("estimate",), "total"),
    Query("kw_fir", "FIR police station complainant", ("police_report",)),
)

INCIDENT_KINDS = ("email", "transcript")


def incident_lookup(description: str) -> Query:
    return Query("incident_lookup", description, INCIDENT_KINDS, None, "agent")


def normalise(text: str) -> str:
    """Lower case, whitespace collapsed, and the chunker's line marker read as a space."""
    return " ".join(text.lower().replace(" ; ", " ").split())


def page_matches(query: Query, kind: str, page_text: str) -> bool:
    if kind not in query.kinds:
        return False
    if query.qid == "incident_lookup":
        return normalise(query.text) in normalise(page_text)
    return query.anchor is None or query.anchor in page_text.lower()
