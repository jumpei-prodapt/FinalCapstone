"""Tables of the fraud checks (ADR-049, ADR-051). They share app.models.Base, so
create_all makes them with the rest; app/fraud/__init__.py imports this module so that
importing the package registers them.

Estimates arrive from garages and are untrusted text: the garage name and the item names
are stored tokenised (app/privacy), as every other free text, and each item also as a
keyed MAC of its normalised name, which is what the rates are matched by. Market rates are
the insurer's reference data; their item names and versions are refused if the
recognisers find anything in them. A signal holds a code and the claims it links to,
never free text, a score or a finding.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.domain import InvestigationReason, SignalDismissalReason
from app.models import Base, _db_enum, utcnow


class RepairRateSet(Base):
    """One loaded version of the market rates. The latest loaded set (highest id) is used."""

    __tablename__ = "repair_rate_sets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[str] = mapped_column(String(32), unique=True)
    content_mac: Mapped[str] = mapped_column(String(64))
    loaded_by: Mapped[str] = mapped_column(String(64))
    loaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class RepairRate(Base):
    """The market rate of one repair item in one rate set. `item` is the normalised name."""

    __tablename__ = "repair_rates"
    __table_args__ = (
        UniqueConstraint("rate_set_id", "item", name="uq_repair_rate_item"),
        CheckConstraint("amount_paise > 0", name="ck_repair_rate_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    rate_set_id: Mapped[int] = mapped_column(ForeignKey("repair_rate_sets.id"))
    item: Mapped[str] = mapped_column(String(200))
    amount_paise: Mapped[int] = mapped_column(BigInteger)


class Estimate(Base):
    """A garage's itemised estimate for a claim. A claim may get several (a resubmitted
    form brings its estimate again); the checks use the latest (highest id)."""

    __tablename__ = "repair_estimates"
    __table_args__ = (
        Index("ix_estimates_claim", "claim_id"),
        Index("ix_estimates_garage", "garage_id"),
        CheckConstraint("total_paise > 0", name="ck_estimate_total_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    estimate_id: Mapped[str] = mapped_column(String(36), unique=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"))
    garage_id: Mapped[str] = mapped_column(String(16))  # a code (GARAGE_ID_PATTERN)
    garage_name_tokenised: Mapped[str] = mapped_column(Text)
    currency: Mapped[str] = mapped_column(String(3), default="INR")
    total_paise: Mapped[int] = mapped_column(BigInteger)
    received_by: Mapped[str] = mapped_column(String(64))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class EstimateItem(Base):
    __tablename__ = "repair_estimate_items"
    __table_args__ = (
        UniqueConstraint("estimate_id", "item_mac", name="uq_estimate_item_once"),
        CheckConstraint("amount_paise > 0", name="ck_estimate_item_positive"),
    )

    estimate_id: Mapped[int] = mapped_column(ForeignKey("repair_estimates.id"), primary_key=True)
    line_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_tokenised: Mapped[str] = mapped_column(Text)
    # Keyed MAC of the normalised item name (rules.item_key): matched with the rates
    # without keeping or comparing the clear name (ADR-051).
    item_mac: Mapped[str] = mapped_column(String(64))
    amount_paise: Mapped[int] = mapped_column(BigInteger)


class FraudCheck(Base):
    """One run of the checks on a claim, with the inputs it judged. Runs are kept; the
    latest (highest id; runs on one claim are serialised) is the claim's result."""

    __tablename__ = "fraud_checks"
    __table_args__ = (
        Index("ix_fraud_checks_claim", "claim_id"),
        UniqueConstraint("check_id", "claim_id", name="uq_fraud_check_claim"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    check_id: Mapped[str] = mapped_column(String(36), unique=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"))
    rate_set_id: Mapped[int | None] = mapped_column(
        ForeignKey("repair_rate_sets.id"), nullable=True
    )
    estimate_id: Mapped[int | None] = mapped_column(
        ForeignKey("repair_estimates.id"), nullable=True
    )
    run_by: Mapped[str] = mapped_column(String(64))
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    # The audit row number read before the inputs (ADR-066): an input with a higher number
    # arrived after this run read the claim. Null for runs stored before it was kept.
    read_seq: Mapped[int | None] = mapped_column(Integer, nullable=True)


class FraudSignal(Base):
    """A candidate for investigation: a code (an InvestigationReason value) on one claim."""

    __tablename__ = "fraud_signals"
    __table_args__ = (
        # Target of the citation's composite key: a case cites a signal of its own claim.
        UniqueConstraint("signal_id", "claim_id", name="uq_fraud_signal_claim"),
        UniqueConstraint("check_id", "code", name="uq_fraud_signal_check_code"),
        UniqueConstraint("check_id", "position", name="uq_fraud_signal_check_position"),
        ForeignKeyConstraint(
            ["check_id", "claim_id"],
            ["fraud_checks.check_id", "fraud_checks.claim_id"],
            name="fk_fraud_signal_check_same_claim",
        ),
    )

    signal_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    check_id: Mapped[str] = mapped_column(String(36))
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"))
    code: Mapped[InvestigationReason] = mapped_column(
        _db_enum(InvestigationReason, "investigation_reason")
    )
    position: Mapped[int] = mapped_column(Integer)


class FraudSignalLink(Base):
    """A claim a signal connects to (the claim that had the photo first, say)."""

    __tablename__ = "fraud_signal_links"

    signal_id: Mapped[str] = mapped_column(ForeignKey("fraud_signals.signal_id"), primary_key=True)
    linked_claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"), primary_key=True)


class InvestigationCitation(Base):
    """The signal an investigation case was opened from. Both composite keys hold the case
    and the signal on the same claim, and a signal is cited by one case at most (the
    service checks both first and answers 404 or 409)."""

    __tablename__ = "investigation_signal_citations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["signal_id", "claim_id"],
            ["fraud_signals.signal_id", "fraud_signals.claim_id"],
            name="fk_citation_signal_same_claim",
        ),
        ForeignKeyConstraint(
            ["case_id", "claim_id"],
            ["investigation_cases.case_id", "investigation_cases.claim_id"],
            name="fk_citation_case_same_claim",
        ),
    )

    case_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"))
    signal_id: Mapped[str] = mapped_column(String(36), unique=True)


# One database type for both tables, so PostgreSQL creates it once.
_DISMISSAL_REASON = _db_enum(SignalDismissalReason, "signal_dismissal_reason")


class FraudSignalDismissal(Base):
    """An investigator's dismissal of a signal (ADR-155), or the dismissal a case closed as
    cleared writes for the signal it cites (case_id set). It also covers later copies of
    the signal: same code, no new linked claim, no new input of the kind the rule reads
    (app/fraud/lifecycle.py). A code, never text."""

    __tablename__ = "fraud_signal_dismissals"
    __table_args__ = (
        Index("ix_fraud_signal_dismissals_claim", "claim_id"),
        ForeignKeyConstraint(
            ["signal_id", "claim_id"],
            ["fraud_signals.signal_id", "fraud_signals.claim_id"],
            name="fk_dismissal_signal_same_claim",
        ),
    )

    signal_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"))
    reason_code: Mapped[SignalDismissalReason] = mapped_column(_DISMISSAL_REASON)
    dismissed_by: Mapped[str] = mapped_column(String(64))
    dismissed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    case_id: Mapped[str | None] = mapped_column(String(36), nullable=True)


class InvestigationClosure(Base):
    """A case closed as cleared (ADR-155): who closed it, when and why. A case that finds
    fraud stays open, so its payouts stay held; the next step is a person's (red line 2)."""

    __tablename__ = "investigation_closures"
    __table_args__ = (
        ForeignKeyConstraint(
            ["case_id", "claim_id"],
            ["investigation_cases.case_id", "investigation_cases.claim_id"],
            name="fk_closure_case_same_claim",
        ),
    )

    case_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    claim_id: Mapped[str] = mapped_column(ForeignKey("claims.claim_id"))
    reason_code: Mapped[SignalDismissalReason] = mapped_column(_DISMISSAL_REASON)
    closed_by: Mapped[str] = mapped_column(String(64))
    closed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
