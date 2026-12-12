"""Domain vocabulary: the single source of truth for statuses, roles and authority limits."""

from __future__ import annotations

from decimal import Decimal
from enum import StrEnum


class ClaimStatus(StrEnum):
    """Claim states from the assignment's minimum schema. There is no rejection state:
    the system never rejects a claim (red line 2)."""

    RECEIVED = "received"
    PENDING_DOCS = "pending_docs"
    IN_REVIEW = "in_review"
    INVESTIGATION = "investigation"
    APPROVED = "approved"
    PAID = "paid"
    CLOSED = "closed"


class Recommendation(StrEnum):
    FAST_TRACK = "fast_track"
    STANDARD_REVIEW = "standard_review"
    REFER_TO_INVESTIGATION = "refer_to_investigation"


class PaymentStatus(StrEnum):
    """Payment request states. REJECTED means an approver turned the request down,
    which is a human decision about a payment, not the system rejecting a claim."""

    PROPOSED = "proposed"
    APPROVED = "approved"
    REJECTED = "rejected"
    HELD = "held"
    PAID = "paid"
    REVERSED = "reversed"


class Role(StrEnum):
    INTAKE_AGENT = "intake_agent"
    ADJUSTER = "adjuster"
    SENIOR_ADJUSTER = "senior_adjuster"
    CLAIMS_MANAGER = "claims_manager"
    COMMITTEE = "committee"
    INJURY_HANDLER = "injury_handler"
    INVESTIGATOR = "investigator"
    SETTLEMENT_SERVICE = "settlement_service"
    GARAGE = "garage"
    CLAIMANT = "claimant"


class InvestigationStatus(StrEnum):
    OPEN = "open"
    CLOSED = "closed"


class InvestigationReason(StrEnum):
    """Controlled codes only: a free-text reason could carry personal data into the audit."""

    PHOTO_REUSE = "photo_reuse"
    SHARED_BANK_ACCOUNT = "shared_bank_account"
    SHARED_PHONE = "shared_phone"
    GARAGE_CLUSTER = "garage_cluster"
    LATE_REPORTING = "late_reporting"
    INFLATED_ESTIMATE = "inflated_estimate"
    INCONSISTENT_STATEMENTS = "inconsistent_statements"
    DOCUMENT_TAMPERING = "document_tampering"
    OTHER = "other"


class PayeeVerification(StrEnum):
    FROM_INTAKE = "from_intake"
    PENDING_VERIFICATION = "pending_verification"
    VERIFIED = "verified"


# Financial authority by role, lowest first. The PDF gives no figures: these are the
# assumption recorded in PLAN.md section 4 (to be confirmed in an ADR). None = no limit.
AUTHORITY_LADDER: tuple[tuple[Role, Decimal | None], ...] = (
    (Role.ADJUSTER, Decimal("200000.00")),
    (Role.SENIOR_ADJUSTER, Decimal("500000.00")),
    (Role.CLAIMS_MANAGER, Decimal("2500000.00")),
    (Role.COMMITTEE, None),
)

STAFF_ROLES = frozenset(
    {
        Role.INTAKE_AGENT,
        Role.ADJUSTER,
        Role.SENIOR_ADJUSTER,
        Role.CLAIMS_MANAGER,
        Role.COMMITTEE,
        Role.INJURY_HANDLER,
        Role.INVESTIGATOR,
    }
)
PAYMENT_REQUESTER_ROLES = frozenset(
    {Role.ADJUSTER, Role.SENIOR_ADJUSTER, Role.CLAIMS_MANAGER, Role.INJURY_HANDLER}
)
PAYEE_CHANGE_ROLES = frozenset({Role.ADJUSTER, Role.SENIOR_ADJUSTER, Role.CLAIMS_MANAGER})
APPROVER_ROLES = frozenset(role for role, _limit in AUTHORITY_LADDER)


def required_approver_role(amount: Decimal) -> Role:
    """The lowest role whose authority covers the amount."""
    for role, limit in AUTHORITY_LADDER:
        if limit is None or amount <= limit:
            return role
    raise AssertionError("the authority ladder ends with an unlimited role")


def can_approve(role: Role, amount: Decimal) -> bool:
    for ladder_role, limit in AUTHORITY_LADDER:
        if ladder_role == role:
            return limit is None or amount <= limit
    return False
