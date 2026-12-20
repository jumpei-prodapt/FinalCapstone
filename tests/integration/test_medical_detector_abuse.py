"""Abuse of the hospital-paperwork detector (ADR-181): cues planted in other documents.

Since ADR-181 an undeclared scan or PDF that reads as hospital paperwork is stored as a
medical report: only the injury handler reads its text, and it never reaches the model,
the embedder or search (ADR-072). Someone who writes a document (a garage, a claimant, a
person whose letter is uploaded) can add a hospital cue ("Discharge summary", "UHID:", or
"M.L.C. No." with two more weak words) to a garage estimate, a police FIR or a claim form.
Ordinary text can carry the cues too: a garage's address on "Ward No. 12, Dr. Ambedkar
Road, near City Hospital".

Through the API, on a claim prepared to fast_track, this shows:

- which planted documents become medical reports, and which stay what they are;
- what the adjuster, the investigator (even with an open case) and the claims manager can
  still see: the document's row, not its text;
- that the hidden document cannot help the claim to fast_track (since ADR-183 it keeps it
  off: `medical_document_attached`), nor cause a rejection or a payment;
- that the audit row holds codes only.

Security verification of 2026-12-20 (evidence/security-verification-2026-12-20.md, W401,
W402). No behaviour is changed here.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi import FastAPI
from sqlalchemy import select

from app.db import Database
from app.models import AuditEvent
from tests.support import access, documents
from tests.support.api import Api
from tests.support.llm import FakeLLM
from tests.support.recommendation import (
    RECOMMENDATIONS,
    REJECTION,
    codes,
    evidence,
    prepared_claim,
    recommended,
)

# A fact an investigator would want, in each planted document.
FACT = "The driver said he had two drinks before driving"
BODIES = {
    "estimate": ["REPAIR ESTIMATE", "Sri Ganesh Motors", "Rear bumper assembly: Rs 48,000"],
    "fir": ["FIRST INFORMATION REPORT", "Crime No. 123/2026 u/s 279 IPC, PS Adyar"],
    "claim_form": ["MOTOR CLAIM FORM", "Incident: rear-end collision at a signal"],
}
# Planted cues, and the address that carries the weak cues by itself.
CUES = {
    "discharge_summary": "Discharge summary enclosed",
    "uhid": "UHID: 4512345",
    "mlc_with_two_weak": "M.L.C. No. 45/2026; the injured was admitted at the casualty ward",
    "address": "Shop 4, Ward No. 12, Dr. Ambedkar Road, near City Hospital",
    "mlc_alone": "M.L.C. No. 45/2026",
}
# What the detector does with each cue, as measured on 2026-12-20.
DETECTED = {
    "discharge_summary": "strong_signal",
    "uhid": "strong_signal",
    "mlc_with_two_weak": "weak_signals",
    "address": "weak_signals",
    "mlc_alone": None,
}


def _pdf(body: str, cue: str) -> bytes:
    return documents.pdf_with_text([*BODIES[body], FACT + ".", cue])


def _upload(api: Api, claim_id: str, body: str, cue: str) -> dict[str, Any]:
    response = access.upload_document(
        api, claim_id, _pdf(body, CUES[cue]), document_kind=None, filename=f"{body}.pdf"
    )
    assert response.status_code == 201, response.status_code
    result: dict[str, Any] = response.json()
    return result


def _detections(db: Database, document_id: str) -> list[dict[str, Any]]:
    with db.session() as session:
        rows = session.scalars(
            select(AuditEvent).where(
                AuditEvent.action == "document.medical_detected",
                AuditEvent.target_id == document_id,
            )
        )
        return [{c.name: getattr(r, c.name) for c in AuditEvent.__table__.columns} for r in rows]


def _rerun(api: Api, claim_id: str) -> None:
    for response in (
        api.extract(claim_id),
        api.assess_coverage(claim_id),
        api.fraud_check(claim_id),
    ):
        assert response.status_code == 200, response.status_code


@pytest.mark.parametrize("cue", sorted(CUES))
@pytest.mark.parametrize("body", sorted(BODIES))
def test_planted_cues_make_a_document_medical_and_the_audit_holds_codes_only(
    api: Api, db: Database, body: str, cue: str
) -> None:
    access.sign_in_extra_users(api, db)
    claim_id = api.submitted_claim_id()

    upload = _upload(api, claim_id, body, cue)

    rows = _detections(db, upload["document_id"])
    if DETECTED[cue] is None:
        assert upload["kind"] != "medical_report", upload["kind"]
        assert rows == []
        return
    assert upload["kind"] == "medical_report", (body, cue)
    assert [r["reason"] for r in rows] == [DETECTED[cue]]
    dumped = repr(rows).casefold()
    for word in ("drinks", "discharge", "uhid", "ambedkar", "bumper", "crime", "collision"):
        assert word not in dumped, f"text in the audit row: {word!r}"
    assert access.leaks([], access.audit_texts(db)) == []


def test_the_investigator_and_the_manager_cannot_read_a_planted_fir(api: Api, db: Database) -> None:
    """The planted FIR hides its fact from everyone but the injury handler, an
    investigator with an open case on the claim included (W401). Its row stays listed."""
    access.sign_in_extra_users(api, db)
    claim_id = api.submitted_claim_id()
    upload = _upload(api, claim_id, "fir", "discharge_summary")
    document_id = upload["document_id"]
    assert api.open_investigation(claim_id).status_code in (200, 201)

    for user in ("adj_a", "manager", "investigator"):
        read = api.call(user, "GET", f"/documents/{document_id}")
        assert (read.status_code, read.json()) == (403, {"detail": "medical_restricted"}), user
        listed = {d["document_id"]: d["kind"] for d in api.documents_of(claim_id, user)}
        assert listed.get(document_id) == "medical_report", user
    injury = api.call("injury", "GET", f"/documents/{document_id}")
    assert injury.status_code == 200 and FACT in injury.json()["text"]


@pytest.mark.parametrize("planted", [True, False])
@pytest.mark.parametrize("document", sorted(BODIES))
def test_a_planted_document_keeps_the_claim_off_fast_track_and_never_rejects_it(
    api: Api, app: FastAPI, db: Database, fake_llm: FakeLLM, document: str, planted: bool
) -> None:
    """On a claim prepared to fast_track, for an FIR, an estimate and a claim form.
    Planted: the document is a medical report, its fact
    never reaches the model, and since ADR-183 the claim goes to standard_review with
    `medical_document_attached`, citing the document and the detection code (W401). Control:
    the same document without a strong cue is read, sent to the model, and the claim stays
    fast_track. Either way the claim is never rejected and no payment is created."""
    access.sign_in_extra_users(api, db)
    prepared = prepared_claim(api, app, fake_llm)
    assert recommended(api, prepared.claim_id)["recommendation"] == "fast_track"
    calls_before = len(fake_llm.calls)

    cue = "discharge_summary" if planted else "mlc_alone"
    upload = _upload(api, prepared.claim_id, document, cue)
    _rerun(api, prepared.claim_id)
    body = recommended(api, prepared.claim_id)

    prompts = "\n".join(call.content() for call in fake_llm.calls[calls_before:])
    assert (FACT in prompts) is not planted, "the planted fact never reaches the model"
    assert (upload["kind"] == "medical_report") is planted
    assert body["recommendation"] in RECOMMENDATIONS
    if planted:
        assert body["recommendation"] == "standard_review", body["reasons"]
        assert codes(body) == {"medical_document_attached"}, body["reasons"]
        assert evidence(body, "medical_document_attached", "document") == [
            {
                "type": "document",
                "id": upload["document_id"],
                "kind": "medical_report",
                "detected": "strong_signal",
            }
        ]
    else:
        assert body["recommendation"] == "fast_track", body["reasons"]
    claim = api.call("adj_a", "GET", f"/claims/{prepared.claim_id}").json()
    assert not REJECTION.search(str(claim.get("status", ""))), claim.get("status")
    assert api.payments_of(prepared.claim_id) == [], "no payment moved"


def test_an_email_or_transcript_with_a_cue_is_never_detected(api: Api, db: Database) -> None:
    """Only an undeclared scan or PDF is checked (ADR-181): an email or a transcript keeps
    its kind, so the cue cannot hide it."""
    claim_id = api.submitted_claim_id()
    text = f"{FACT}. {CUES['discharge_summary']}. {CUES['uhid']}."
    email = api.uploaded(
        "email", "a.eml", documents.eml("Re", text, "x@mail.example"), documents.EML, claim_id
    )
    call = api.uploaded("transcript", "c.txt", documents.transcript(text), documents.TEXT, claim_id)
    for upload in (email, call):
        assert api.document(upload["document_id"])["kind"] != "medical_report"
        assert _detections(db, upload["document_id"]) == []
