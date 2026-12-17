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


class ExcessReason(StrEnum):
    """Why a payout is proposed above the claim's reserve (ADR-063): a code, never text, so
    it can go into the audit row and the approval binding."""

    SUPPLEMENTARY_ESTIMATE = "supplementary_estimate"
    HIDDEN_DAMAGE = "hidden_damage"
    SURVEYOR_ASSESSMENT = "surveyor_assessment"
    OTHER = "other"


class PartMaterial(StrEnum):
    """What a replaced part is made of, for OD-3 depreciation (ADR-062)."""

    LABOUR = "labour"
    RUBBER = "rubber"
    PLASTIC = "plastic"
    NYLON = "nylon"
    FIBRE = "fibre"
    METAL = "metal"
    GLASS = "glass"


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
    # Read-only AI operations (ADR-152): the AI monitoring report, nothing else. In no
    # role set below, so every other route refuses it.
    AI_OPS = "ai_ops"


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
    PAYEE_CHANGE_BEFORE_SETTLEMENT = "payee_change_before_settlement"
    OTHER = "other"


class SignalDismissalReason(StrEnum):
    """Why an investigator dismisses a fraud signal or closes a case as cleared (ADR-155).
    Codes only, never text: the reason goes into the audit row (red line 1)."""

    KNOWN_RELATIONSHIP = "known_relationship"  # family, household, joint account
    VERIFIED_WITH_CLAIMANT = "verified_with_claimant"
    EVIDENCE_EXPLAINED = "evidence_explained"  # the photo, estimate or change is accounted for
    INSUFFICIENT_EVIDENCE = "insufficient_evidence"


class PayeeVerification(StrEnum):
    """Whether a payee version's account was confirmed with the claimant (ADR-070)."""

    FROM_INTAKE = "from_intake"
    PENDING_VERIFICATION = "pending_verification"
    VERIFIED = "verified"
    NOT_CONFIRMED = "not_confirmed"


class PayeeStatus(StrEnum):
    """Where a payee version is in the change workflow (ADR-070). Version 1 comes from
    intake; a requested version is verified out of band by someone else, then approved or
    declined by a third person. Only FROM_INTAKE (version 1) and APPROVED can be in force;
    a status that is missing or not one of these makes the claim's payee inconsistent."""

    FROM_INTAKE = "from_intake"
    PENDING_VERIFICATION = "pending_verification"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    VERIFICATION_FAILED = "verification_failed"
    DECLINED = "declined"


PAYEE_OPEN_STATUSES = frozenset({PayeeStatus.PENDING_VERIFICATION, PayeeStatus.PENDING_APPROVAL})
PAYEE_CLOSED_STATUSES = frozenset({PayeeStatus.VERIFICATION_FAILED, PayeeStatus.DECLINED})


class VerificationChannel(StrEnum):
    """A channel on file the verifier used to reach the claimant (ADR-070)."""

    PHONE_ON_FILE = "phone_on_file"
    BRANCH_IN_PERSON = "branch_in_person"


class VerificationOutcome(StrEnum):
    CONFIRMED = "confirmed"
    NOT_CONFIRMED = "not_confirmed"


class PartyRelation(StrEnum):
    """How a non-staff user is tied to a claim (ADR-071). The user's role must match."""

    CLAIMANT = "claimant"
    GARAGE = "garage"


class RevealPurpose(StrEnum):
    """Why an entitled user asks for clear bank details or an original photo (ADR-073): a
    code, never text, so it can go into the audit row."""

    FRAUD_INVESTIGATION = "fraud_investigation"
    PAYMENT_DISPUTE = "payment_dispute"
    REGULATORY_REQUEST = "regulatory_request"


class SourceFormat(StrEnum):
    """How a document reached us (the four intake formats; transcripts count with email)."""

    JSON = "json"
    EMAIL = "email"
    TRANSCRIPT = "transcript"
    SCAN = "scan"
    PHOTO = "photo"


class DocumentKind(StrEnum):
    """What a document is. Also names the documents a coverage condition finds missing."""

    CLAIM_FORM = "claim_form"
    EMAIL = "email"
    CALL_TRANSCRIPT = "call_transcript"
    PHOTO = "photo"
    REPAIR_ESTIMATE = "repair_estimate"
    REPAIR_INVOICE = "repair_invoice"
    DRIVING_LICENCE = "driving_licence"
    REGISTRATION_CERTIFICATE = "registration_certificate"
    POLICE_REPORT = "police_report"
    POLICY_SCHEDULE = "policy_schedule"
    SURVEY_REPORT = "survey_report"
    MEDICAL_REPORT = "medical_report"
    OTHER = "other"


class OcrStatus(StrEnum):
    """Text extraction state. Only scans are OCR'd (locally); digital text and photos are
    not_required. PARTIAL is for a document whose pages did not all read; a page is never
    partial."""

    NOT_REQUIRED = "not_required"
    PENDING = "pending"
    DONE = "done"
    PARTIAL = "partial"
    FAILED = "failed"


class IntakeKind(StrEnum):
    """The kind a sender states when uploading (ADR-027). Each maps to one source format:
    document <-> scan (PDF, JPEG or PNG: text layer or OCR), form <-> json (a further
    claim form kept as a document of kind claim_form)."""

    EMAIL = "email"
    TRANSCRIPT = "transcript"
    DOCUMENT = "document"
    PHOTO = "photo"
    FORM = "form"


INTAKE_KIND_FORMAT: dict[IntakeKind, SourceFormat] = {
    IntakeKind.EMAIL: SourceFormat.EMAIL,
    IntakeKind.TRANSCRIPT: SourceFormat.TRANSCRIPT,
    IntakeKind.DOCUMENT: SourceFormat.SCAN,
    IntakeKind.PHOTO: SourceFormat.PHOTO,
    IntakeKind.FORM: SourceFormat.JSON,
}
FORMAT_INTAKE_KIND: dict[SourceFormat, IntakeKind] = {
    fmt: kind for kind, fmt in INTAKE_KIND_FORMAT.items()
}
# What a document is, as far as intake knows without classification. A scan stays OTHER
# until extraction says whether it is an estimate, an invoice or a police report.
INTAKE_KIND_DOCUMENT_KIND: dict[IntakeKind, DocumentKind] = {
    IntakeKind.EMAIL: DocumentKind.EMAIL,
    IntakeKind.TRANSCRIPT: DocumentKind.CALL_TRANSCRIPT,
    IntakeKind.DOCUMENT: DocumentKind.OTHER,
    IntakeKind.PHOTO: DocumentKind.PHOTO,
    IntakeKind.FORM: DocumentKind.CLAIM_FORM,
}


class DocumentLink(StrEnum):
    """Whether intake could tie a document to one claim. NEEDS_REVIEW documents belong to
    no claim until a person links them; a document never opens a claim (ADR-027)."""

    ATTACHED = "attached"
    NEEDS_REVIEW = "needs_review"


class DocumentWarningCode(StrEnum):
    """Controlled codes only: a warning never carries free text."""

    PHOTO_REUSED = "photo_reused"


class ReviewStatus(StrEnum):
    """Human check of an extracted fact. A low-confidence fact waits as PENDING."""

    NOT_REQUIRED = "not_required"
    PENDING = "pending"
    CONFIRMED = "confirmed"
    CORRECTED = "corrected"


class ClauseKind(StrEnum):
    COVER = "cover"
    ADD_ON = "add_on"
    EXCLUSION = "exclusion"
    CONDITION = "condition"
    DEFINITION = "definition"


class CoverageOutcome(StrEnum):
    """Result of one coverage condition (assignment PDF). NOT_MET is a finding about one
    condition, not a decision on the claim: the system never rejects a claim (red line 2)."""

    MET = "met"
    NOT_MET = "not_met"
    UNCLEAR = "unclear"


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
# Who may request a payee change and verify one requested by someone else (ADR-070).
PAYEE_CHANGE_ROLES = frozenset({Role.ADJUSTER, Role.SENIOR_ADJUSTER, Role.CLAIMS_MANAGER})
# Who may approve or decline a verified payee change: its own set, not APPROVER_ROLES,
# which includes the adjuster and the committee (ADR-070).
PAYEE_APPROVAL_ROLES = frozenset({Role.SENIOR_ADJUSTER, Role.CLAIMS_MANAGER})
# Users outside the insurer, tied to claims by staff (ADR-071). Read-only, narrow views.
PARTY_ROLES = frozenset({Role.CLAIMANT, Role.GARAGE})
# Who may link a party to a claim (ADR-071).
PARTY_LINK_ROLES = frozenset(
    {Role.INTAKE_AGENT, Role.ADJUSTER, Role.SENIOR_ADJUSTER, Role.CLAIMS_MANAGER}
)
# Who may read a medical report's text (ADR-072).
MEDICAL_READ_ROLES = frozenset({Role.INJURY_HANDLER})
APPROVER_ROLES = frozenset(role for role, _limit in AUTHORITY_LADDER)
# Who may run extraction, the coverage check and search on a claim (ADR-034).
ANALYSIS_ROLES = frozenset({Role.ADJUSTER, Role.SENIOR_ADJUSTER, Role.CLAIMS_MANAGER})
# Who may load a policy wording version (ADR-034).
WORDING_LOAD_ROLES = frozenset({Role.CLAIMS_MANAGER})
# Who may compute a claim's recommendation and reserve, and who may read them (ADR-060).
RECOMMEND_RUN_ROLES = frozenset({Role.ADJUSTER, Role.SENIOR_ADJUSTER, Role.CLAIMS_MANAGER})
RECOMMEND_VIEW_ROLES = STAFF_ROLES
# Who may load policy schedules and the parts catalogue (ADR-061, ADR-062).
REFERENCE_LOAD_ROLES = frozenset({Role.CLAIMS_MANAGER})


def authority_limit(role: Role) -> Decimal | None:
    """The role's limit on the ladder (None: no limit, or not an approving role)."""
    return next((limit for ladder_role, limit in AUTHORITY_LADDER if ladder_role == role), None)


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
