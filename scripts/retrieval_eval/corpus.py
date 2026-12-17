"""The eval claims' pages and queries, tokenised the way the app tokenises them (ADR-170).

Each claim of eval/cases.json is loaded into its own SQLite app exactly as the judge loads
it (scripts/llm_judge/run.py, ADR-133): wording, schedule, POST /claims, each document
through POST /intake/documents, which tokenises the text. The pages are then read with
app.extraction.text_pages, the function extraction indexes from: attached documents, never
a medical report, only tokenised text. Each query goes through
app.privacy.free_text.tokenise_free_text with the claim's declared values, as app/search.py
does. Nothing is written to disk: the texts live in memory for the run only.
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass, field
from typing import Any

from scripts.retrieval_eval.queries import TEMPLATES, Query, incident_lookup


@dataclass(frozen=True)
class Page:
    claim: str
    document_id: str
    kind: str
    page_no: int
    text: str  # tokenised


@dataclass
class ClaimData:
    ref: str
    pages: list[Page]
    # qid -> (label, tokenised query text); only queries the claim has a relevant page for
    queries: list[tuple[Query, str]] = field(default_factory=list)


def load_claims(limit: int | None = None) -> list[ClaimData]:
    from harness.eval_gate import load_data
    from scripts.llm_judge import run as judge_run
    from scripts.llm_judge.standin import StandInModel
    from scripts.retrieval_eval.queries import page_matches

    data: dict[str, Any] = load_data()
    out: list[ClaimData] = []
    for claim in data["claims"][:limit]:
        with tempfile.TemporaryDirectory() as tmp:
            app, tokens, client = judge_run._app(tmp, StandInModel())
            try:
                out.append(_load_one(app, tokens, client, data, claim, judge_run, page_matches))
            finally:
                app.state.db.engine.dispose()
    return out


def _load_one(
    app: Any,
    tokens: dict[str, str],
    client: Any,
    data: dict[str, Any],
    claim: dict[str, Any],
    judge_run: Any,
    page_matches: Any,
) -> ClaimData:
    from app import claims
    from app.extraction import text_pages
    from app.privacy.free_text import tokenise_free_text

    call = judge_run._caller(client, tokens, claim["ref"])
    loaded = judge_run.load_eval_claim(call, data, claim)
    tokenizer = app.state.tokenizer
    with app.state.db.session() as session:
        pages = [
            Page(
                loaded.ref,
                p.document_id,
                loaded.doc_refs.get(p.document_id, "?"),
                p.page_no,
                p.text,
            )
            for p in text_pages(session, loaded.ref)
        ]
        known = claims.known_values(session, tokenizer, loaded.ref)
        candidates = list(TEMPLATES)
        description = (claim.get("form") or {}).get("description")
        if description:
            candidates.append(incident_lookup(str(description)))
        queries: list[tuple[Query, str]] = []
        for query in candidates:
            if not any(page_matches(query, page.kind, page.text) for page in pages):
                continue
            tokenised = tokenise_free_text(
                session, tokenizer, query.text, known, stage="search.query"
            )
            queries.append((query, tokenised))
    return ClaimData(loaded.ref, pages, queries)
