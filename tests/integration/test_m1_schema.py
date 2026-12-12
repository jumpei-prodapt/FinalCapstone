"""M1 data model: the database itself refuses rows that would break a rule (PLAN.md 2.5).

Runs on SQLite (make check) and PostgreSQL (make check-pg). Each test gets a fresh schema
from the shared fixtures. Values are tokens and codes only, never clear sensitive data.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import date

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, StatementError
from sqlalchemy.orm import Session

from app.db import Database
from app.domain import (
    ClaimStatus,
    ClauseKind,
    CoverageOutcome,
    DocumentKind,
    DocumentLink,
    DocumentWarningCode,
    OcrStatus,
    ReviewStatus,
    SourceFormat,
)
from app.models import (
    Claim,
    CoverageAssessment,
    CoverageMissingDocument,
    CoverageResult,
    Document,
    DocumentOriginal,
    DocumentPage,
    DocumentWarning,
    ExtractedFact,
    PolicyClause,
    PolicyWording,
)

FP_A = "a" * 64
FP_B = "b" * 64


def _claim(claim_id: str, plate: str | None = None) -> Claim:
    """A claim; each claim id gets its own plate token unless one is given, because one
    policy, plate and incident date is one incident (uq_claim_incident)."""
    return Claim(
        claim_id=claim_id,
        policy_number="tok_pol_aaaaaaaaaaaaaaaaaaaa",
        incident_date=date(2026, 12, 1),
        reported_date=date(2026, 12, 2),
        incident_type="collision",
        location="tok_addr_aaaaaaaaaaaaaaaaaaaa",
        description="Rear-ended at a signal",
        vehicle_reg=plate or f"tok_plate_{claim_id[3:].zfill(20)}",
        vin="tok_vin_aaaaaaaaaaaaaaaaaaaa",
        estimate_paise=18_000_000,
        status=ClaimStatus.RECEIVED,
        claimant_name="tok_name_aaaaaaaaaaaaaaaaaaaa",
        claimant_phone="tok_phone_aaaaaaaaaaaaaaaaaaaa",
        claimant_email="tok_email_aaaaaaaaaaaaaaaaaaaa",
        claimant_address="tok_addr_aaaaaaaaaaaaaaaaaaaa",
        claimant_licence="tok_lic_aaaaaaaaaaaaaaaaaaaa",
    )


def _document(claim_id: str | None, fingerprint: str = FP_A, **overrides: object) -> Document:
    values: dict[str, object] = {
        "document_id": str(uuid.uuid4()),
        "claim_id": claim_id,
        "link": DocumentLink.ATTACHED,
        "kind": DocumentKind.REPAIR_ESTIMATE,
        "source_format": SourceFormat.SCAN,
        "content_fingerprint": fingerprint,
        "page_count": 2,
        "ocr_status": OcrStatus.DONE,
        "storage_ref": "orig:" + str(uuid.uuid4()),
    }
    values.update(overrides)
    return Document(**values)


def _page(document_id: str, page_no: int = 1, **overrides: object) -> DocumentPage:
    values: dict[str, object] = {
        "document_id": document_id,
        "page_no": page_no,
        "ocr_status": OcrStatus.DONE,
        "ocr_confidence": 0.93,
        "text_tokenised": "Estimate for tok_plate_aaaaaaaaaaaaaaaaaaaa",
    }
    values.update(overrides)
    return DocumentPage(**values)


@pytest.fixture
def base(db: Database) -> dict[str, object]:
    """Two claims, a scanned estimate with one page on the first, and two wording versions
    with an own-damage clause each."""
    with db.session() as s:
        s.add_all([_claim("CL-30418"), _claim("CL-30877")])
        s.flush()
        doc = _document("CL-30418")
        other_doc = _document("CL-30877")
        s.add_all([doc, other_doc])
        s.flush()
        s.add_all([_page(doc.document_id), _page(other_doc.document_id)])
        w1 = PolicyWording(
            product_code="MOTOR-PKG",
            version="2025.1",
            effective_from=date(2025, 4, 1),
            effective_to=date(2026, 4, 1),
            title="Private car package policy",
        )
        w2 = PolicyWording(
            product_code="MOTOR-PKG",
            version="2026.1",
            effective_from=date(2026, 4, 1),
            effective_to=None,
            title="Private car package policy",
        )
        s.add_all([w1, w2])
        s.flush()
        c1 = _clause(w1.id)
        c2 = _clause(w2.id)
        s.add_all([c1, c2])
        s.flush()
        assessment = CoverageAssessment(
            id=str(uuid.uuid4()),
            claim_id="CL-30418",
            wording_id=w2.id,
            model_version="gpt-6-luna",
            prompt_version="coverage-v1",
            policy_index_version="idx-2026.1-1",
        )
        s.add(assessment)
        return {
            "doc": doc.document_id,
            "other_doc": other_doc.document_id,
            "w1": w1.id,
            "w2": w2.id,
            "clause_w1": c1.id,
            "clause_w2": c2.id,
            "assessment": assessment.id,
        }


def _clause(wording_id: int) -> PolicyClause:
    return PolicyClause(
        wording_id=wording_id,
        clause_code="OD-2.1",
        kind=ClauseKind.COVER,
        title="Own damage: accidental external means",
        text="The company will indemnify the insured against loss or damage to the vehicle...",
        page_start=3,
        page_end=4,
    )


def _fact(base: dict[str, object], **overrides: object) -> ExtractedFact:
    values: dict[str, object] = {
        "claim_id": "CL-30418",
        "document_id": base["doc"],
        "page_no": 1,
        "field_name": "estimate_amount",
        "value_tokenised": "180000.00",
        "confidence": 0.62,
        "needs_review": True,
        "review_status": ReviewStatus.PENDING,
        "model_version": "gpt-6-luna",
        "prompt_version": "extract-v1",
    }
    values.update(overrides)
    return ExtractedFact(**values)


def _result(base: dict[str, object], **overrides: object) -> CoverageResult:
    values: dict[str, object] = {
        "assessment_id": base["assessment"],
        "claim_id": "CL-30418",
        "wording_id": base["w2"],
        "condition_code": "accidental_damage",
        "condition": "Loss or damage by accidental external means",
        "result": CoverageOutcome.MET,
        "clause_id": base["clause_w2"],
        "evidence_document_id": base["doc"],
        "evidence_page": 1,
    }
    values.update(overrides)
    return CoverageResult(**values)


def _refused(db: Database, make: Callable[[Session], None]) -> None:
    with pytest.raises((IntegrityError, StatementError)), db.session() as s:
        make(s)
        s.flush()


def _accepted(db: Database, make: Callable[[Session], None]) -> None:
    with db.session() as s:
        make(s)
        s.flush()


# --- documents and pages ---


def test_same_content_twice_on_one_claim_is_refused(db: Database, base: dict[str, object]) -> None:
    _refused(db, lambda s: s.add(_document("CL-30418", FP_A)))


def test_same_content_on_another_claim_is_kept(db: Database, base: dict[str, object]) -> None:
    # Same photo on a different incident: two claims, flagged later, not merged. The
    # fixture already put FP_A on both claims; a lookup by fingerprint finds both.
    with db.session() as s:
        stmt = select(Document.claim_id).where(Document.content_fingerprint == FP_A)
        assert sorted(s.scalars(stmt)) == ["CL-30418", "CL-30877"]
    _accepted(db, lambda s: s.add(_document("CL-30877", FP_B)))


def test_document_needs_a_known_claim(db: Database, base: dict[str, object]) -> None:
    _refused(db, lambda s: s.add(_document("CL-99999", FP_B)))


def test_one_claim_per_incident(db: Database, base: dict[str, object]) -> None:
    """ADR-027 held by the database: the same policy, plate and incident date twice is
    refused; another date, or another plate, is another incident."""
    plate = "tok_plate_00000000000000030418"  # CL-30418's, from _claim
    _refused(db, lambda s: s.add(_claim("CL-30500", plate=plate)))
    _accepted(db, lambda s: s.add(_claim("CL-30501")))
    other_day = _claim("CL-30502", plate=plate)
    other_day.incident_date = date(2026, 11, 20)
    _accepted(db, lambda s: s.add(other_day))


def test_a_long_tokenised_location_fits(db: Database, base: dict[str, object]) -> None:
    """A 200-character location whose values became tokens is longer than 200."""
    claim = _claim("CL-30503")
    claim.location = "near tok_addr_aaaaaaaaaaaaaaaaaaaa " * 12
    _accepted(db, lambda s: s.add(claim))


def test_a_document_waiting_for_review_has_no_claim(db: Database, base: dict[str, object]) -> None:
    """ADR-027: needs_review documents belong to no claim; attached ones to exactly one."""
    _accepted(db, lambda s: s.add(_document(None, FP_B, link=DocumentLink.NEEDS_REVIEW)))
    _refused(db, lambda s: s.add(_document("CL-30418", FP_B, link=DocumentLink.NEEDS_REVIEW)))
    _refused(db, lambda s: s.add(_document(None, FP_B)))


def test_only_photos_carry_a_perceptual_hash(db: Database, base: dict[str, object]) -> None:
    photo = {"kind": DocumentKind.PHOTO, "source_format": SourceFormat.PHOTO, "page_count": 1}
    _accepted(
        db,
        lambda s: s.add(
            _document(
                "CL-30418",
                FP_B,
                perceptual_hash="0f0f0f0f0f0f0f0f",
                ocr_status=OcrStatus.NOT_REQUIRED,
                **photo,
            )
        ),
    )
    _refused(
        db, lambda s: s.add(_document("CL-30418", "c" * 64, perceptual_hash="0f0f0f0f0f0f0f0f"))
    )


def test_originals_and_warnings_point_at_real_rows(db: Database, base: dict[str, object]) -> None:
    doc = str(base["doc"])
    _refused(
        db,
        lambda s: s.add(
            DocumentOriginal(storage_ref="orig-x", document_id=str(uuid.uuid4()), ciphertext=b"x")
        ),
    )
    _refused(
        db,
        lambda s: s.add(
            DocumentWarning(
                document_id=doc, code=DocumentWarningCode.PHOTO_REUSED, other_claim_id="CL-99999"
            )
        ),
    )
    _accepted(
        db,
        lambda s: s.add(
            DocumentWarning(
                document_id=doc, code=DocumentWarningCode.PHOTO_REUSED, other_claim_id="CL-30877"
            )
        ),
    )


@pytest.mark.parametrize(
    ("source_format", "ocr_status"),
    [
        (SourceFormat.SCAN, OcrStatus.NOT_REQUIRED),
        (SourceFormat.EMAIL, OcrStatus.DONE),
        (SourceFormat.PHOTO, OcrStatus.PENDING),
    ],
)
def test_only_scans_are_ocrd(
    db: Database, base: dict[str, object], source_format: SourceFormat, ocr_status: OcrStatus
) -> None:
    _refused(
        db,
        lambda s: s.add(
            _document("CL-30418", FP_B, source_format=source_format, ocr_status=ocr_status)
        ),
    )


def test_digital_document_without_ocr_is_accepted(db: Database, base: dict[str, object]) -> None:
    _accepted(
        db,
        lambda s: s.add(
            _document(
                "CL-30418",
                FP_B,
                kind=DocumentKind.EMAIL,
                source_format=SourceFormat.EMAIL,
                ocr_status=OcrStatus.NOT_REQUIRED,
                page_count=1,
            )
        ),
    )


def test_document_page_rules(db: Database, base: dict[str, object]) -> None:
    doc = str(base["doc"])
    _refused(db, lambda s: s.add(_document("CL-30418", FP_B, page_count=0)))
    _refused(db, lambda s: s.add(_page(doc, page_no=0)))
    _refused(db, lambda s: s.add(_page(doc, page_no=1)))  # page 1 exists
    _refused(db, lambda s: s.add(_page(doc, page_no=2, ocr_status=OcrStatus.PARTIAL)))
    _refused(db, lambda s: s.add(_page(doc, page_no=2, ocr_confidence=1.5)))
    _refused(db, lambda s: s.add(_page(doc, page_no=2, ocr_status=OcrStatus.FAILED)))  # has text
    _accepted(
        db,
        lambda s: s.add(
            _page(
                doc,
                page_no=2,
                ocr_status=OcrStatus.FAILED,
                ocr_confidence=None,
                text_tokenised=None,
            )
        ),
    )


def test_unknown_enum_values_are_refused(db: Database, base: dict[str, object]) -> None:
    _refused(db, lambda s: s.add(_document("CL-30418", FP_B, source_format="fax")))
    _refused(db, lambda s: s.add(_document("CL-30418", FP_B, kind="rejection_letter")))


# --- extracted facts ---


def test_low_confidence_fact_waiting_for_a_human_is_accepted(
    db: Database, base: dict[str, object]
) -> None:
    _accepted(db, lambda s: s.add(_fact(base)))


@pytest.mark.parametrize("confidence", [-0.01, 1.01])
def test_confidence_outside_zero_to_one_is_refused(
    db: Database, base: dict[str, object], confidence: float
) -> None:
    _refused(db, lambda s: s.add(_fact(base, confidence=confidence)))


def test_review_flag_and_status_agree(db: Database, base: dict[str, object]) -> None:
    _refused(db, lambda s: s.add(_fact(base, needs_review=False)))  # status pending
    _refused(
        db,
        lambda s: s.add(_fact(base, needs_review=True, review_status=ReviewStatus.NOT_REQUIRED)),
    )
    _accepted(
        db,
        lambda s: s.add(
            _fact(
                base, confidence=0.98, needs_review=False, review_status=ReviewStatus.NOT_REQUIRED
            )
        ),
    )


def test_a_correction_carries_the_corrected_value(db: Database, base: dict[str, object]) -> None:
    _refused(db, lambda s: s.add(_fact(base, review_status=ReviewStatus.CORRECTED)))
    _refused(db, lambda s: s.add(_fact(base, corrected_value_tokenised="175000.00")))
    _accepted(
        db,
        lambda s: s.add(
            _fact(
                base,
                review_status=ReviewStatus.CORRECTED,
                corrected_value_tokenised="175000.00",
                reviewed_by="adj_a",
            )
        ),
    )


def test_model_and_prompt_versions_come_together(db: Database, base: dict[str, object]) -> None:
    _refused(db, lambda s: s.add(_fact(base, prompt_version=None)))
    _accepted(db, lambda s: s.add(_fact(base, model_version=None, prompt_version=None)))


def test_fact_source_is_an_existing_page_of_the_same_claim(
    db: Database, base: dict[str, object]
) -> None:
    _refused(db, lambda s: s.add(_fact(base, page_no=2)))  # page never received
    _refused(db, lambda s: s.add(_fact(base, document_id=base["other_doc"])))  # other claim


# --- policy wording ---


def test_wording_in_force_on_the_incident_date_is_selectable(
    db: Database, base: dict[str, object]
) -> None:
    def in_force(on: date) -> list[str]:
        with db.session() as s:
            stmt = select(PolicyWording.version).where(
                PolicyWording.product_code == "MOTOR-PKG",
                PolicyWording.effective_from <= on,
                (PolicyWording.effective_to.is_(None)) | (PolicyWording.effective_to > on),
            )
            return list(s.scalars(stmt))

    assert in_force(date(2026, 3, 31)) == ["2025.1"]
    assert in_force(date(2026, 4, 1)) == ["2026.1"]  # effective_to is exclusive
    assert in_force(date(2025, 1, 1)) == []


def test_wording_period_and_version_rules(db: Database, base: dict[str, object]) -> None:
    def wording(**overrides: object) -> PolicyWording:
        values: dict[str, object] = {
            "product_code": "MOTOR-PKG",
            "version": "2027.1",
            "effective_from": date(2027, 4, 1),
            "effective_to": None,
            "title": "t",
        }
        values.update(overrides)
        return PolicyWording(**values)

    _refused(db, lambda s: s.add(wording(effective_to=date(2027, 4, 1))))
    _refused(db, lambda s: s.add(wording(version="2026.1")))  # version exists
    _refused(db, lambda s: s.add(wording(effective_from=date(2026, 4, 1))))  # same start


def test_clause_rules(db: Database, base: dict[str, object]) -> None:
    w2 = int(str(base["w2"]))
    _refused(db, lambda s: s.add(_clause(w2)))  # OD-2.1 exists in this version
    bad_pages = _clause(w2)
    bad_pages.clause_code, bad_pages.page_start, bad_pages.page_end = "OD-2.2", 5, 4
    _refused(db, lambda s: s.add(bad_pages))


# --- coverage results ---


def test_met_with_both_citations_is_accepted(db: Database, base: dict[str, object]) -> None:
    _accepted(db, lambda s: s.add(_result(base)))


@pytest.mark.parametrize("outcome", [CoverageOutcome.MET, CoverageOutcome.NOT_MET])
def test_a_definite_result_needs_evidence(
    db: Database, base: dict[str, object], outcome: CoverageOutcome
) -> None:
    _refused(
        db,
        lambda s: s.add(
            _result(base, result=outcome, evidence_document_id=None, evidence_page=None)
        ),
    )


def test_unclear_without_evidence_lists_missing_documents(
    db: Database, base: dict[str, object]
) -> None:
    with db.session() as s:
        result = _result(
            base,
            condition_code="valid_licence",
            condition="Valid driving licence at the time of loss",
            result=CoverageOutcome.UNCLEAR,
            evidence_document_id=None,
            evidence_page=None,
        )
        s.add(result)
        s.flush()
        s.add(
            CoverageMissingDocument(result_id=result.id, document_kind=DocumentKind.DRIVING_LICENCE)
        )
        result_id = result.id
    _refused(
        db,
        lambda s: s.add(
            CoverageMissingDocument(result_id=result_id, document_kind=DocumentKind.DRIVING_LICENCE)
        ),
    )


def test_evidence_document_and_page_come_together(db: Database, base: dict[str, object]) -> None:
    _refused(db, lambda s: s.add(_result(base, result=CoverageOutcome.UNCLEAR, evidence_page=None)))


def test_evidence_must_be_an_existing_page_of_the_same_claim(
    db: Database, base: dict[str, object]
) -> None:
    _refused(db, lambda s: s.add(_result(base, evidence_page=2)))
    _refused(db, lambda s: s.add(_result(base, evidence_document_id=base["other_doc"])))


def test_clause_must_belong_to_the_assessed_wording_version(
    db: Database, base: dict[str, object]
) -> None:
    _refused(db, lambda s: s.add(_result(base, clause_id=base["clause_w1"])))


def test_result_must_match_its_assessment(db: Database, base: dict[str, object]) -> None:
    _refused(db, lambda s: s.add(_result(base, claim_id="CL-30877")))
    _refused(db, lambda s: s.add(_result(base, wording_id=base["w1"], clause_id=base["clause_w1"])))


def test_one_result_per_condition_per_assessment(db: Database, base: dict[str, object]) -> None:
    _accepted(db, lambda s: s.add(_result(base)))
    _refused(db, lambda s: s.add(_result(base)))


def test_unknown_coverage_outcome_is_refused(db: Database, base: dict[str, object]) -> None:
    _refused(db, lambda s: s.add(_result(base, result="excluded")))
