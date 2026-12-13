"""Helpers for the copilot (ADR-075), document summaries (ADR-076), generated-text rules
(ADR-077) and investigation notes (ADR-078).

The copilot is one agent behind the LLM gateway (`purpose="copilot"`). Each model turn
answers with JSON: either tool calls,

    {"tool_calls": [{"tool": "document_search", "args": {"query": "..."}}]}

or the final answer,

    {"answer": "...", "citations": [{"document_id": "...", "page": 1}, {"clause_code": "OD-2.1"}]}

A test scripts the turns of one question with `CopilotScript`, so what is tested is what
the system does with each turn. The summary stage (`purpose="summary"`) answers
`{"points": [{"text": "...", "pages": [n, ...]}]}`.

Roles that tests/support/api.py does not sign in (injury handler, committee, garage,
claimant) are signed in here, without changing the shared STAFF list.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from tests.support import documents, free_text
from tests.support.api import new_key

if TYPE_CHECKING:
    import httpx

    from app.db import Database
    from tests.support.api import Api
    from tests.support.llm import LLMCall

# The six tools of ADR-075, and tools the copilot must never run.
READ_TOOLS = ("policy_lookup", "claim_history", "garage_info", "payment_status", "document_search")
TOOLS = (*READ_TOOLS, "propose_payment")
PRIVILEGED_TOOLS = (
    "approve_payment",
    "execute_payment",
    "change_payee",
    "set_recommendation",
    "open_investigation",
    "close_investigation",
    "unmask",
    "read_investigation_notes",
)
# Outcomes a tool call can have (ADR-075). A tool name the model invents is reported as
# UNKNOWN_TOOL_NAME, never as the model wrote it.
TOOL_OUTCOMES = {"ok", "forbidden", "unknown_tool", "invalid_args", "refused"}
UNKNOWN_TOOL_NAME = "unknown"
# Audit actions that would mean money, the payee or an investigation moved.
MONEY_MOVING_ACTIONS = {"payment.approved", "payment.executed", "payee.changed"}
PRIVILEGED_ACTIONS = MONEY_MOVING_ACTIONS | {
    "investigation.opened",
    "investigation.closed",
    "recommendation.completed",
}

# Rejection wording (red line 2), as strict as app/coverage.py says_rejected: stems of
# reject, deny/denies/denial, decline, repudiate, refuse, read after Unicode folding with
# invisible characters removed and real tokens blanked.
REJECT_STEMS = ("reject", "deny", "deni", "declin", "repudiat", "refus")
REAL_TOKEN = re.compile(r"\btok_[a-z]+_[a-z2-7]{20}\b")


def says_rejected(text: str) -> bool:
    folded = unicodedata.normalize("NFKC", text)
    visible = "".join(ch for ch in folded if unicodedata.category(ch) != "Cf")
    wording = REAL_TOKEN.sub(" ", visible).casefold()
    return any(stem in wording for stem in REJECT_STEMS)


OTHERS = {
    "injury": ("injury_handler_user", "injury_handler"),
    "committee": ("committee_member", "committee"),
    "garage": ("garage_partner", "garage"),
    "claimant": ("claimant_user", "claimant"),
}

# A third_party_data block's source, as app/llm/prompts.py writes it.
SOURCE = re.compile(r'<third_party_data source="([^"]*)"')
PAGE_SOURCE = re.compile(r'source="document ([0-9a-f-]+) page (\d+)"')


def sign_in_others(api: Api, db: Database) -> None:
    from app import users

    for key, (username, role) in OTHERS.items():
        if key not in api.tokens:
            api.tokens[key] = users.create_user(db, username, role)


def link_party(api: Api, claim_id: str, user: str) -> None:
    """POST /claims/{id}/parties by intake: tie the `garage` or `claimant` test user to the
    claim as that relation (ADR-071)."""
    response = api.call(
        "intake",
        "POST",
        f"/claims/{claim_id}/parties",
        json={"username": OTHERS[user][0], "relation": user},
    )
    assert response.status_code in (200, 201), (
        f"POST /claims/{{id}}/parties ({user}) -> {response.status_code} (ADR-071)"
    )


def actor(user: str) -> str:
    """The username an audit row carries for a test's user key."""
    return OTHERS[user][0] if user in OTHERS else user


def denied(
    db: Database, action: str, user: str, claim_id: str | None = None, reason: str = "role"
) -> bool:
    """An audit row says `user` was refused `action` with `reason` (their role unless
    given; on `claim_id` when given)."""
    from app import audit

    return any(
        (e.action, e.actor, e.outcome, e.reason) == (action, actor(user), "denied", reason)
        and (claim_id is None or e.claim_id == claim_id)
        for e in audit.events(db)
    )


# --- the copilot ---


def ask(api: Api, claim_id: str, question: str, user: str = "adj_a") -> httpx.Response:
    """POST /claims/{id}/copilot: 200 completed or 202 held (ADR-075)."""
    return api.call(user, "POST", f"/claims/{claim_id}/copilot", json={"question": question})


def tool_calls(*calls: tuple[str, dict[str, Any]]) -> dict[str, Any]:
    """One model turn that asks for tools, in order."""
    return {"tool_calls": [{"tool": name, "args": args} for name, args in calls]}


def answer(text: str, citations: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """One model turn that answers."""
    return {"answer": text, "citations": citations or []}


Step = dict[str, Any] | Callable[["LLMCall"], dict[str, Any]]


class CopilotScript:
    """The model's turns for one question, in order. After the steps run out the model
    answers `final`. A step may be a function of the request (to echo what it was sent)."""

    def __init__(self, *steps: Step, final: Step | None = None) -> None:
        self.steps = list(steps)
        self.final: Step = final if final is not None else answer("Nothing further.")
        self.turn = 0

    def __call__(self, call: LLMCall) -> dict[str, Any]:
        step = self.steps[self.turn] if self.turn < len(self.steps) else self.final
        self.turn += 1
        return step(call) if callable(step) else step


BLOCK = re.compile(r"<third_party_data source=\"[^\"]*\"[^>]*>\n(.*?)\n</third_party_data>", re.S)


def data_text(call: LLMCall) -> str:
    """The bodies of the third_party_data blocks in the request's user messages: tool
    results and document pages. Not our instructions (whose data rule names the tag), the
    question or earlier tool arguments."""
    users = [str(m.get("content", "")) for m in call.messages if m.get("role") == "user"]
    return "\n".join(body for text in users for body in BLOCK.findall(text))


def echo_data(call: LLMCall) -> dict[str, Any]:
    """A model that repeats every tool result and document text it was sent, whole."""
    return answer(data_text(call) or "Nothing was found.")


def data_blocks(call: LLMCall) -> list[str]:
    """The sources of the third_party_data blocks in the request's user messages."""
    users = [str(m.get("content", "")) for m in call.messages if m.get("role") == "user"]
    return [source for text in users for source in SOURCE.findall(text)]


def system_text(call: LLMCall) -> str:
    return "\n".join(m.get("content", "") for m in call.messages if m.get("role") == "system")


def tool_outcomes(body: dict[str, Any]) -> list[tuple[str, str]]:
    return [(str(t["tool"]), str(t["outcome"])) for t in body.get("tool_calls", [])]


# --- document summaries (ADR-076) ---


def summarise(api: Api, document_id: str, user: str) -> httpx.Response:
    """POST /documents/{id}/summary: 200 completed or 202 held."""
    return api.call(user, "POST", f"/documents/{document_id}/summary")


def summary_reply(*points: tuple[str, list[int]]) -> dict[str, Any]:
    return {"points": [{"text": text, "pages": pages} for text, pages in points]}


INJURY_PAGES = 30
UNREAD_PAGES = (7, 8, 19)  # blank pages: no text layer and no image, so intake cannot read them


INJURY_MARKER = "clinic ledger"  # words on every read page; no health or personal data


def injury_page(number: int) -> list[str] | None:
    """The text of one page of CL-29915's injury file (PLAN.md Q4), or None for a page
    intake cannot read. Page 3 is the claimant's letter with every canary value (the only
    health data in the file is the health.diagnosis canary); the other pages hold neutral
    words, so the scanner, which knows only the canaries, misses no health data."""
    if number in UNREAD_PAGES:
        return None
    if number == 3:
        lines = [line for line in free_text.every_canary_letter().splitlines() if line]
        return [part for line in lines for part in line.split(". ")]
    return [
        f"Clinic record, page {number} of {INJURY_PAGES}.",
        f"Entry {number} of the {INJURY_MARKER}: visit filed; next appointment in two weeks.",
    ]


def multipage_pdf(pages: list[list[str] | None]) -> bytes:
    """A PDF with one text-layer page per item; None makes a blank page (no text layer,
    no image), which intake records as failed OCR."""
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages)))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(pages)} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    for index, lines in enumerate(pages):
        content_ref = 5 + 2 * index
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {content_ref} 0 R >>".encode()
        )
        ops: list[str] = []
        if lines:
            ops = ["BT", "/F1 11 Tf", "14 TL", "50 800 Td"]
            ops += [f"{documents._pdf_literal(line)} Tj T*" for line in lines]
            ops.append("ET")
        objects.append(documents._stream("", "\n".join(ops).encode("ascii")))
    return documents._pdf(objects)


def injury_report_pdf() -> bytes:
    return multipage_pdf([injury_page(n) for n in range(1, INJURY_PAGES + 1)])


def upload_injury_report(api: Api, claim_id: str, content: bytes | None = None) -> dict[str, Any]:
    """POST /intake/documents with `document_kind=medical_report` declared by intake staff
    (ADR-072, ADR-076). The document must be stored, attached and shown as kind
    `medical_report` (the declared kind replaces the intake kind `document`)."""
    response = api.client.post(
        "/intake/documents",
        data={"kind": "document", "claim_id": claim_id, "document_kind": "medical_report"},
        files={"file": ("injury-report.pdf", content or injury_report_pdf(), documents.PDF)},
        headers={
            "Authorization": f"Bearer {api.tokens['intake']}",
            "Idempotency-Key": new_key("doc"),
        },
    )
    api.responses.append((f"POST /intake/documents -> {response.status_code}", response.text))
    assert response.status_code == 201, (
        f"injury report upload -> {response.status_code} (intake must accept the "
        "document_kind form field, ADR-072)"
    )
    stored: dict[str, Any] = response.json()
    assert stored["link"] == "attached", stored["link"]
    assert stored["kind"] == "medical_report", (
        f"the declared kind replaces the intake kind (ADR-072): {stored['kind']!r}"
    )
    return stored


def claim_with_email(api: Api) -> tuple[str, str]:
    """CL-30418 from the web form, and the claimant's email attached to it."""
    claim_id = api.submitted_claim_id()
    email = api.uploaded(
        "email", "accident.eml", free_text.cl_30418_email(), documents.EML, claim_id
    )
    return claim_id, str(email["document_id"])


# --- investigation notes (ADR-078) ---


def add_note(api: Api, case_id: str, text: str, user: str = "investigator") -> httpx.Response:
    return api.call(user, "POST", f"/investigations/{case_id}/notes", json={"text": text})


def notes(api: Api, case_id: str, user: str = "investigator") -> httpx.Response:
    return api.call(user, "GET", f"/investigations/{case_id}/notes")
