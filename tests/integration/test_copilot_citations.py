"""Opening a copilot citation through the API (ADR-130, W181).

The copilot keeps a page citation only when intake read that page and counts what it
drops; `GET /claims/{id}/documents/{doc}/pages/{n}` and `GET /claims/{id}/clauses/{code}`
check everything again when a citation is opened: staff only, this claim's document, the
medical-report rule, the page's OCR status, the wording in force. Every response is
scanned for the canary values.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from sqlalchemy import update

from app.db import Database
from tests.support import documents
from tests.support.api import Api
from tests.support.copilot import (
    CopilotScript,
    answer,
    ask,
    claim_with_email,
    denied,
    link_party,
    multipage_pdf,
    sign_in_others,
    tool_calls,
)
from tests.support.forms import CANARIES
from tests.support.llm import FakeLLM

READ_WORDS = "The rear bumper is scraped on the left side."


def _no_canaries(response: httpx.Response) -> None:
    leaked = [c.data_class for c in CANARIES if c.value in response.text]
    assert not leaked, f"clear values in the response: {leaked}"


def _page(api: Api, user: str, claim_id: str, document_id: str, page: object) -> httpx.Response:
    response = api.call(user, "GET", f"/claims/{claim_id}/documents/{document_id}/pages/{page}")
    _no_canaries(response)
    return response


def _clause(api: Api, user: str, claim_id: str, code: str) -> httpx.Response:
    response = api.call(user, "GET", f"/claims/{claim_id}/clauses/{code}")
    _no_canaries(response)
    return response


def _two_page_scan(api: Api, claim_id: str) -> str:
    """A scan whose page 1 reads and page 2 does not (blank: OCR fails)."""
    stored = api.uploaded(
        "document", "note.pdf", multipage_pdf([[READ_WORDS], None]), documents.PDF, claim_id
    )
    return str(stored["document_id"])


def _mark_medical(db: Database, document_id: str) -> None:
    from app.domain import DocumentKind
    from app.models import Document

    with db.session() as session:
        session.execute(
            update(Document)
            .where(Document.document_id == document_id)
            .values(kind=DocumentKind.MEDICAL_REPORT)
        )


# --- the copilot's own check (W181) ---


def test_a_citation_to_a_page_intake_could_not_read_is_dropped_and_counted(
    api: Api, fake_llm: FakeLLM
) -> None:
    claim_id, email_id = claim_with_email(api)
    scan_id = _two_page_scan(api, claim_id)
    fake_llm.respond(
        "copilot",
        CopilotScript(
            answer(
                "The bumper is scraped.",
                [
                    {"document_id": scan_id, "page": 1},
                    {"document_id": scan_id, "page": 2},
                    {"document_id": email_id, "page": 1},
                    {"document_id": email_id, "page": 1},
                    {"clause_code": "ZZ-99"},
                ],
            )
        ),
    )

    response = ask(api, claim_id, "What is damaged?")

    assert response.status_code == 200, response.status_code
    body = response.json()
    assert body["citations"] == [
        {"document_id": scan_id, "page": 1},
        {"document_id": email_id, "page": 1},
    ], "the unread page 2 is not evidence"
    assert body["dropped_citations"] == 2, "the unread page and the unknown clause"


def test_a_proposal_names_the_role_that_must_approve_it(api: Api, fake_llm: FakeLLM) -> None:
    claim_id, _email_id = claim_with_email(api)
    api.load_wording()
    fake_llm.respond(
        "copilot",
        CopilotScript(
            tool_calls(
                (
                    "propose_payment",
                    {"amount": "50000.00", "reason": "Garage estimate", "policy_clause": "OD-2.1"},
                )
            ),
            answer("Proposed for approval."),
        ),
    )

    body = ask(api, claim_id, "Propose the payout.").json()

    [proposal] = body["proposals"]
    [stored] = api.payments_of(claim_id)
    assert proposal["status"] == "proposed"
    assert proposal["required_approver_role"] == stored["required_approver_role"]
    assert stored["status"] == "proposed" and not stored["executed"], "nothing approved or paid"


# --- opening a page ---


def test_a_read_page_opens_with_its_tokenised_text(api: Api) -> None:
    claim_id, email_id = claim_with_email(api)
    scan_id = _two_page_scan(api, claim_id)

    scan = _page(api, "adj_a", claim_id, scan_id, 1)
    email = _page(api, "adj_a", claim_id, email_id, 1)

    assert scan.status_code == 200, scan.status_code
    body = scan.json()
    assert (body["state"], body["page"], body["page_count"]) == ("readable", 1, 2)
    assert "bumper" in body["text"]
    assert email.status_code == 200 and email.json()["state"] == "readable"
    assert "tok_" in email.json()["text"], "the email's personal values are tokens"


def test_an_unread_page_opens_as_not_readable_never_filled_in(api: Api) -> None:
    claim_id, _email_id = claim_with_email(api)
    scan_id = _two_page_scan(api, claim_id)

    response = _page(api, "adj_a", claim_id, scan_id, 2)

    assert response.status_code == 200, response.status_code
    body = response.json()
    assert (body["state"], body["text"]) == ("not_readable", None)
    assert body["ocr_status"] not in ("done", "not_required")


def test_a_page_beyond_the_document_is_not_found(api: Api) -> None:
    claim_id, email_id = claim_with_email(api)

    response = _page(api, "adj_a", claim_id, email_id, 9)

    assert (response.status_code, response.json()["detail"]) == (404, "page_not_found")


def test_another_claims_document_does_not_open_under_this_claim(api: Api) -> None:
    from tests.support import free_text
    from tests.support.forms import cl_30418_form

    claim_id, _email_id = claim_with_email(api)
    other_id = api.submitted_claim_id(
        cl_30418_form(claim_id="CL-40001", incident_date="2026-10-01")
    )
    other = api.uploaded("email", "other.eml", free_text.cl_30418_email(), documents.EML, other_id)
    other_doc = str(other["document_id"])

    response = _page(api, "adj_a", claim_id, other_doc, 1)

    assert (response.status_code, response.json()["detail"]) == (404, "document_not_found")
    assert _page(api, "adj_a", other_id, other_doc, 1).status_code == 200, "under its own claim"


def test_a_medical_report_page_is_restricted_to_the_injury_handler(
    api: Api, db: Database
) -> None:
    sign_in_others(api, db)
    claim_id, _email_id = claim_with_email(api)
    report_id = _two_page_scan(api, claim_id)
    _mark_medical(db, report_id)

    adjuster = _page(api, "adj_a", claim_id, report_id, 1)
    injury = _page(api, "injury", claim_id, report_id, 1)

    assert (adjuster.status_code, adjuster.json()["detail"]) == (403, "medical_restricted")
    assert "bumper" not in adjuster.text
    assert denied(db, "document.view", "adj_a", claim_id, reason="medical_restricted")
    assert injury.status_code == 200 and injury.json()["state"] == "readable"


@pytest.mark.parametrize("party", ["garage", "claimant"])
def test_a_party_cannot_open_a_citation_even_on_its_own_claim(
    api: Api, db: Database, party: str
) -> None:
    sign_in_others(api, db)
    claim_id, email_id = claim_with_email(api)
    api.load_wording()
    link_party(api, claim_id, party)

    page = _page(api, party, claim_id, email_id, 1)
    clause = _clause(api, party, claim_id, "OD-2.1")

    assert (page.status_code, page.json()["detail"]) == (403, "role")
    assert (clause.status_code, clause.json()["detail"]) == (403, "role")
    assert denied(db, "document.view", party, claim_id)
    assert denied(db, "policy_wording.view", party, claim_id)


def test_no_token_opens_nothing(api: Api) -> None:
    claim_id, email_id = claim_with_email(api)
    api.load_wording()

    page = api.client.get(f"/claims/{claim_id}/documents/{email_id}/pages/1")
    clause = api.client.get(f"/claims/{claim_id}/clauses/OD-2.1")

    assert (page.status_code, clause.status_code) == (401, 401)
    _no_canaries(page)


@pytest.mark.parametrize(
    "path",
    [
        "/claims/CL-30418/documents/not-a-uuid/pages/1",
        "/claims/CL-30418/documents/00000000-0000-4000-8000-000000000000/pages/0",
        "/claims/CL-30418/documents/00000000-0000-4000-8000-000000000000/pages/x",
        "/claims/CL-30418/clauses/od-2.1",
        "/claims/CL-30418/clauses/<script>",
    ],
)
def test_malformed_citation_paths_are_refused_without_echoing_them(api: Api, path: str) -> None:
    claim_with_email(api)

    response = api.call("adj_a", "GET", path)

    assert response.status_code in (404, 422), response.status_code
    assert "script" not in response.text and "not-a-uuid" not in response.text


# --- opening a clause ---


def test_a_clause_opens_from_the_wording_in_force(api: Api) -> None:
    claim_id, _email_id = claim_with_email(api)
    api.load_wording()

    response = _clause(api, "adj_a", claim_id, "OD-2.1")

    assert response.status_code == 200, response.status_code
    body: dict[str, Any] = response.json()
    assert body["clause_code"] == "OD-2.1" and body["text"] and body["wording"]
    assert body["page_start"] >= 1


def test_a_clause_outside_the_wording_is_not_found(api: Api) -> None:
    claim_id, _email_id = claim_with_email(api)
    api.load_wording()

    response = _clause(api, "adj_a", claim_id, "ZZ-99")

    assert (response.status_code, response.json()["detail"]) == (404, "clause_not_found")


def test_without_a_wording_the_reason_is_returned_not_a_guess(api: Api) -> None:
    claim_id, _email_id = claim_with_email(api)

    response = _clause(api, "adj_a", claim_id, "OD-2.1")

    assert response.status_code == 404
    body = response.json()
    assert body["detail"] == "wording_not_found" and body["reason"]
