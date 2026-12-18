"""A missing document added from the claim screen (ADR-175).

The Evidence tab posts the file to the API's intake as the signed-in user; intake
tokenises it. Checked here against the real API in process: no canary from the uploaded
PDF reaches the rendered screen, the logs, the audit rows or the model's prompts; a role
the API refuses sees the API's code and nothing is stored; the size cap and the CSRF check
stop a request before the API, and an empty or unreadable file is the API's answer;
without a model the re-run is held (fail closed); with the stand-in model the coverage
check completes over the new page.

No canary value is ever printed: failures name data classes only.
"""

from __future__ import annotations

from typing import Any

import httpx
from fastapi import FastAPI
from sqlalchemy import MetaData, select
from starlette.formparsers import MultiPartParser

from app.db import Database
from app.llm.gateway import UnavailableTransport
from harness.leak_scan import LeakScanner
from tests.conftest import LogCapture
from tests.integration.test_web_ui import Web, no_clear_values
from tests.integration.test_web_ui import web as web
from tests.support import documents
from tests.support.api import Api
from tests.support.forms import canary
from tests.support.llm import FakeLLM, page_one_of
from web import claim_screens

SCANNER = LeakScanner.from_file()


def _licence_pdf() -> bytes:
    """A driving licence copy carrying canary values, as the demo flow's documents do."""
    return documents.pdf_with_text(
        [
            "DRIVING LICENCE (copy)",
            f"Name: {canary('personal.name')}",
            f"Licence number: {canary('personal.licence')}",
            f"Registration: {canary('vehicle.plate')}",
            f"Phone: {canary('personal.phone')}",
            "Class of vehicle: LMV (light motor vehicle)",
            "Valid from: 2019-03-01",
            "Valid till: 2039-02-28",
        ]
    )


def _upload(
    web: Web, claim_id: str, content: bytes, filename: str = "licence.pdf", **extra: str
) -> httpx.Response:
    data = {"csrf_token": web.csrf(f"/claims/{claim_id}?tab=coverage"), **extra}
    return web.client.post(
        f"/claims/{claim_id}/documents",
        data=data,
        files={"file": (filename, content, "application/pdf")},
    )


def _waiting_claim(api: Api) -> str:
    """A claim whose coverage is unclear for want of documents (the demo's starting point)."""
    claim_id = api.submitted_claim_id()
    api.load_wording()
    results = api.assessed(claim_id)["results"]
    missing = {kind for r in results for kind in r["missing_documents"]}
    assert "driving_licence" in missing
    return claim_id


def _audit_texts(db: Database) -> list[tuple[str, str]]:
    metadata = MetaData()
    metadata.reflect(db.engine)
    table = metadata.tables["audit_events"]
    with db.engine.connect() as connection:
        return [("audit", repr(tuple(row))) for row in connection.execute(select(table))]


def _leaked(items: list[tuple[str, str]]) -> list[str]:
    return sorted({f"{hit.where}:{hit.data_class}" for hit in SCANNER.scan_many(items)})


def test_an_uploaded_document_is_shown_masked_and_no_canary_leaves_intake(
    api: Api, web: Web, db: Database, fake_llm: FakeLLM, log_capture: LogCapture
) -> None:
    claim_id = _waiting_claim(api)
    before = len(api.documents_of(claim_id))
    web.act_as("adj_a")
    form = web.client.get(f"/claims/{claim_id}?tab=coverage").text
    assert 'data-testid="add-document"' in form
    assert 'enctype="multipart/form-data"' in form and 'hx-encoding="multipart/form-data"' in form

    # The browser's file name is not passed on: it could hold the person's name.
    page = _upload(web, claim_id, _licence_pdf(), filename=f"{canary('personal.name')}.pdf")

    assert page.status_code == 200, page.status_code
    assert 'data-testid="document-added"' in page.text
    assert 'data-testid="document-open"' in page.text, "the new document's text is shown"
    assert "tok_" in page.text, "personal values are shown as tokens"
    assert "kept encrypted" in page.text and "audited" in page.text
    docs = api.documents_of(claim_id)
    assert len(docs) == before + 1
    added = next(d for d in docs if d["document_id"] not in form)
    assert added["link"] == "attached" and added["kind"] == "document"
    no_clear_values(page.text)

    # Re-run both stages from the screen; the stand-in model sees only tokens.
    for stage in ("extraction", "coverage"):
        rerun = web.post(f"/claims/{claim_id}/{stage}")
        assert rerun.status_code == 200, (stage, rerun.status_code)
        no_clear_values(rerun.text)
    prompts = [(f"prompt:{c.purpose}", c.prompt_text()) for c in fake_llm.calls]
    assert any(added["document_id"] in text for _, text in prompts), "the new page was read"

    leaked = _leaked([("html", page.text)] + log_capture.texts() + _audit_texts(db) + prompts)
    assert not leaked, leaked
    events = log_capture.event_names()
    assert any("upload" in str(name) or "document" in str(name) for name in events)


def test_a_role_the_api_refuses_sees_its_code_and_nothing_is_stored(api: Api, web: Web) -> None:
    claim_id = _waiting_claim(api)
    before = len(api.documents_of(claim_id))
    for user in ("settlement", "investigator"):
        web.act_as(user)
        page = _upload(web, claim_id, _licence_pdf())
        assert page.status_code == 403, (user, page.status_code)
        assert 'data-code="role"' in page.text, user
        assert 'data-testid="document-added"' not in page.text
        no_clear_values(page.text)
    assert len(api.documents_of(claim_id)) == before


def test_the_size_and_csrf_are_checked_before_the_api_and_the_rest_by_the_api(
    api: Api, web: Web
) -> None:
    claim_id = _waiting_claim(api)
    before = len(api.documents_of(claim_id))
    web.act_as("adj_a")

    # The API's own answers, passed on: the web UI has no rule of its own for these.
    unsupported = _upload(web, claim_id, b"plain text, not a document")
    assert unsupported.status_code == 422
    assert 'data-code="unsupported_file"' in unsupported.text

    empty = _upload(web, claim_id, b"")
    assert empty.status_code == 422
    assert 'data-code="empty_file"' in empty.text

    too_large = _upload(web, claim_id, b"%PDF-" + b"0" * (claim_screens.MAX_DOCUMENT_BYTES + 1))
    assert too_large.status_code == 413
    assert 'data-code="upload_too_large"' in too_large.text

    no_csrf = web.client.post(
        f"/claims/{claim_id}/documents",
        files={"file": ("licence.pdf", _licence_pdf(), "application/pdf")},
    )
    assert no_csrf.status_code == 403
    assert 'data-code="csrf"' in no_csrf.text

    assert len(api.documents_of(claim_id)) == before, "nothing was stored"


def test_a_file_under_the_cap_is_never_spooled_to_disk() -> None:
    """The form parser keeps a file in memory up to its spool size (ADR-175, ADR-037)."""
    assert MultiPartParser.spool_max_size >= claim_screens.MAX_DOCUMENT_BYTES


def test_without_a_model_the_rerun_is_held_and_nothing_is_made_up(
    app: FastAPI, api: Api, web: Web
) -> None:
    claim_id = _waiting_claim(api)
    coverage_before = api.coverage(claim_id).json()["assessment_id"]
    web.act_as("adj_a")
    assert _upload(web, claim_id, _licence_pdf()).status_code == 200

    app.state.llm_transport = UnavailableTransport()  # no OPENAI_API_KEY (demo pattern B)
    for stage in ("extraction", "coverage"):
        held = web.post(f"/claims/{claim_id}/{stage}")
        assert 'data-code="llm_unavailable"' in held.text, stage
        no_clear_values(held.text)
    assert api.coverage(claim_id).json()["assessment_id"] == coverage_before, "nothing stored"


def test_with_the_stand_in_model_coverage_completes_over_the_new_page(
    api: Api, web: Web, fake_llm: FakeLLM
) -> None:
    claim_id = _waiting_claim(api)
    codes = [r["condition_code"] for r in api.coverage(claim_id).json()["results"]]
    web.act_as("adj_a")
    before = {d["document_id"] for d in api.documents_of(claim_id)}
    assert _upload(web, claim_id, _licence_pdf()).status_code == 200
    (new_id,) = {d["document_id"] for d in api.documents_of(claim_id)} - before

    def met(_call: Any) -> dict[str, Any]:
        return {
            "conditions": [
                {
                    "condition_code": code,
                    "result": "met",
                    "evidence": page_one_of(new_id),
                    "rationale": "Shown on the added document.",
                }
                for code in codes
            ]
        }

    fake_llm.respond("coverage", met)
    assert web.post(f"/claims/{claim_id}/extraction").status_code == 200
    page = web.post(f"/claims/{claim_id}/coverage")

    assert page.status_code == 200
    assert 'data-testid="coverage-results"' in page.text
    results = api.coverage(claim_id).json()["results"]
    assert {r["result"] for r in results} == {"met"}
    assert not [r for r in results if r["missing_documents"]]
    assert all(r["evidence"]["document_id"] == new_id for r in results)
    no_clear_values(page.text)
