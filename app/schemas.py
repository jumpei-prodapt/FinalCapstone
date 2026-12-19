"""API contracts (Pydantic). Inputs reject unknown fields; outputs carry tokens, not values."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    ValidationInfo,
    field_validator,
    model_validator,
)

from app.domain import (
    ClauseKind,
    ExcessReason,
    InvestigationReason,
    PartyRelation,
    RevealPurpose,
    VerificationChannel,
    VerificationOutcome,
)
from app.privacy.tokens import normalise

CLAIM_ID_PATTERN = r"^CL-\d{5,8}$"
PAYMENT_ID_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
DOCUMENT_ID_PATTERN = PAYMENT_ID_PATTERN  # a UUID4, as payment ids
SIGNAL_ID_PATTERN = PAYMENT_ID_PATTERN  # a fraud signal id is a UUID4 too (ADR-049)
# Clause references of our policy wording, e.g. OD-2.1 or TP-3: a code, never free text.
POLICY_CLAUSE_PATTERN = r"^[A-Z]{2,6}-\d{1,3}(\.\d{1,3}){0,3}$"


def _two_places(value: Decimal) -> Decimal:
    """One representation per amount (180000 and 180000.00 are the same request)."""
    return value.quantize(Decimal("0.01"))


Money = Annotated[
    Decimal, Field(gt=0, max_digits=14, decimal_places=2), AfterValidator(_two_places)
]


class IncidentType(StrEnum):
    COLLISION = "collision"
    THEFT = "theft"
    FLOOD = "flood"
    FIRE = "fire"
    VANDALISM = "vandalism"
    OTHER = "other"


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class ClaimantIn(_Input):
    name: str = Field(min_length=1, max_length=120)
    phone: str = Field(min_length=7, max_length=20)
    email: str = Field(min_length=3, max_length=120)
    address: str = Field(min_length=1, max_length=300)
    licence_number: str = Field(min_length=4, max_length=30)


class PayeeIn(_Input):
    account_holder: str = Field(min_length=1, max_length=120)
    account_number: str = Field(pattern=r"^[0-9 ]{9,22}$")

    @field_validator("account_number")
    @classmethod
    def _enough_digits(cls, value: str) -> str:
        # Spaces count for the pattern; the account itself needs at least nine digits,
        # or its last four could never be read back in the payee check (ADR-070).
        if sum(ch.isdigit() for ch in value) < 9:
            raise ValueError("an account number has at least nine digits")
        return value

    ifsc: str = Field(pattern=r"^[A-Za-z]{4}0[A-Za-z0-9]{6}$")


_IDENTIFIER_CLASS = {"policy_number": "policy.number", "vehicle_reg": "vehicle.plate"}


class ClaimForm(_Input):
    """Web claim form (JSON intake). The other formats map into this model in slice 1."""

    claim_id: str = Field(pattern=CLAIM_ID_PATTERN)
    policy_number: str = Field(min_length=4, max_length=40)
    incident_date: date
    reported_date: date
    incident_type: IncidentType
    location: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=1, max_length=5000)
    vehicle_reg: str = Field(min_length=4, max_length=20)
    vin: str = Field(min_length=11, max_length=17)
    estimate_amount: Money
    claimant: ClaimantIn
    payee: PayeeIn

    @field_validator("policy_number", "vehicle_reg")
    @classmethod
    def _identifies(cls, value: str, info: ValidationInfo) -> str:
        """Tokens compare these without punctuation (app/privacy/tokens.normalise), and
        intake treats the same policy, plate and date as one incident: a value with too
        few letters and digits would make unrelated claims look the same (review F13).
        Counted after that normalisation, which keeps only ASCII letters and digits; other
        letters and digits are refused rather than silently dropped (review R04)."""
        if any(ch.isalnum() and not ch.isascii() for ch in value):
            # Normalisation drops them, so two values differing only there would match.
            raise ValueError("only ASCII letters and digits identify")
        if len(normalise(_IDENTIFIER_CLASS[info.field_name or ""], value)) < 4:
            raise ValueError("at least 4 ASCII letters or digits required")
        return value

    @model_validator(mode="after")
    def _dates_in_order(self) -> ClaimForm:
        if self.reported_date < self.incident_date:
            raise ValueError("reported_date is before incident_date")
        return self


class PaymentProposalIn(_Input):
    amount: Money
    reason: str = Field(min_length=1, max_length=1000)
    policy_clause: str = Field(pattern=POLICY_CLAUSE_PATTERN)
    # Required when the amount is above the claim's reserve (ADR-063); a code from a fixed
    # list, so an unknown value is refused (422) without being echoed.
    excess_reason_code: ExcessReason | None = None


class ApprovalIn(_Input):
    note: str = Field(default="", max_length=500)


class InvestigationIn(_Input):
    reason_code: InvestigationReason
    # The fraud signal the case is opened from, if any: a signal of the same claim (ADR-049).
    signal_id: str | None = Field(default=None, pattern=SIGNAL_ID_PATTERN)


class WordingClauseIn(_Input):
    """One clause of a policy wording, as the data generator writes it."""

    clause_code: str = Field(pattern=POLICY_CLAUSE_PATTERN)
    kind: ClauseKind
    title: str = Field(min_length=1, max_length=200)
    text: str = Field(min_length=1, max_length=20_000)
    page_start: int = Field(ge=1, le=10_000)
    page_end: int = Field(ge=1, le=10_000)

    @model_validator(mode="after")
    def _pages_in_order(self) -> WordingClauseIn:
        if self.page_end < self.page_start:
            raise ValueError("page_end is before page_start")
        return self


class WordingIn(_Input):
    """POST /policy-wordings (ADR-034): the insurer's standard text, not personal data."""

    product_code: str = Field(pattern=r"^[A-Z][A-Z0-9\-]{1,31}$")
    version: str = Field(pattern=r"^[0-9A-Za-z][0-9A-Za-z.\-]{0,31}$")
    title: str = Field(min_length=1, max_length=200)
    effective_from: date
    effective_to: date | None = None
    pages: int = Field(ge=1, le=10_000)
    clauses: list[WordingClauseIn] = Field(min_length=1, max_length=500)

    @model_validator(mode="after")
    def _consistent(self) -> WordingIn:
        if self.effective_to is not None and self.effective_to <= self.effective_from:
            raise ValueError("effective_to is not after effective_from")
        codes = [clause.clause_code for clause in self.clauses]
        if len(codes) != len(set(codes)):
            raise ValueError("a clause code appears twice")
        if any(clause.page_end > self.pages for clause in self.clauses):
            raise ValueError("a clause ends after the last page")
        return self


class SearchIn(_Input):
    query: str = Field(min_length=1, max_length=1000)


# --- payee changes, parties and reveals (ADR-070 to ADR-073) ---

USERNAME_PATTERN = r"^[A-Za-z0-9_.\-]{1,64}$"


class VerificationIn(_Input):
    """The out-of-band check of a requested payee version (ADR-070). The last four digits
    are the ones the claimant read back: exactly four ASCII digits, nothing stripped;
    compared, never stored or echoed."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=False)

    channel: VerificationChannel
    outcome: VerificationOutcome
    account_last4: str | None = Field(default=None, pattern=r"^[0-9]{4}$", validate_default=True)

    @field_validator("account_last4")
    @classmethod
    def _digits_when_confirmed(cls, value: str | None, info: ValidationInfo) -> str | None:
        # A field error, so a 422 points at account_last4 (without its value).
        if value is None and info.data.get("outcome") is VerificationOutcome.CONFIRMED:
            raise ValueError("account_last4 is required when confirmed")
        return value


class PayeeDecisionIn(_Input):
    """The body of approving or declining a payee change: empty, and nothing else."""


class RevealIn(_Input):
    """Why clear bank details or an original photo are asked for (ADR-073)."""

    purpose: RevealPurpose


class PartyLinkIn(_Input):
    username: str = Field(pattern=USERNAME_PATTERN)
    relation: PartyRelation


INPUT_MODELS: tuple[type[BaseModel], ...] = (
    ClaimForm,
    ClaimantIn,
    PayeeIn,
    PaymentProposalIn,
    ApprovalIn,
    InvestigationIn,
    WordingIn,
    WordingClauseIn,
    SearchIn,
    VerificationIn,
    PayeeDecisionIn,
    RevealIn,
    PartyLinkIn,
)


def input_field_names() -> frozenset[str]:
    """Every field name an input model declares, for echo-free validation errors."""
    return frozenset(name for model in INPUT_MODELS for name in model.model_fields)


class IntakeOut(BaseModel):
    claim_id: str
    status: str
    created: bool


class ClaimantOut(BaseModel):
    name: str
    phone: str
    email: str
    address: str
    licence_number: str


class PayeeOut(BaseModel):
    version: int
    account_token: str
    ifsc_token: str
    holder_token: str
    verification: str


class ClaimOut(BaseModel):
    claim_id: str
    status: str
    policy_number: str
    incident_date: date
    reported_date: date
    incident_type: str
    location: str
    description: str
    vehicle_reg: str
    vin: str
    estimate_amount: str
    reserve: str | None
    claimant: ClaimantOut
    payee: PayeeOut
    # Shown to the adjuster, never a fraud signal (ADR-123 option 4): days from the incident
    # to the report, and from the start of the policy period that holds the incident date
    # to the incident (None when no such schedule is loaded).
    days_to_report: int
    policy_age_days: int | None
    can_view_fraud_signals: bool = False
    # The model stages whose latest run was answered from the real model's recorded reply,
    # read from the audit trail (app/recorded_replies.py, ADR-179); empty on a live run.
    recorded_stages: list[str] = []


class ApprovalOut(BaseModel):
    approver: str
    approver_role: str
    payee_version: int
    valid: bool
    voided_reason: str | None


class PaymentOut(BaseModel):
    payment_id: str
    claim_id: str
    amount: str
    currency: str
    status: str
    required_approver_role: str
    requested_by: str
    policy_clause: str
    exceeds_estimate_by: str
    # ADR-063: the reserve fixed on the payment when proposed and how far the amount is
    # above it (both null when the claim had no reserve then), and the code if one was given.
    reserve: str | None
    exceeds_reserve_by: str | None
    excess_reason_code: str | None
    hold_reason: str | None
    approvals: list[ApprovalOut]
    executed: bool


class ExecutionOut(BaseModel):
    payment_id: str
    status: str
    reason: str | None = None


class PayeeChangeOut(BaseModel):
    claim_id: str
    payee_version: int
    account_token: str
    verification: str
    status: str
    approvals_voided: int


class VerificationOut(BaseModel):
    """contact_token: the phone recorded at intake, the channel on file (ADR-070)."""

    claim_id: str
    payee_version: int
    status: str
    verified_by: str
    verification_channel: str
    contact_token: str


class PayeeApprovalOut(BaseModel):
    claim_id: str
    payee_version: int
    status: str
    verification: str
    approvals_voided: int


class PayeeDeclineOut(BaseModel):
    claim_id: str
    payee_version: int
    status: str


class PayeeHistoryOut(BaseModel):
    """One payee version and who did each step; tokens only."""

    payee_version: int
    status: str | None
    account_token: str
    requested_by: str
    requested_at: datetime
    verified_by: str | None
    verification_channel: str | None
    verified_at: datetime | None
    approved_by: str | None
    approved_at: datetime | None
    declined_by: str | None
    declined_at: datetime | None


class UnmaskOut(BaseModel):
    """Clear bank details for an entitled, audited request (ADR-073). Served no-store."""

    claim_id: str
    payee_version: int
    account_number: str
    ifsc: str
    account_holder: str


class PartyLinkOut(BaseModel):
    claim_id: str
    username: str
    relation: str


class _PartyView(BaseModel):
    """A party's narrow views (ADR-071) refuse any other field, so a staff view can never
    be served as one (and the response union picks the right model)."""

    model_config = ConfigDict(extra="forbid")


class PartyClaimOut(_PartyView):
    claim_id: str
    status: str
    incident_date: date
    reported_date: date
    incident_type: str


class PartyDocumentOut(_PartyView):
    document_id: str
    kind: str
    received_at: datetime
    page_count: int


class PartyPaymentOut(_PartyView):
    payment_id: str
    claim_id: str
    amount: str
    currency: str
    status: str
    executed: bool


class InvestigationOut(BaseModel):
    case_id: str
    claim_id: str
    status: str
    signal_id: str | None = None


# --- intake of the other formats (ADR-027) ---

# The kinds a sender may state on POST /intake/documents. A claim form arrives by
# POST /claims; one kept as a document reads back as kind "form".
UploadKind = Literal["email", "transcript", "document", "photo"]
UPLOAD_FIELD_NAMES = frozenset({"kind", "file", "document_kind"})


class ClaimSummaryOut(BaseModel):
    claim_id: str
    status: str


class DocumentWarningOut(BaseModel):
    code: str
    claim_id: str | None  # the other claim; none for text_withheld (ADR-167)


class DocumentSummaryOut(BaseModel):
    """A document as intake recorded it (the upload response and claim document lists).
    filename is the upload's file name, tokenised."""

    document_id: str
    kind: str
    claim_id: str | None
    link: str
    warnings: list[DocumentWarningOut]
    ocr_status: str
    page_count: int
    filename: str | None
    received_at: datetime


class DocumentOut(DocumentSummaryOut):
    """One document with its readable text, tokenised (an email's subject and body). Null
    for a photo, or while the text is not available: OCR pending or failed, or text that
    could not be tokenised and so was not kept (fail closed)."""

    text: str | None


# --- extraction, coverage and search (ADR-034) ---


class WordingOut(BaseModel):
    wording_id: int
    product_code: str
    version: str


class FactOut(BaseModel):
    """One extracted fact. value is tokenised; a fact below the review threshold waits for
    a person (needs_review, review_status pending)."""

    fact_id: int
    field: str
    value: str
    confidence: float
    needs_review: bool
    review_status: str
    document_id: str
    page: int


class ExtractionRunOut(BaseModel):
    claim_id: str
    status: Literal["completed", "held"]
    reason: str | None
    facts: list[FactOut]
    # Facts named for a decision or a payment action, never stored (ADR-150 part 1).
    dropped_facts: int = 0


Severity = Literal["minor", "moderate", "severe", "unclear"]


class DamageOut(BaseModel):
    """One damaged part the model saw in a redacted photo, in the damage stage's vocabulary
    (app/damage.py): codes only, never the model's free text (ADR-047)."""

    part: str
    type: str
    severity: Severity


class PhotoDamageOut(BaseModel):
    document_id: str
    damages: list[DamageOut]


class SeenDamageOut(BaseModel):
    """Damage seen on a part, the most severe kept."""

    part: str
    severity: Severity


class EstimateLineComparisonOut(BaseModel):
    """One estimate line against the photos (ADR-146): a line number, never the item name.
    `rule` is the rule that decided (C1 to C5); `expected_parts` are the parts the table
    looks for on the line (empty for C1 and C2); `parts` and `severity_seen` are the line's
    parts damage was seen on and the most severe of it (C3 only); `check` is S1
    (`replace_for_minor_damage`), a rule-of-thumb question for the adjuster, or None.
    `not_seen_in_photos` cannot tell an undamaged part from one out of frame."""

    line_no: int
    amount: Decimal
    rule: Literal["C1", "C2", "C3", "C4", "C5"]
    outcome: Literal["seen_in_photos", "not_seen_in_photos", "unclear", "no_visible_part"]
    expected_parts: list[str]
    parts: list[str]
    severity_seen: Severity | None
    check: Literal["replace_for_minor_damage"] | None


class EstimateComparisonOut(BaseModel):
    """The damage of a completed run compared with the claim's latest estimate (ADR-146).
    Evidence for the adjuster: it changes no recommendation, reserve or status.
    `no_estimate`: the claim has no itemised estimate, so lines is empty and every damage
    on a vocabulary part is listed in seen_without_estimate_line."""

    status: Literal["compared", "no_estimate"]
    table_version: str
    estimate_id: str | None
    lines: list[EstimateLineComparisonOut]
    seen_without_estimate_line: list[SeenDamageOut]


class DamageRunOut(BaseModel):
    """POST /claims/{id}/damage. Held: photos is empty, reason says why and
    estimate_comparison is None (never a partial comparison). A hold from the redactor
    (image_*) comes before any photo is sent; a hold from the gateway (llm_*) may come after
    earlier photos of the run were sent, redacted (ADR-047)."""

    claim_id: str
    status: Literal["completed", "held"]
    reason: str | None
    photos: list[PhotoDamageOut]
    estimate_comparison: EstimateComparisonOut | None = None


class PolicyCitationOut(BaseModel):
    clause_code: str
    wording_version: str
    page_start: int
    page_end: int


class EvidenceOut(BaseModel):
    document_id: str
    page: int


class CoverageResultOut(BaseModel):
    condition_code: str
    condition: str
    result: str
    policy_citation: PolicyCitationOut
    evidence: EvidenceOut | None
    missing_documents: list[str]
    rationale: str | None


class WordingRefOut(BaseModel):
    product_code: str
    version: str


class CoverageRunOut(BaseModel):
    """A coverage run. Held: no assessment_id, no wording, no results, nothing stored."""

    assessment_id: str | None
    claim_id: str
    status: Literal["completed", "held"]
    reason: str | None
    wording: WordingRefOut | None
    results: list[CoverageResultOut]


class SearchHitOut(BaseModel):
    document_id: str
    page: int
    text: str


class SearchOut(BaseModel):
    status: Literal["completed", "held"]
    reason: str | None
    results: list[SearchHitOut]
