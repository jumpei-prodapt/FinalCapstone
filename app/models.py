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
    BigInteger,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.domain import ClaimStatus, PaymentStatus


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

    claim_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    # Bumped as the first write of every change that can move money on the claim: on
    # SQLite it takes the database write lock, on PostgreSQL the row lock (app/claims.py).
    lock_version: Mapped[int] = mapped_column(Integer, default=0)
    policy_number: Mapped[str] = mapped_column(String(64))
    incident_date: Mapped[date] = mapped_column(Date)
    reported_date: Mapped[date] = mapped_column(Date)
    incident_type: Mapped[str] = mapped_column(String(32))
    location: Mapped[str] = mapped_column(String(200))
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
    """Bank details for a claim, versioned: a change adds a version, never edits one."""

    __tablename__ = "payees"
    __table_args__ = (UniqueConstraint("claim_id", "version", name="uq_payee_claim_version"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"))
    version: Mapped[int] = mapped_column(Integer)
    account_token: Mapped[str] = mapped_column(String(64))
    ifsc_token: Mapped[str] = mapped_column(String(64))
    holder_token: Mapped[str] = mapped_column(String(64))
    verification: Mapped[str] = mapped_column(String(32))
    created_by: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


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
