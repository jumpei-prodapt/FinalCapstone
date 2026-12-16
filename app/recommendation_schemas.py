"""API contracts of the recommendation, the reserve and the reference data they rest on
(ADR-060 to ADR-062). Inputs reject unknown fields; outputs carry codes, ids and amounts as
decimal strings, never a policy number or an item name."""

from __future__ import annotations

import re
from datetime import date
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.domain import PartMaterial
from app.fraud.rules import item_key
from app.fraud.schemas import MAX_ITEM_NAME, DecimalString
from app.privacy.tokens import normalise
from app.schemas import POLICY_CLAUSE_PATTERN, _Input

PRODUCT_CODE_PATTERN = r"^[A-Z][A-Z0-9\-]{1,31}$"  # as WordingIn
WORDING_VERSION_PATTERN = r"^[0-9A-Za-z][0-9A-Za-z.\-]{0,31}$"  # as WordingIn
# A catalogue version: words, digits, dots and dashes. Wider than the market rates' pattern
# on purpose: the recognisers decide what is personal, and a refusal says so (ADR-062).
MATERIALS_VERSION_PATTERN = r"^[0-9A-Za-z][0-9A-Za-z .\-]{0,63}$"
MAX_ADD_ONS = 20
MAX_MATERIALS = 1000


class PolicyScheduleIn(_Input):
    """PUT /policy-schedules (ADR-061). The policy number is tokenised and never returned."""

    policy_number: str = Field(min_length=4, max_length=40)
    product_code: str = Field(pattern=PRODUCT_CODE_PATTERN)
    wording_version: str = Field(pattern=WORDING_VERSION_PATTERN)
    period_from: date
    period_to: date
    add_ons: list[str] = Field(default_factory=list, max_length=MAX_ADD_ONS)
    idv: DecimalString
    vehicle_first_registered: date | None = None
    # The policyholder's registered mobile and bank account (ADR-154), as the claim form
    # takes them; tokenised on load, never stored or returned in clear.
    holder_phone: str | None = Field(default=None, min_length=7, max_length=20)
    holder_account: str | None = Field(default=None, pattern=r"^[0-9 ]{9,22}$")

    @field_validator("policy_number")
    @classmethod
    def _identifies(cls, value: str) -> str:
        """As on the claim form: the token must match the claim's, so the same rules."""
        if any(ch.isalnum() and not ch.isascii() for ch in value):
            raise ValueError("only ASCII letters and digits identify")
        if len(normalise("policy.number", value)) < 4:
            raise ValueError("at least 4 ASCII letters or digits required")
        return value

    @field_validator("holder_account")
    @classmethod
    def _account_digits(cls, value: str | None) -> str | None:
        """As the claim form's payee account: at least nine digits."""
        if value is not None and sum(ch.isdigit() for ch in value) < 9:
            raise ValueError("an account number has at least nine digits")
        return value

    @field_validator("add_ons")
    @classmethod
    def _clause_codes(cls, codes: list[str]) -> list[str]:
        if any(not re.fullmatch(POLICY_CLAUSE_PATTERN, code) for code in codes):
            raise ValueError("an add-on is not a clause code")
        if len(set(codes)) != len(codes):
            raise ValueError("an add-on is listed twice")
        return codes

    @model_validator(mode="after")
    def _period_in_order(self) -> PolicyScheduleIn:
        if self.period_to < self.period_from:
            raise ValueError("period_to is before period_from")
        return self


class PolicyScheduleOut(BaseModel):
    schedule_id: str
    product_code: str
    wording_version: str
    period_from: date
    period_to: date
    add_ons: list[str]
    idv: str
    vehicle_first_registered: date | None
    created: bool


class PartMaterialsIn(_Input):
    """PUT /reference/part-materials (ADR-062): item name -> material."""

    version: str = Field(pattern=MATERIALS_VERSION_PATTERN)
    materials: dict[str, PartMaterial] = Field(min_length=1, max_length=MAX_MATERIALS)

    @field_validator("materials", mode="before")
    @classmethod
    def _one_name_per_item(cls, materials: Any) -> Any:
        """As the market rates: two spellings of one item are refused, not merged."""
        if isinstance(materials, dict):
            keys = [item_key(str(name)) for name in materials]
            if any(not key or len(key) > MAX_ITEM_NAME for key in keys):
                raise ValueError("an item name is empty or too long")
            if len(set(keys)) != len(keys):
                raise ValueError("two item names are the same item")
        return materials


class PartMaterialsOut(BaseModel):
    version: str
    items: int
    created: bool


INPUT_MODELS: tuple[type[BaseModel], ...] = (PolicyScheduleIn, PartMaterialsIn)


def input_field_names() -> frozenset[str]:
    return frozenset(name for model in INPUT_MODELS for name in model.model_fields)


# --- the recommendation (ADR-060) and the reserve basis (ADR-061) ---


class EvidenceOut(BaseModel):
    """{type, id, ...}: some types carry more keys (ADR-060's evidence table)."""

    model_config = ConfigDict(extra="allow")

    type: str
    id: str


class ReasonOut(BaseModel):
    code: str
    stage: str
    evidence: list[EvidenceOut]


class ReserveStepOut(BaseModel):
    step: str
    clause_code: str
    amount: str
    subtotal: str


class ReserveLineOut(BaseModel):
    line_no: int
    amount: str
    material: str | None
    depreciation_rate: str | None
    depreciation: str
    clause_code: str


class WordingRefOut(BaseModel):
    product_code: str
    version: str


class ReserveOut(BaseModel):
    status: str
    currency: str
    amount: str
    estimate_id: str
    estimate_total: str
    schedule_id: str
    wording: WordingRefOut
    materials_set_id: str | None
    zero_depreciation: bool
    steps: list[ReserveStepOut]
    lines: list[ReserveLineOut]
    unresolved_lines: list[int]
    depreciation_unresolved: str


class RecommendationOut(BaseModel):
    recommendation_id: str
    claim_id: str
    recommendation: str
    reasons: list[ReasonOut]
    stages: dict[str, str]
    reserve: ReserveOut | None
    rules_version: str
