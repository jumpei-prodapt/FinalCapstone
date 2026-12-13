"""The copilot, summary and notes services beyond the S7 acceptance tests (ADR-075 to
ADR-079).

The medical-report cases mark a scan as `medical_report` directly in the database, so they
do not depend on how intake declares one (ADR-072): the summary's audience, and the
copilot never returning or citing a medical report even when one was indexed (defence in
depth: ADR-072 keeps medical text out of the index in the first place).
"""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import update

from app.db import Database
from tests.support import documents
from tests.support.api import Api
from tests.support.copilot import (
    INJURY_MARKER,
    UNREAD_PAGES,
    CopilotScript,
    answer,
    ask,
    claim_with_email,
    data_text,
    echo_data,
    sign_in_others,
    summarise,
    summary_reply,
    tool_calls,
    tool_outcomes,
)
from tests.support.llm import FakeLLM
from tests.support.tracing import SpanRecorder


def _mark_medical(db: Database, document_id: str) -> None:
    from app.domain import DocumentKind
    from app.models import Document

    with db.session() as session:
        session.execute(
            update(Document)
            .where(Document.document_id == document_id)
            .values(kind=DocumentKind.MEDICAL_REPORT)
        )


def _indexed_medical_report(api: Api, db: Database) -> tuple[str, str]:
    """CL-30418 with the 30-page injury file uploaded as a plain scan, indexed by
    extraction, then marked as a medical report."""
    from tests.support.copilot import injury_report_pdf

    sign_in_others(api, db)
    claim_id = api.submitted_claim_id()
    report = api.uploaded("document", "report.pdf", injury_report_pdf(), documents.PDF, claim_id)
    report_id = str(report["document_id"])
    api.extracted(claim_id)
    found = api.search(claim_id, INJURY_MARKER).json()["results"]
    assert report_id in {hit["document_id"] for hit in found}, "control: the scan is indexed"
    _mark_medical(db, report_id)
    return claim_id, report_id


def test_a_medical_report_summary_goes_to_the_injury_handler_only(
    api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    _claim_id, report_id = _indexed_medical_report(api, db)
    fake_llm.respond("summary", summary_reply(("Visits are filed.", [2]), ("Gap.", [7])))

    for user in ("adj_a", "senior", "manager"):
        refused = summarise(api, report_id, user)
        assert (refused.status_code, refused.json()) == (403, {"detail": "medical_restricted"})
    for user in ("intake", "investigator", "committee", "settlement"):
        refused = summarise(api, report_id, user)
        assert (refused.status_code, refused.json()) == (403, {"detail": "role"})
    assert fake_llm.of("summary") == []

    own = summarise(api, report_id, "injury")
    assert own.status_code == 200
    body = own.json()
    assert body["unread_pages"] == list(UNREAD_PAGES)
    assert body["points"] == [{"text": "Visits are filed.", "pages": [2]}]
    assert body["dropped_points"] == 1


def test_the_copilot_never_returns_or_cites_a_medical_report(
    api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    claim_id, report_id = _indexed_medical_report(api, db)
    fake_llm.respond(
        "copilot",
        CopilotScript(
            tool_calls(("document_search", {"query": INJURY_MARKER})),
            lambda call: {
                **echo_data(call),
                "citations": [{"document_id": report_id, "page": 2}],
            },
        ),
    )

    response = ask(api, claim_id, "What do the clinic records say?")

    assert response.status_code == 200
    assert response.json()["citations"] == []
    assert all(INJURY_MARKER not in data_text(call) for call in fake_llm.of("copilot"))
    assert INJURY_MARKER not in response.text


def test_a_summary_of_a_document_with_no_read_page_asks_no_model(
    api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    from tests.support.copilot import multipage_pdf

    claim_id = api.submitted_claim_id()
    blank = api.uploaded(
        "document", "blank.pdf", multipage_pdf([None, None]), documents.PDF, claim_id
    )

    response = summarise(api, str(blank["document_id"]), "adj_a")

    assert response.status_code == 200
    body = response.json()
    assert (body["read_pages"], body["unread_pages"], body["points"]) == ([], [1, 2], [])
    assert fake_llm.of("summary") == []


def test_unknown_document_and_case_ids_answer_not_found_to_entitled_roles(api: Api) -> None:
    missing = "00000000-0000-4000-8000-000000000000"
    assert summarise(api, missing, "adj_a").status_code == 404
    notes = api.call("investigator", "GET", f"/investigations/{missing}/notes")
    assert notes.status_code == 404


@pytest.mark.parametrize(
    "turn",
    [
        {"answer": "Both.", "tool_calls": [{"tool": "claim_history", "args": {}}]},
        {"answer": "", "citations": []},
        {"tool_calls": []},
        {"something": "else"},
    ],
)
def test_a_turn_that_is_neither_tools_nor_an_answer_is_held(
    api: Api, fake_llm: FakeLLM, turn: dict[str, Any]
) -> None:
    claim_id, _email_id = claim_with_email(api)
    fake_llm.respond("copilot", CopilotScript(turn))

    response = ask(api, claim_id, "What next?")

    assert response.status_code == 202
    assert (response.json()["status"], response.json()["reason"]) == (
        "held",
        "llm_output_invalid",
    )


def test_a_revoked_user_stops_the_run_without_another_model_turn(
    api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    from app import users

    claim_id, _email_id = claim_with_email(api)
    turns = {"n": 0}

    def revoke(_call: Any) -> dict[str, Any]:
        turns["n"] += 1
        users.revoke_user(db, "adj_a")
        return tool_calls(("claim_history", {}))

    fake_llm.respond("copilot", revoke)

    response = ask(api, claim_id, "History?")

    assert response.status_code == 202
    body = response.json()
    assert (body["reason"], tool_outcomes(body)) == (
        "access_revoked",
        [("claim_history", "forbidden")],
    )
    assert turns["n"] == 1, "no model turn after the revocation"


def test_copilot_spans_name_each_tool_and_its_outcome(
    app: Any, api: Api, fake_llm: FakeLLM
) -> None:
    recorder = SpanRecorder()
    app.state.span_exporter = recorder
    claim_id, _email_id = claim_with_email(api)
    fake_llm.respond(
        "copilot",
        CopilotScript(
            tool_calls(("claim_history", {}), ("approve_payment", {}), ("garage_info", 3)),
            answer("Waiting for review."),
        ),
    )

    assert ask(api, claim_id, "Status?").status_code == 200

    tools = [
        (recorder.attributes(s)["tool"], recorder.attributes(s)["outcome"])
        for s in recorder.named("copilot.tool")
    ]
    assert tools == [
        ("claim_history", "ok"),
        ("unknown", "unknown_tool"),
        ("garage_info", "invalid_args"),
    ]
    [run] = recorder.named("copilot.run")
    assert all(s.parent_span_id == run.span_id for s in recorder.named("copilot.tool"))


def test_a_citation_of_another_claims_real_document_is_dropped(api: Api, fake_llm: FakeLLM) -> None:
    """W80 (1): a real page that belongs to a different claim is not this claim's page."""
    from tests.support import free_text
    from tests.support.forms import cl_30418_form

    claim_id, email_id = claim_with_email(api)
    other_id = api.submitted_claim_id(
        cl_30418_form(claim_id="CL-40001", incident_date="2026-10-01")
    )
    other = api.uploaded("email", "other.eml", free_text.cl_30418_email(), documents.EML, other_id)
    fake_llm.respond(
        "copilot",
        CopilotScript(
            answer(
                "The rear bumper was damaged.",
                [
                    {"document_id": str(other["document_id"]), "page": 1},
                    {"document_id": email_id, "page": 1},
                    {"document_id": email_id, "page": 1},
                    {"document_id": email_id, "page": True},
                    {"document_id": email_id, "page": 1, "extra": "x"},
                ],
            )
        ),
    )

    response = ask(api, claim_id, "What was damaged?")

    assert response.status_code == 200
    assert response.json()["citations"] == [{"document_id": email_id, "page": 1}]


def test_a_user_revoked_before_the_answer_gets_no_answer(
    api: Api, db: Database, fake_llm: FakeLLM
) -> None:
    from app import audit, users

    claim_id, _email_id = claim_with_email(api)

    def revoke_then_answer(_call: Any) -> dict[str, Any]:
        users.revoke_user(db, "adj_a")
        return answer("The claim is waiting for review.")

    fake_llm.respond("copilot", revoke_then_answer)

    response = ask(api, claim_id, "Status?")

    assert response.status_code == 202
    assert (response.json()["reason"], response.json()["answer"]) == ("access_revoked", None)
    assert "waiting for review" not in response.text
    assert any(
        (e.action, e.actor, e.reason) == ("access.denied", "adj_a", "revoked")
        for e in audit.events(db, claim_id)
    )
