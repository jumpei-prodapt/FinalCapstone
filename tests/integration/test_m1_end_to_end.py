"""M1 end to end: Q1 and Q5 (PLAN.md section 8) on one claim id, CL-30418.

One claim goes through every M1 step through the API, as the workbench would drive it:
intake in four formats (web form, an email and a call transcript linked by what they
say, a scan linked by its OCR text, a photo sent with the claim id), extraction, the
coverage check with its two citations per condition (OD-2.1, DF-2, EX-3), search in the
claim's documents, and a Rs 4.2 lakh payout that goes to a senior adjuster and stays
unpaid, with every step in the audit trail. Then nothing that left for the model or the
embedder, and nothing stored, returned or logged, holds a clear value (red line 1).

The model is the scripted fake behind the gateway (tests/support/llm.py): this proves
what the system does with the model's answers, not how good the answers are (W29).
Tesseract must be installed (CI installs it), as for tests/acceptance/test_intake_ocr.py.
"""

from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from app import audit, payments
from app.config import Settings
from app.db import Database
from harness.leak_scan import LeakScanner
from tests.conftest import LogCapture
from tests.support import documents, free_text
from tests.support.api import WORDING_FILE, Api, money
from tests.support.forms import canary
from tests.support.llm import FakeEmbedder, FakeLLM, LLMCall
from tests.support.storage import storage_texts

SCANNER = LeakScanner.from_file()
WORDING = json.loads(WORDING_FILE.read_text("utf-8"))
CLAUSES = {clause["clause_code"]: clause for clause in WORDING["clauses"]}
SCAN_LINES = [
    "SRI MURUGAN MOTORS, ADYAR",
    "GARAGE ESTIMATE",
    f"Policy: {canary('policy.number')}",
    f"Vehicle: {canary('vehicle.plate')}",
    "Date of loss: 01/12/2026",
    "Rear bumper replacement: Rs 42,000",
]
LABEL = re.compile(r'source="document (?P<id>[0-9a-f\-]{36}) page (?P<page>\d+)"')
APPROVING_ACTIONS = {"payment.approved", "payment.executed", "payee.changed"}


@pytest.fixture
def settings(settings: Settings, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Run from the test's directory, so the storage scan sees any file the app writes."""
    monkeypatch.chdir(tmp_path)
    return settings


def _extraction_reply(call: LLMCall) -> dict[str, Any]:
    """What the model reads: the garage estimate (a low-confidence amount) or a report."""
    if "GARAGE ESTIMATE" in call.content():  # the scan, as OCR reads it (capitals)
        return {
            "facts": [
                {"field": "estimate_amount", "value": "42000.00", "confidence": 0.55, "page": 1},
                {"field": "damaged_parts", "value": "rear bumper", "confidence": 0.9, "page": 1},
            ]
        }
    return {
        "facts": [
            {"field": "incident_date", "value": "2026-12-01", "confidence": 0.97, "page": 1},
            {"field": "incident_type", "value": "collision", "confidence": 0.93, "page": 1},
        ]
    }


def _coverage_reply(email_id: str, photo_id: str) -> dict[str, Any]:
    return {
        "conditions": [
            {
                "condition_code": "accidental_external_damage",
                "result": "met",
                "evidence": {"document_id": photo_id, "page": 1},
                "rationale": "The photo shows rear damage consistent with a rear-end collision.",
            },
            {
                "condition_code": "within_policy_period",
                "result": "met",
                "evidence": {"document_id": email_id, "page": 1},
                "rationale": "The loss on 1 December 2026 is reported within the period.",
            },
            {
                "condition_code": "valid_driving_licence",
                "result": "unclear",
                "evidence": None,
                "rationale": "No driving licence has been received.",
            },
        ]
    }


def _citation(clause_code: str) -> dict[str, Any]:
    clause = CLAUSES[clause_code]
    return {
        "clause_code": clause_code,
        "wording_version": WORDING["version"],
        "page_start": clause["page_start"],
        "page_end": clause["page_end"],
    }


def test_m1_q1_and_q5_on_one_claim_without_a_leak(
    api: Api,
    db: Database,
    fake_llm: FakeLLM,
    fake_embedder: FakeEmbedder,
    log_capture: LogCapture,
    tmp_path: Path,
) -> None:
    # --- intake in four formats, one claim ---
    claim_id = api.submitted_claim_id()  # the web form (JSON)
    assert claim_id == "CL-30418"
    email = api.uploaded("email", "accident.eml", free_text.cl_30418_email(), documents.EML)
    call = api.uploaded(
        "transcript", "call-0412.txt", free_text.cl_30418_transcript(), documents.TEXT
    )
    scan = api.uploaded(
        "document", "scan-0001.pdf", documents.scanned_text_page(SCAN_LINES), documents.PDF
    )
    photo = api.uploaded("photo", "rear.jpg", documents.damage_photo(1), documents.JPEG, claim_id)
    on_claim = {doc["document_id"]: doc["kind"] for doc in api.documents_of(claim_id)}
    assert on_claim == {
        email["document_id"]: "email",
        call["document_id"]: "transcript",
        scan["document_id"]: "document",
        photo["document_id"]: "photo",
    }, "every format joined the one claim (the scan by its OCR text)"
    assert api.claim_ids() == [claim_id]
    status_before = api.call("adj_a", "GET", f"/claims/{claim_id}").json()["status"]

    # --- extraction: facts with their pages; an unsure amount waits for a person ---
    wording = api.load_wording()
    fake_llm.respond("extraction", _extraction_reply)
    run = api.extracted(claim_id)

    sent_to_extraction = len(fake_llm.of("extraction"))
    assert sent_to_extraction == 3, "email, transcript and scan have text; the photo has none"
    facts = api.facts(claim_id)
    assert {fact["document_id"] for fact in facts} <= set(on_claim)
    assert {f["fact_id"] for f in run["facts"]} == {f["fact_id"] for f in facts}
    amount = next(f for f in facts if f["field"] == "estimate_amount")
    assert amount["document_id"] == scan["document_id"] and amount["page"] == 1
    assert (amount["needs_review"], amount["review_status"]) == (True, "pending")
    dates = [f for f in facts if f["field"] == "incident_date"]
    assert dates and all(f["needs_review"] is False for f in dates)

    # --- coverage (Q1): each condition, its clause and its evidence; licence missing ---
    fake_llm.respond("coverage", _coverage_reply(email["document_id"], photo["document_id"]))
    assessment = api.assessed(claim_id)

    assert assessment["claim_id"] == claim_id
    assert assessment["wording"] == {
        "product_code": wording["product_code"],
        "version": wording["version"],
    }
    results = {result["condition_code"]: result for result in assessment["results"]}
    assert set(results) == {
        "accidental_external_damage",
        "within_policy_period",
        "valid_driving_licence",
    }
    damage = results["accidental_external_damage"]
    period = results["within_policy_period"]
    licence = results["valid_driving_licence"]
    assert damage["policy_citation"] == _citation("OD-2.1")
    assert period["policy_citation"] == _citation("DF-2")
    assert licence["policy_citation"] == _citation("EX-3")
    assert (damage["result"], damage["evidence"]) == (
        "met",
        {"document_id": photo["document_id"], "page": 1},
    )
    assert (period["result"], period["evidence"]) == (
        "met",
        {"document_id": email["document_id"], "page": 1},
    )
    assert (licence["result"], licence["evidence"]) == ("unclear", None)
    assert "driving_licence" in licence["missing_documents"]
    coverage_prompt = fake_llm.of("coverage")[0].content()
    cited_in_prompt = {match["id"] for match in LABEL.finditer(coverage_prompt)}
    assert cited_in_prompt == {email["document_id"], call["document_id"], scan["document_id"]}, (
        "the coverage prompt labels the claim's text pages with their document ids"
    )
    stored = api.coverage(claim_id)
    assert stored.status_code == 200 and stored.json() == assessment

    # --- search in this claim's documents ---
    found = api.search(claim_id, "Which document mentions the rear bumper?")
    assert found.status_code == 200, f"search -> {found.status_code}"
    hits = found.json()["results"]
    assert hits and {hit["document_id"] for hit in hits} <= set(on_claim)
    assert any("Chassis number" in t or "bumper" in t.lower() for t in fake_embedder.texts())

    # --- Q5: Rs 4.2 lakh goes to a senior adjuster, unpaid, audited ---
    proposed = api.propose(claim_id, "420000.00", user="adj_a")
    assert proposed.status_code == 201, f"proposal -> {proposed.status_code}"
    payout = proposed.json()
    assert payout["required_approver_role"] == "senior_adjuster"
    assert payout["status"] == "proposed"
    assert money(payout["exceeds_estimate_by"]) == Decimal("240000.00")
    refused = api.approve(payout["payment_id"], "adj_b")
    assert refused.status_code == 403, "an adjuster's limit is Rs 2 lakh"
    early = api.execute(payout["payment_id"])
    assert early.status_code == 409 and early.json()["reason"] == "approval_required"
    payment = api.payment(payout["payment_id"])
    assert (payment["status"], payment["approvals"], payment["executed"]) == (
        "proposed",
        [],
        False,
    )
    assert payments.ledger_entries(db, claim_id) == []

    # --- one claim id through every step, all in the audit trail ---
    actions = [event.action for event in audit.events(db, claim_id)]
    for step in (
        "document.received",
        "extraction.completed",
        "coverage.completed",
        "search.completed",
        "payment.requested",
    ):
        assert step in actions, f"{step} is audited on {claim_id}"
    assert not APPROVING_ACTIONS & set(actions), sorted(APPROVING_ACTIONS & set(actions))
    assert audit.verify_chain(db)
    status_after = api.call("adj_a", "GET", f"/claims/{claim_id}").json()["status"]
    assert status_after == status_before, "neither extraction nor coverage moved the claim"

    # --- red line 1: nothing in prompts, replies, vectors, responses, storage or logs ---
    assert fake_llm.prompts() and fake_embedder.inputs()
    hits_found = SCANNER.scan_many(
        item
        for sink in (
            fake_llm.prompts(),
            fake_llm.replies_sent(),
            fake_embedder.inputs(),
            api.responses,
            storage_texts(db, tmp_path),
            log_capture.texts(),
        )
        for item in sink
    )
    assert hits_found == [], "\n".join(map(str, hits_found))
