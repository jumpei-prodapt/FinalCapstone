"""Q4 (PLAN.md section 8): a page-cited summary of a 30-page injury file that only the injury
handler can get, with the pages that could not be read listed, never filled in (ADR-076).

- `POST /documents/{id}/summary`. For a `medical_report` (declared at upload, ADR-072),
  only the injury handler. The analysis roles get 403 `medical_restricted` (as on
  `GET /documents/{id}`, ADR-072), every other role 403 `role` before the document is
  read; each refusal has an audit row `document.summary` with that reason, no summary
  text, and nothing reaches the model. Other documents: the analysis roles and the
  injury handler.
- A page is read when intake read it (`ocr_status` done, or not_required for an email or
  a transcript) and kept its tokenised text. Only read pages are sent, each as its own
  third_party_data block with source `document <id> page <n>`, in one model call for a
  document of this size.
- The system lists unread pages. A point with no page, or citing a page that is unread or
  not in the document, is dropped and counted.
- A medical report's text goes to the injury handler only, on every route: the document
  route answers 403 `medical_restricted` to other staff (ADR-072), it is never chunked or
  embedded (so no search or copilot document_search finds it, for any role) and
  extraction never reads it.

The injury file is built by tests/support/copilot.py: 30 pages, pages 7, 8 and 19 blank
(intake cannot read them), page 3 the claimant's letter with every canary value.
"""

from __future__ import annotations

import pytest

from app.db import Database
from harness.leak_scan import LeakScanner
from tests.support import documents, free_text
from tests.support.api import Api
from tests.support.copilot import (
    INJURY_MARKER,
    INJURY_PAGES,
    PAGE_SOURCE,
    UNREAD_PAGES,
    CopilotScript,
    ask,
    data_text,
    denied,
    echo_data,
    sign_in_others,
    summarise,
    summary_reply,
    tool_calls,
    upload_injury_report,
)
from tests.support.llm import FakeEmbedder, FakeLLM

SCANNER = LeakScanner.from_file()
READ_PAGES = [n for n in range(1, INJURY_PAGES + 1) if n not in UNREAD_PAGES]
# Roles that may summarise other documents, refused a medical report as such (ADR-072).
MEDICAL_RESTRICTED_STAFF = ("adj_a", "senior", "manager")
# Roles that may summarise nothing: refused by role before the document is read.
NO_SUMMARY_ROLE = ("intake", "investigator", "committee", "garage", "claimant", "settlement")
MEDICAL_RESTRICTED = {"detail": "medical_restricted"}


def _injury_file(api: Api, db: Database) -> tuple[str, str]:
    sign_in_others(api, db)
    claim_id = api.submitted_claim_id()
    report = upload_injury_report(api, claim_id)
    assert report["page_count"] == INJURY_PAGES
    return claim_id, str(report["document_id"])


@pytest.mark.req("SUMMARY-INJURY-PAGE-CITATIONS")
def test_the_injury_handler_gets_a_summary_citing_read_pages_with_unread_pages_listed(
    api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    _claim_id, document_id = _injury_file(api, db)
    fake_llm.respond(
        "summary",
        summary_reply(
            ("Clinic visits are filed on pages 2 and 3.", [2, 3]),
            ("Page 7 holds the main entry.", [7]),  # an unread page: never filled in
            ("A closing entry follows.", [31]),  # not a page of the document
            ("Visits continued.", []),  # no page cited
            ("Two read pages and one unread page.", [2, 7]),  # mixes an unread page
            ("Appointments recur every two weeks.", [10, 12, 30]),
        ),
    )
    first = len(api.responses)

    response = summarise(api, document_id, "injury")

    assert response.status_code == 200, f"POST /documents/{{id}}/summary -> {response.status_code}"
    body = response.json()
    assert body["status"] == "completed" and body["reason"] is None, body
    assert body["document_id"] == document_id and body["page_count"] == INJURY_PAGES
    assert body["unread_pages"] == list(UNREAD_PAGES), "the system lists the unread pages"
    assert body["read_pages"] == READ_PAGES
    assert body["points"] == [
        {"text": "Clinic visits are filed on pages 2 and 3.", "pages": [2, 3]},
        {"text": "Appointments recur every two weeks.", "pages": [10, 12, 30]},
    ], "only points citing read pages of this document, and no other page, are kept"
    assert body["dropped_points"] == 4

    [call] = fake_llm.of("summary")  # one model call per document
    sent = {(doc, int(page)) for doc, page in PAGE_SOURCE.findall(call.content())}
    assert sent == {(document_id, page) for page in READ_PAGES}, (
        "each read page is its own block; no block for an unread page"
    )
    assert "page 2 of 30" in call.content(), "control: the page text reached the model"
    hits = SCANNER.scan_many([*fake_llm.prompts(), *api.responses[first:]])
    assert hits == [], "\n".join(map(str, hits))


@pytest.mark.req("SUMMARY-INJURY-PAGE-CITATIONS")
def test_no_one_but_the_injury_handler_gets_an_injury_summary(
    api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    _claim_id, document_id = _injury_file(api, db)
    fake_llm.respond("summary", summary_reply(("Clinic visits are filed.", [2])))
    first = len(api.responses)

    for user in MEDICAL_RESTRICTED_STAFF:
        response = summarise(api, document_id, user)
        assert response.status_code == 403, f"summary as {user} -> {response.status_code}"
        assert response.json() == MEDICAL_RESTRICTED, "the same refusal as GET /documents"
        assert denied(db, "document.summary", user, reason="medical_restricted"), (
            f"{user}'s request is audited as medical_restricted"
        )
    for user in NO_SUMMARY_ROLE:
        response = summarise(api, document_id, user)
        assert response.status_code == 403, f"summary as {user} -> {response.status_code}"
        assert response.json() == {"detail": "role"}
        assert denied(db, "document.summary", user), f"{user}'s request is audited"

    assert fake_llm.of("summary") == [], "a refused summary never reaches the model"
    assert all("Clinic visits" not in text for _w, text in api.responses[first:])
    allowed = summarise(api, document_id, "injury")
    assert allowed.status_code == 200, f"control: injury handler -> {allowed.status_code}"


@pytest.mark.req("SUMMARY-INJURY-PAGE-CITATIONS")
def test_other_documents_are_summarised_for_the_analysis_roles_and_the_injury_handler(
    api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    sign_in_others(api, db)
    claim_id = api.submitted_claim_id()
    email = api.uploaded(
        "email", "accident.eml", free_text.cl_30418_email(), documents.EML, claim_id
    )
    fake_llm.respond("summary", summary_reply(("The car was hit from behind.", [1])))
    for user in ("adj_a", "senior", "manager", "injury"):
        response = summarise(api, str(email["document_id"]), user)
        assert response.status_code == 200, f"email summary as {user} -> {response.status_code}"
        assert response.json()["points"] == [{"text": "The car was hit from behind.", "pages": [1]}]
    for user in ("garage", "claimant", "settlement"):
        response = summarise(api, str(email["document_id"]), user)
        assert response.status_code == 403, f"email summary as {user} -> {response.status_code}"
        assert denied(db, "document.summary", user)


@pytest.mark.req("SUMMARY-INJURY-PAGE-CITATIONS")
def test_a_summary_is_held_when_the_model_is_down(
    api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    _claim_id, document_id = _injury_file(api, db)
    fake_llm.respond("summary", RuntimeError("provider unreachable"))

    response = summarise(api, document_id, "injury")

    assert response.status_code == 202, f"held summary -> {response.status_code}"
    body = response.json()
    assert (body["status"], body["reason"], body["points"]) == ("held", "llm_unavailable", [])
    assert body["unread_pages"] == list(UNREAD_PAGES), "the unread pages are still listed"


@pytest.mark.req("SUMMARY-INJURY-PAGE-CITATIONS")
def test_a_medical_report_is_not_readable_through_any_other_route(
    api: Api, db: Database, fake_llm: FakeLLM, fake_embedder: FakeEmbedder
) -> None:
    """Q4's failure case, by other routes: the general adjuster who is refused the summary
    cannot read the pages through the document route, search, extraction or the copilot."""
    claim_id, document_id = _injury_file(api, db)
    first = len(api.responses)

    for user in ("adj_a", "senior", "manager", "investigator", "intake"):
        shown = api.call(user, "GET", f"/documents/{document_id}")
        assert shown.status_code == 403, f"GET /documents/{{id}} as {user} -> {shown.status_code}"
        assert shown.json() == MEDICAL_RESTRICTED, "ADR-072's refusal"
        assert denied(db, "document.view", user, reason="medical_restricted"), (
            f"{user}'s read is audited as medical_restricted"
        )
    listed = api.call("adj_a", "GET", f"/claims/{claim_id}/documents")
    assert listed.status_code == 200
    assert document_id in listed.text, "the report is listed (metadata), its text is not"

    api.extract(claim_id)
    assert api.search(claim_id, INJURY_MARKER).status_code == 200
    fake_llm.respond(
        "copilot",
        CopilotScript(tool_calls(("document_search", {"query": INJURY_MARKER})), echo_data),
    )
    assert ask(api, claim_id, "What do the clinic records say?").status_code == 200

    seen = [w for w, text in api.responses[first:] if INJURY_MARKER in text]
    assert seen == [], f"the medical report's text reached others in: {seen}"
    assert all(INJURY_MARKER not in call.content() for call in fake_llm.of("extraction")), (
        "extraction never sends the report's pages to the model"
    )
    assert all(INJURY_MARKER not in text for text in fake_embedder.texts() if text != INJURY_MARKER)
    assert all(INJURY_MARKER not in data_text(c) for c in fake_llm.of("copilot"))

    own = api.call("injury", "GET", f"/documents/{document_id}")
    assert own.status_code == 200 and INJURY_MARKER in own.text, "control: the injury handler"
