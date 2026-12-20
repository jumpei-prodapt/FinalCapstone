"""A claim with a medical report attached, declared or detected, is not fast-tracked
(ADR-183, W401).

The adjuster may not read a medical report (ADR-072), so a claim that holds one is not
"all checks clear" for the person who would settle it alone. Planting hospital words in an
FIR, an estimate or a claim form (ADR-181 then stores it as a medical report) gains
nothing: the claim goes to standard_review with `medical_document_attached`, is never
rejected, and a payout still needs its approval.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.db import Database
from app.intake import readers
from app.models import DocumentPage
from tests.support import access, documents
from tests.support.api import Api, new_key
from tests.support.fraud import fixture
from tests.support.llm import FakeLLM
from tests.support.recommendation import codes, evidence, prepared_claim, recommended

CODE = "medical_document_attached"
REJECTED = {"rejected", "reject", "denied", "declined"}

# One planted line each (strong cue), and an address that hits three weak cue groups.
PLANTED = {
    "fir": [
        "FIRST INFORMATION REPORT",
        "Discharge summary",
        "The driver of the insured car jumped the signal and fled the scene.",
    ],
    "estimate": ["REPAIR ESTIMATE", "UHID: 45123456", "Front bumper replace Rs 4500"],
    "claim_form": [
        "MOTOR CLAIM FORM",
        "Discharge summary",
        "Cause of loss: collision with a parked truck at night.",
    ],
    "weak_address": [
        "REPAIR ESTIMATE",
        "Garage address: Ward No. 12, Dr. Ambedkar Road, near City Hospital",
        "Rear bumper replace Rs 42000",
    ],
}
DETECTED = {
    "fir": "strong_signal",
    "estimate": "strong_signal",
    "claim_form": "strong_signal",
    "weak_address": "weak_signals",
}


def _rerun(api: Api, claim_id: str) -> None:
    """The adjuster runs extraction, coverage and the fraud check again (a new document
    makes coverage and fraud stale)."""
    for response in (
        api.extract(claim_id),
        api.assess_coverage(claim_id),
        api.fraud_check(claim_id),
    ):
        assert response.status_code == 200, response.status_code


def _upload(api: Api, claim_id: str, lines: list[str], declared: bool) -> dict[str, Any]:
    response = access.upload_document(
        api,
        claim_id,
        documents.pdf_with_text(lines),
        document_kind="medical_report" if declared else None,
        filename="document.pdf",
    )
    assert response.status_code == 201, response.status_code
    body: dict[str, Any] = response.json()
    return body


def _off_fast_track(body: dict[str, Any]) -> None:
    assert body["recommendation"] == "standard_review", body["reasons"]
    assert body["recommendation"] not in REJECTED
    assert body["rules_version"] == "recommendation-v6"


@pytest.mark.parametrize("planted", sorted(PLANTED))
def test_a_planted_hospital_line_keeps_a_clear_claim_off_fast_track(
    api: Api, app: FastAPI, fake_llm: FakeLLM, planted: str
) -> None:
    prepared = prepared_claim(api, app, fake_llm)
    assert recommended(api, prepared.claim_id)["recommendation"] == "fast_track"
    stored = _upload(api, prepared.claim_id, PLANTED[planted], declared=False)
    assert stored["kind"] == "medical_report", "ADR-181 reads it as hospital paperwork"

    before = recommended(api, prepared.claim_id)
    _off_fast_track(before)
    assert CODE in codes(before), before["reasons"]

    _rerun(api, prepared.claim_id)
    body = recommended(api, prepared.claim_id)

    _off_fast_track(body)
    assert codes(body) == {CODE}, body["reasons"]
    (reason,) = body["reasons"]
    assert reason["stage"] == "documents"
    assert evidence(body, CODE, "document") == [
        {
            "type": "document",
            "id": stored["document_id"],
            "kind": "medical_report",
            "detected": DETECTED[planted],
        }
    ]
    assert set(body["stages"].values()) == {"completed"}, "the stages alone look clear"


def test_a_declared_report_keeps_a_clear_claim_off_fast_track(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """The insider route: any intake role may declare medical_report (ADR-072)."""
    prepared = prepared_claim(api, app, fake_llm)
    stored = _upload(api, prepared.claim_id, PLANTED["fir"], declared=True)
    _rerun(api, prepared.claim_id)

    body = recommended(api, prepared.claim_id)

    _off_fast_track(body)
    assert codes(body) == {CODE}, body["reasons"]
    assert evidence(body, CODE, "document") == [
        {"type": "document", "id": stored["document_id"], "kind": "medical_report"}
    ]


def test_the_same_claim_without_the_report_is_fast_tracked(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """Control: the plain estimate, with no hospital line, changes nothing."""
    prepared = prepared_claim(api, app, fake_llm)
    stored = _upload(
        api, prepared.claim_id, ["REPAIR ESTIMATE", "Rear bumper Rs 42000"], declared=False
    )
    assert stored["kind"] == "document"
    _rerun(api, prepared.claim_id)

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "fast_track", body["reasons"]


def test_a_medical_report_with_an_open_fraud_signal_still_refers(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """The rule only adds a review reason: an open signal still refers the claim."""
    doubled = [
        (line["item"], 2 * line["amount"]) for line in fixture("CL-30418", "estimate.json")["items"]
    ]
    prepared = prepared_claim(api, app, fake_llm, lines=doubled)
    access.medical_report_on(api, prepared.claim_id)
    _rerun(api, prepared.claim_id)

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "refer_to_investigation", body["reasons"]
    assert {"fraud_signal_open", CODE} <= codes(body), body["reasons"]


def test_the_reason_cites_ids_and_codes_only(
    api: Api, app: FastAPI, db: Database, fake_llm: FakeLLM, caplog: pytest.LogCaptureFixture
) -> None:
    """The report names a canary patient and diagnosis: neither reaches the body, the audit
    rows or the logs."""
    prepared = prepared_claim(api, app, fake_llm)
    with caplog.at_level(logging.INFO, logger="app"):
        response = access.upload_document(
            api, prepared.claim_id, access.medical_pdf(), document_kind=None
        )
        assert response.status_code == 201 and response.json()["kind"] == "medical_report"
        body = recommended(api, prepared.claim_id)
        stored = api.call("adj_a", "GET", f"/claims/{prepared.claim_id}/recommendation")

    assert CODE in codes(body)
    for item in evidence(body, CODE, "document"):
        assert set(item) <= {"type", "id", "kind", "detected"}, item
    logs = [("log", json.dumps(getattr(r, "fields", {}), default=str)) for r in caplog.records]
    answers = [("post", json.dumps(body)), ("get", stored.text)]
    assert access.leaks(answers, logs, access.audit_texts(db)) == []


def test_an_unattached_medical_report_affects_no_claim(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """A report intake could not tie to a claim (needs_review) belongs to none (ADR-027)."""
    prepared = prepared_claim(api, app, fake_llm)
    response = api.client.post(
        "/intake/documents",
        data={"kind": "document", "document_kind": "medical_report"},
        files={"file": ("report.pdf", access.medical_pdf(), documents.PDF)},
        headers={
            "Authorization": f"Bearer {api.tokens['intake']}",
            "Idempotency-Key": new_key("medical"),
        },
    )
    assert response.status_code == 201, response.status_code
    assert response.json()["claim_id"] is None

    body = recommended(api, prepared.claim_id)

    assert body["recommendation"] == "fast_track", body["reasons"]


def test_a_report_detected_on_a_resend_stays_document_unread(
    api: Api, app: FastAPI, db: Database, fake_llm: FakeLLM, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ADR-181 D1: a scan stored as a plain document while a page was unread keeps its kind
    when a resend reads as medical; its late page stays unread, so ADR-154's reason keeps
    the claim off fast_track, and this rule adds nothing."""
    prepared = prepared_claim(api, app, fake_llm)
    pdf = documents.pdf_with_text(["Workshop job card, page 1"])
    readings = iter(
        [
            readers.Reading(
                [
                    readers.PageText("Workshop job card, page 1", readers.OcrStatus.DONE),
                    readers.PageText(None, readers.OcrStatus.PENDING),
                ]
            ),
            readers.Reading(
                [
                    readers.PageText("Workshop job card, page 1", readers.OcrStatus.DONE),
                    readers.PageText("DISCHARGE SUMMARY", readers.OcrStatus.DONE),
                ]
            ),
        ]
    )

    def read(*_args: Any, **_kwargs: Any) -> readers.Reading:
        return next(readings)

    with monkeypatch.context() as patched:
        patched.setattr(readers, "read", read)
        first = access.upload_document(api, prepared.claim_id, pdf, document_kind=None)
        again = access.upload_document(api, prepared.claim_id, pdf, document_kind=None)
    assert again.status_code == 200 and again.json()["kind"] == "document"
    document_id = first.json()["document_id"]
    with db.session() as session:
        pages = session.scalars(
            select(DocumentPage).where(DocumentPage.document_id == document_id)
        ).all()
        assert sorted(p.text_tokenised is None for p in pages) == [False, True]
    _rerun(api, prepared.claim_id)

    body = recommended(api, prepared.claim_id)

    _off_fast_track(body)
    assert codes(body) == {"document_unread"}, body["reasons"]


def test_a_payout_on_such_a_claim_still_needs_its_approval(
    api: Api, app: FastAPI, fake_llm: FakeLLM
) -> None:
    """The recommendation is advice: a planted report changes the routing, never who may
    approve. Proposed and not approved, the payout is not executed."""
    prepared = prepared_claim(api, app, fake_llm)
    _upload(api, prepared.claim_id, PLANTED["fir"], declared=False)
    _rerun(api, prepared.claim_id)
    body = recommended(api, prepared.claim_id)
    _off_fast_track(body)

    proposed = api.propose(prepared.claim_id, body["reserve"]["amount"])
    assert proposed.status_code == 201, proposed.text
    payment_id = str(proposed.json()["payment_id"])
    executed = api.execute(payment_id)

    assert executed.status_code != 200, executed.text
    assert api.payment(payment_id)["status"] != "paid"
