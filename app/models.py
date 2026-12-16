"""Database tables.

Sensitive values are stored only as tokens; the clear value lives encrypted in
vault_entries. Money is stored as integer paise (no float, no SQLite Decimal issues) and
exposed as Decimal rupees.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
    event,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy import text as sql_text
from sqlalchemy.engine import Connection
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.domain import (
    ClaimStatus,
    ClauseKind,
    CoverageOutcome,
    DocumentKind,
    DocumentLink,
    DocumentWarningCode,
    ExcessReason,
    OcrStatus,
    PartMaterial,
    PaymentStatus,
    Recommendation,
    ReviewStatus,
    SourceFormat,
)
from app.vectors import EMBEDDING_DIMENSIONS, Embedding


def utcnow() -> datetime:
    return datetime.now(UTC)


def paise_to_rupees(paise: int) -> Decimal:
    return (Decimal(paise) / 100).quantize(Decimal("0.01"))


def rupees_to_paise(amount: Decimal) -> int:
    return int((amount * 100).to_integral_exact())


def _db_enum(enum_cls: type[StrEnum], name: str) -> SAEnum:
    return SAEnum(
        enum_cls,
        name=name,
        native_enum=True,
        create_constraint=True,
        values_callable=lambda members: [m.value for m in members],
        validate_strings=True,
    )


class Base(DeclarativeBase):
    pass


@event.listens_for(Base.metadata, "before_create")
def _vector_extension(_target: object, connection: Connection, **_kw: object) -> None:
    """pgvector must exist before a vector column can be created (ADR-004)."""
    if connection.dialect.name == "postgresql":
        connection.execute(sql_text("CREATE EXTENSION IF NOT EXISTS vector"))


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    username: Mapped[str] = mapped_column(String(64), unique=True)
    role: Mapped[str] = mapped_column(String(32))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class VaultEntry(Base):
    __tablename__ = "vault_entries"

    token: Mapped[str] = mapped_column(String(64), primary_key=True)
    data_class: Mapped[str] = mapped_column(String(32))
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class IdempotencyRecord(Base):
    __tablename__ = "idempotency_records"
    __table_args__ = (UniqueConstraint("scope", "key", name="uq_idempotency_scope_key"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    scope: Mapped[str] = mapped_column(String(80))
    key: Mapped[str] = mapped_column(String(64))  # keyed MAC of the caller's key, never clear
    request_mac: Mapped[str] = mapped_column(String(64))
    resource_id: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Claim(Base):
    __tablename__ = "claims"
    __table_args__ = (
        # One claim per incident (ADR-027): the same policy, registration and incident date
        # is the same incident. Intake answers a clash with the existing claim
        # (app/intake/forms.py), so two forms sent at once cannot both open one.
        UniqueConstraint("policy_number", "vehicle_reg", "incident_date", name="uq_claim_incident"),
        # The shared-phone check looks up other claims by the phone's token (ADR-145).
        Index("ix_claims_claimant_phone", "claimant_phone"),
    )

    claim_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    # Bumped as the first write of every change that can move money on the claim: on
    # SQLite it takes the database write lock, on PostgreSQL the row lock (app/claims.py).
    lock_version: Mapped[int] = mapped_column(Integer, default=0)
    policy_number: Mapped[str] = mapped_column(String(64))
    incident_date: Mapped[date] = mapped_column(Date)
    reported_date: Mapped[date] = mapped_column(Date)
    incident_type: Mapped[str] = mapped_column(String(32))
    # Text, not String(200): the form allows 200 characters, and each value replaced by a
    # token can grow the stored text past that.
    location: Mapped[str] = mapped_column(Text)
    description: Mapped[str] = mapped_column(Text)
    vehicle_reg: Mapped[str] = mapped_column(String(64))
    vin: Mapped[str] = mapped_column(String(64))
    estimate_paise: Mapped[int] = mapped_column(BigInteger)
    reserve_paise: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    status: Mapped[ClaimStatus] = mapped_column(_db_enum(ClaimStatus, "claim_status"))
    claimant_name: Mapped[str] = mapped_column(String(64))
    claimant_phone: Mapped[str] = mapped_column(String(64))
    claimant_email: Mapped[str] = mapped_column(String(64))
    claimant_address: Mapped[str] = mapped_column(String(64))
    claimant_licence: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    @property
    def estimate_amount(self) -> Decimal:
        return paise_to_rupees(self.estimate_paise)


class Payee(Base):
    """Bank details for a claim, versioned: a change adds a version and never edits its
    bank details. Version 1 comes from intake; a requested version moves through the
    change workflow (status, ADR-070), whose steps record who did them and when.

    `status` has no default: a row that no workflow step wrote (one inserted by hand) has
    none, is never in force and makes execution refuse (app/claims.py payee_state). At
    most one version per claim is open; the claim lock serialises the steps, and the
    partial unique index refuses a second open version even from a writer that skipped
    the lock."""

    __tablename__ = "payees"
    __table_args__ = (
        UniqueConstraint("claim_id", "version", name="uq_payee_claim_version"),
        Index(
            "uq_payee_one_open_change",
            "claim_id",
            unique=True,
            sqlite_where=sql_text("status IN ('pending_verification', 'pending_approval')"),
            postgresql_where=sql_text("status IN ('pending_verification', 'pending_approval')"),
        ),
        # The shared-account check looks up other claims by the account's token (ADR-145).
        Index("ix_payees_account_token", "account_token"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"))
    version: Mapped[int] = mapped_column(Integer)
    account_token: Mapped[str] = mapped_column(String(64))
    ifsc_token: Mapped[str] = mapped_column(String(64))
    holder_token: Mapped[str] = mapped_column(String(64))
    verification: Mapped[str] = mapped_column(String(32))
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    verified_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    verification_channel: Mapped[str | None] = mapped_column(String(32), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Who closed an open change without approving it (the API's declined_by/_at). Named
    # apart from the decline itself: no column carries a refusal word (red line 2's
    # schema test, tests/unit/test_m1_schema.py).
    closed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class ClaimParty(Base):
    """A claimant or garage user tied to a claim by staff (ADR-071). No link, no access:
    a party reaches only the claims it is linked to, through narrow read-only views."""

    __tablename__ = "claim_parties"
    __table_args__ = (UniqueConstraint("claim_id", "username", name="uq_claim_party"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"))
    username: Mapped[str] = mapped_column(String(64))
    relation: Mapped[str] = mapped_column(String(16))
    linked_by: Mapped[str] = mapped_column(String(64))
    linked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PaymentRequest(Base):
    __tablename__ = "payment_requests"

    payment_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"))
    amount_paise: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    reason: Mapped[str] = mapped_column(Text)
    policy_clause: Mapped[str] = mapped_column(String(50))
    status: Mapped[PaymentStatus] = mapped_column(_db_enum(PaymentStatus, "payment_status"))
    requested_by: Mapped[str] = mapped_column(String(64))
    required_role: Mapped[str] = mapped_column(String(32))
    hold_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    # ADR-063: the claim's reserve when the payout was proposed (null: none yet) and the
    # code given for going above it. Both are fixed at proposal and bound into approvals.
    reserve_paise: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    excess_reason_code: Mapped[ExcessReason | None] = mapped_column(
        _db_enum(ExcessReason, "excess_reason"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    @property
    def amount(self) -> Decimal:
        return paise_to_rupees(self.amount_paise)


class Approval(Base):
    """An approval is bound to the payment terms and payee it saw (terms_mac, a keyed MAC);
    a payee change voids it and execution re-checks the binding."""

    __tablename__ = "approvals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payment_id: Mapped[str] = mapped_column(ForeignKey("payment_requests.payment_id"))
    approver: Mapped[str] = mapped_column(String(64))
    approver_role: Mapped[str] = mapped_column(String(32))
    amount_paise: Mapped[int] = mapped_column(BigInteger)
    payee_version: Mapped[int] = mapped_column(Integer)
    terms_mac: Mapped[str] = mapped_column(String(64))
    valid: Mapped[bool] = mapped_column(Boolean, default=True)
    voided_reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class InvestigationCase(Base):
    __tablename__ = "investigation_cases"
    __table_args__ = (
        # Target of the fraud citation's composite key (app/fraud/models.py, ADR-051).
        UniqueConstraint("case_id", "claim_id", name="uq_investigation_case_claim"),
    )

    case_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"))
    status: Mapped[str] = mapped_column(String(16))
    reason_code: Mapped[str] = mapped_column(String(64))
    opened_by: Mapped[str] = mapped_column(String(64))
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LedgerEntry(Base):
    """The simulated payment rail: one row per executed payment (unique payment_id)."""

    __tablename__ = "payment_ledger"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    payment_id: Mapped[str] = mapped_column(ForeignKey("payment_requests.payment_id"), unique=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"))
    amount_paise: Mapped[int] = mapped_column(BigInteger)
    payee_token: Mapped[str] = mapped_column(String(64))
    payee_version: Mapped[int] = mapped_column(Integer)
    executed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    @property
    def amount(self) -> Decimal:
        return paise_to_rupees(self.amount_paise)


class AuditEvent(Base):
    """Append-only security and workflow log. Each row hashes the previous one and its own
    sequence number (id = 1, 2, 3 ... with no gaps)."""

    __tablename__ = "audit_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    ts: Mapped[str] = mapped_column(String(40))
    actor: Mapped[str] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(64))
    outcome: Mapped[str] = mapped_column(String(16))
    claim_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class AuditHead(Base):
    """The chain head: last sequence number and hash. Appends lock and advance it, which
    serialises them; verification compares the last event with it, so dropping the newest
    events is detected. It lives in the same database (docs/weaknesses.md)."""

    __tablename__ = "audit_head"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    seq: Mapped[int] = mapped_column(Integer)
    hash: Mapped[str] = mapped_column(String(64))


class TraceSpan(Base):
    """One finished span (ADR-115). Only what the tracer's allow-list let through: names,
    times, codes and ids, never content."""

    __tablename__ = "trace_spans"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    trace_id: Mapped[str] = mapped_column(String(32), index=True)
    span_id: Mapped[str] = mapped_column(String(16))
    parent_span_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    name: Mapped[str] = mapped_column(String(32))
    started_at: Mapped[str] = mapped_column(String(40))
    duration_ms: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(8))
    attributes: Mapped[dict[str, str | int | float | bool]] = mapped_column(JSON)


class TraceClaim(Base):
    """Which claims a trace touched, to join a claim's requests (ADR-115)."""

    __tablename__ = "trace_claims"

    claim_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    trace_id: Mapped[str] = mapped_column(String(32), primary_key=True)


# --- M1: documents, extraction, policy wording, coverage (PLAN.md 2.5, ADR-023 to ADR-026) ---
#
# Content rules (ADR-026): no column holds clear document text. Page text and fact values
# are tokenised (app/privacy); the original is kept encrypted and referenced only by an
# opaque storage_ref; the content fingerprint is a keyed MAC (Tokenizer.mac), never an
# unkeyed hash, because an unkeyed hash of personal data can be guessed.


class Document(Base):
    """One received document. Attached to a claim, or waiting for a person (needs_review,
    no claim) when intake could not tell which claim it belongs to (ADR-027). Two copies
    of the same content on one claim are refused (duplicate kind 2); the same content on
    another claim is allowed, so the same photo on a different incident stays two claims
    and raises a warning (document_warnings)."""

    __tablename__ = "documents"
    __table_args__ = (
        UniqueConstraint("claim_id", "content_fingerprint", name="uq_document_claim_fingerprint"),
        # Target of the composite foreign keys that keep citations inside one claim.
        UniqueConstraint("document_id", "claim_id", name="uq_document_id_claim"),
        Index("ix_documents_fingerprint", "content_fingerprint"),
        Index("ix_documents_claim", "claim_id"),
        CheckConstraint("page_count >= 1", name="ck_document_page_count"),
        CheckConstraint(
            "(source_format = 'scan') = (ocr_status <> 'not_required')",
            name="ck_document_ocr_only_for_scans",
        ),
        CheckConstraint(
            "(link = 'attached') = (claim_id IS NOT NULL)", name="ck_document_link_claim"
        ),
        CheckConstraint(
            "perceptual_hash IS NULL OR source_format = 'photo'",
            name="ck_document_phash_only_for_photos",
        ),
    )

    document_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    claim_id: Mapped[str | None] = mapped_column(ForeignKey("claims.claim_id"), nullable=True)
    link: Mapped[DocumentLink] = mapped_column(_db_enum(DocumentLink, "document_link"))
    kind: Mapped[DocumentKind] = mapped_column(_db_enum(DocumentKind, "document_kind"))
    source_format: Mapped[SourceFormat] = mapped_column(_db_enum(SourceFormat, "source_format"))
    content_fingerprint: Mapped[str] = mapped_column(String(64))  # keyed MAC, hex
    # 64-bit difference hash of a photo, hex (ADR-035). It cannot be turned back into the
    # picture; it only says whether two pictures look the same.
    perceptual_hash: Mapped[str | None] = mapped_column(String(16), nullable=True)
    page_count: Mapped[int] = mapped_column(Integer)
    ocr_status: Mapped[OcrStatus] = mapped_column(_db_enum(OcrStatus, "ocr_status"))
    storage_ref: Mapped[str] = mapped_column(String(128))  # opaque; never content or a name
    # The upload's file name, tokenised (people type plates and names into file names);
    # null when it could not be tokenised (fail closed) or none was given.
    filename_tokenised: Mapped[str | None] = mapped_column(Text, nullable=True)
    received_by: Mapped[str] = mapped_column(String(64), default="")
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DocumentOriginal(Base):
    """The original bytes of a document, encrypted with the document key (not the vault
    key), written in the same transaction as the document row (ADR-026, option A)."""

    __tablename__ = "document_originals"

    storage_ref: Mapped[str] = mapped_column(String(128), primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.document_id"), unique=True)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary)


class DocumentWarning(Base):
    """A finding intake raises about a document, such as a photo already seen on another
    claim. A code and the other claim's id only, never free text."""

    __tablename__ = "document_warnings"
    __table_args__ = (
        UniqueConstraint("document_id", "code", "other_claim_id", name="uq_document_warning"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    document_id: Mapped[str] = mapped_column(ForeignKey("documents.document_id"))
    code: Mapped[DocumentWarningCode] = mapped_column(
        _db_enum(DocumentWarningCode, "document_warning_code")
    )
    other_claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class DocumentPage(Base):
    """One page of a document (a photo, an email or a form is one page). Citations point
    at these rows, so a cited page must exist."""

    __tablename__ = "document_pages"
    __table_args__ = (
        CheckConstraint("page_no >= 1", name="ck_page_no"),
        CheckConstraint("ocr_status <> 'partial'", name="ck_page_not_partial"),
        CheckConstraint(
            "ocr_confidence IS NULL OR (ocr_confidence >= 0 AND ocr_confidence <= 1)",
            name="ck_page_ocr_confidence",
        ),
        CheckConstraint(
            "text_tokenised IS NULL OR ocr_status IN ('done', 'not_required')",
            name="ck_page_text_only_when_read",
        ),
    )

    document_id: Mapped[str] = mapped_column(ForeignKey("documents.document_id"), primary_key=True)
    page_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    ocr_status: Mapped[OcrStatus] = mapped_column(_db_enum(OcrStatus, "ocr_status"))
    ocr_confidence: Mapped[float | None] = mapped_column(Float, nullable=True)
    text_tokenised: Mapped[str | None] = mapped_column(Text, nullable=True)


class ExtractedFact(Base):
    """A fact read from one page of one document of the same claim, with its confidence.
    A low-confidence fact waits for a human (needs_review, review_status pending)."""

    __tablename__ = "extracted_facts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "claim_id"],
            ["documents.document_id", "documents.claim_id"],
            name="fk_fact_document_same_claim",
        ),
        ForeignKeyConstraint(
            ["document_id", "page_no"],
            ["document_pages.document_id", "document_pages.page_no"],
            name="fk_fact_page",
        ),
        Index("ix_facts_claim_field", "claim_id", "field_name"),
        CheckConstraint("confidence >= 0 AND confidence <= 1", name="ck_fact_confidence"),
        CheckConstraint(
            "needs_review = (review_status <> 'not_required')", name="ck_fact_review_flag"
        ),
        CheckConstraint(
            "(review_status = 'corrected') = (corrected_value_tokenised IS NOT NULL)",
            name="ck_fact_correction",
        ),
        CheckConstraint(
            "(model_version IS NULL) = (prompt_version IS NULL)", name="ck_fact_versions"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"))
    document_id: Mapped[str] = mapped_column(String(36))
    page_no: Mapped[int] = mapped_column(Integer)
    field_name: Mapped[str] = mapped_column(String(64))  # a code, e.g. incident_date
    value_tokenised: Mapped[str] = mapped_column(Text)
    confidence: Mapped[float] = mapped_column(Float)
    needs_review: Mapped[bool] = mapped_column(Boolean)
    review_status: Mapped[ReviewStatus] = mapped_column(_db_enum(ReviewStatus, "review_status"))
    corrected_value_tokenised: Mapped[str | None] = mapped_column(Text, nullable=True)
    reviewed_by: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Null for deterministic mapping (the JSON form); both set for an LLM extraction.
    model_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    prompt_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PolicyWording(Base):
    """A version of the policy wording, in force from effective_from (inclusive) until
    effective_to (exclusive; null while current). The version for a claim is the one in
    force on the incident date (ADR-025). The insurer's standard text: not personal data."""

    __tablename__ = "policy_wordings"
    __table_args__ = (
        UniqueConstraint("product_code", "version", name="uq_wording_product_version"),
        UniqueConstraint("product_code", "effective_from", name="uq_wording_product_from"),
        CheckConstraint(
            "effective_to IS NULL OR effective_to > effective_from", name="ck_wording_period"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    product_code: Mapped[str] = mapped_column(String(32))
    version: Mapped[str] = mapped_column(String(32))
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date, nullable=True)
    title: Mapped[str] = mapped_column(String(200))


class PolicyClause(Base):
    """A clause of one wording version (cover, add-on, exclusion, condition, definition).
    A new wording version adds clause rows; a clause row is never edited."""

    __tablename__ = "policy_clauses"
    __table_args__ = (
        UniqueConstraint("wording_id", "clause_code", name="uq_clause_wording_code"),
        UniqueConstraint("id", "wording_id", name="uq_clause_id_wording"),
        CheckConstraint("page_start >= 1 AND page_end >= page_start", name="ck_clause_pages"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    wording_id: Mapped[int] = mapped_column(ForeignKey("policy_wordings.id"))
    clause_code: Mapped[str] = mapped_column(String(50))  # e.g. OD-2.1 (POLICY_CLAUSE_PATTERN)
    kind: Mapped[ClauseKind] = mapped_column(_db_enum(ClauseKind, "clause_kind"))
    title: Mapped[str] = mapped_column(String(200))
    text: Mapped[str] = mapped_column(Text)
    page_start: Mapped[int] = mapped_column(Integer)
    page_end: Mapped[int] = mapped_column(Integer)


class CoverageAssessment(Base):
    """One coverage check run on a claim against one wording version, with the versions
    that produced it, so a bad release can be traced to the results it made."""

    __tablename__ = "coverage_assessments"
    __table_args__ = (
        UniqueConstraint("id", "claim_id", "wording_id", name="uq_assessment_claim_wording"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"))
    wording_id: Mapped[int] = mapped_column(ForeignKey("policy_wordings.id"))
    model_version: Mapped[str] = mapped_column(String(64))
    prompt_version: Mapped[str] = mapped_column(String(64))
    policy_index_version: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CoverageResult(Base):
    """One condition: met | not_met | unclear, with two citations (ADR-023). The clause
    citation must be a clause of the assessed wording version; the evidence citation must
    be an existing page of a document of the same claim. Without evidence the only allowed
    result is unclear (PLAN.md 2.5)."""

    __tablename__ = "coverage_results"
    __table_args__ = (
        ForeignKeyConstraint(
            ["assessment_id", "claim_id", "wording_id"],
            [
                "coverage_assessments.id",
                "coverage_assessments.claim_id",
                "coverage_assessments.wording_id",
            ],
            name="fk_result_assessment",
        ),
        ForeignKeyConstraint(
            ["clause_id", "wording_id"],
            ["policy_clauses.id", "policy_clauses.wording_id"],
            name="fk_result_clause_same_wording",
        ),
        ForeignKeyConstraint(
            ["evidence_document_id", "claim_id"],
            ["documents.document_id", "documents.claim_id"],
            name="fk_result_evidence_same_claim",
        ),
        ForeignKeyConstraint(
            ["evidence_document_id", "evidence_page"],
            ["document_pages.document_id", "document_pages.page_no"],
            name="fk_result_evidence_page",
        ),
        UniqueConstraint("assessment_id", "condition_code", name="uq_result_condition"),
        CheckConstraint(
            "(evidence_document_id IS NULL) = (evidence_page IS NULL)",
            name="ck_result_evidence_pair",
        ),
        CheckConstraint(
            "result = 'unclear' OR evidence_document_id IS NOT NULL",
            name="ck_result_needs_evidence",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    assessment_id: Mapped[str] = mapped_column(String(36))
    claim_id: Mapped[str] = mapped_column(String(32))
    wording_id: Mapped[int] = mapped_column(Integer)
    condition_code: Mapped[str] = mapped_column(String(64))
    condition: Mapped[str] = mapped_column(String(300))  # as written in the wording
    result: Mapped[CoverageOutcome] = mapped_column(_db_enum(CoverageOutcome, "coverage_outcome"))
    clause_id: Mapped[int] = mapped_column(Integer)
    evidence_document_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    evidence_page: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # The model's short reason, after the gateway's reply check; null when it said the
    # claim is rejected or the like (ADR-034), or gave none. Never a decision on the claim.
    rationale: Mapped[str | None] = mapped_column(Text, nullable=True)


class CoverageMissingDocument(Base):
    """A document whose absence left a condition unclear."""

    __tablename__ = "coverage_missing_documents"

    result_id: Mapped[int] = mapped_column(ForeignKey("coverage_results.id"), primary_key=True)
    document_kind: Mapped[DocumentKind] = mapped_column(
        _db_enum(DocumentKind, "document_kind"), primary_key=True
    )


class DocumentChunk(Base):
    """A piece of one page's tokenised text and its embedding (ADR-004, ADR-034). Only
    tokenised text is chunked, and it is embedded through the gateway's checks. The vector
    is pgvector `vector(384)` on PostgreSQL and packed float32 bytes on SQLite."""

    __tablename__ = "document_chunks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["document_id", "claim_id"],
            ["documents.document_id", "documents.claim_id"],
            name="fk_chunk_document_same_claim",
        ),
        ForeignKeyConstraint(
            ["document_id", "page_no"],
            ["document_pages.document_id", "document_pages.page_no"],
            name="fk_chunk_page",
        ),
        UniqueConstraint(
            "document_id", "page_no", "chunk_no", "model_version", name="uq_chunk_position"
        ),
        Index("ix_chunks_claim", "claim_id"),
        CheckConstraint("chunk_no >= 1", name="ck_chunk_no"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"))
    document_id: Mapped[str] = mapped_column(String(36))
    page_no: Mapped[int] = mapped_column(Integer)
    chunk_no: Mapped[int] = mapped_column(Integer)
    text_tokenised: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(Embedding(EMBEDDING_DIMENSIONS))
    model_version: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --- Recommendation and reserve (ADR-060 to ADR-062) ---


class PolicySchedule(Base):
    """A policy's schedule: its IDV, add-ons, period and wording version (ADR-061). One per
    policy, matched by the policy number's token; a new load replaces it in place (same
    schedule_id). Stands in for the policy administration system."""

    __tablename__ = "policy_schedules"
    __table_args__ = (
        CheckConstraint("idv_paise > 0", name="ck_schedule_idv_positive"),
        CheckConstraint("period_to >= period_from", name="ck_schedule_period"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    schedule_id: Mapped[str] = mapped_column(String(36), unique=True)
    policy_number: Mapped[str] = mapped_column(String(64), unique=True)  # a token
    product_code: Mapped[str] = mapped_column(String(32))
    wording_version: Mapped[str] = mapped_column(String(32))
    period_from: Mapped[date] = mapped_column(Date)
    period_to: Mapped[date] = mapped_column(Date)
    add_ons: Mapped[str] = mapped_column(Text)  # clause codes, sorted, comma separated
    idv_paise: Mapped[int] = mapped_column(BigInteger)
    vehicle_first_registered: Mapped[date | None] = mapped_column(Date, nullable=True)
    # The policyholder's registered mobile and bank account, as tokens only (ADR-154): the
    # recommendation compares them with the claimant's. Null when the schedule has none.
    holder_phone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    holder_account: Mapped[str | None] = mapped_column(String(64), nullable=True)
    loaded_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow
    )

    @property
    def add_on_codes(self) -> list[str]:
        return [code for code in self.add_ons.split(",") if code]


class PartMaterialSet(Base):
    """One loaded version of the parts catalogue (ADR-062). The latest (highest id) is used."""

    __tablename__ = "part_material_sets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[str] = mapped_column(String(64), unique=True)
    content_mac: Mapped[str] = mapped_column(String(64))
    loaded_by: Mapped[str] = mapped_column(String(64))
    loaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class PartMaterialEntry(Base):
    """The material of one repair item in one catalogue version. `item` is the normalised
    name (app.fraud.rules.item_key), matched with estimate lines as the market rates are."""

    __tablename__ = "part_materials"
    __table_args__ = (UniqueConstraint("set_id", "item", name="uq_part_material_item"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    set_id: Mapped[int] = mapped_column(ForeignKey("part_material_sets.id"))
    item: Mapped[str] = mapped_column(String(200))
    material: Mapped[PartMaterial] = mapped_column(_db_enum(PartMaterial, "part_material"))


class RecommendationRun(Base):
    """One computed recommendation with its reserve (ADR-060). Runs are kept; the latest
    (highest id) is the claim's. `result` is the response as returned: codes, ids and
    amounts only, never item names or other free text."""

    __tablename__ = "recommendations"
    __table_args__ = (
        Index("ix_recommendations_claim", "claim_id"),
        CheckConstraint(
            "(reserve_paise IS NULL) = (reserve_status IS NULL)", name="ck_recommendation_reserve"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    recommendation_id: Mapped[str] = mapped_column(String(36), unique=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"))
    recommendation: Mapped[Recommendation] = mapped_column(
        _db_enum(Recommendation, "recommendation")
    )
    rules_version: Mapped[str] = mapped_column(String(32))
    reserve_paise: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    reserve_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    result: Mapped[str] = mapped_column(Text)
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


# --- Evaluation only (ADR-024) ---


class EvalBase(DeclarativeBase):
    """Ground-truth labels live in their own metadata: the app never creates these tables,
    no business table can reference them, and no app module other than this one names
    them (tests/unit/test_m1_schema.py). Only the evaluation tooling creates and reads
    them, with EvalBase.metadata.create_all."""


class EvalClaimLabel(EvalBase):
    """The PDF's gt_fraud and gt_coverage, moved off the claims table. claim_id is a plain
    value, not a foreign key, in either direction."""

    __tablename__ = "eval_claim_labels"

    claim_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    gt_fraud: Mapped[bool] = mapped_column(Boolean)
    gt_coverage: Mapped[str | None] = mapped_column(String(32), nullable=True)
    fraud_scenario: Mapped[str | None] = mapped_column(String(32), nullable=True)
    label_source: Mapped[str] = mapped_column(String(32))  # source dataset or injected
