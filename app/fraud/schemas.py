"""API contracts of the fraud checks (ADR-049, ADR-051). Inputs reject unknown fields;
amounts are decimal strings; a signal carries an id, a code and linked claim ids only."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import BaseModel, BeforeValidator, Field, field_validator, model_validator

from app.domain import SignalDismissalReason
from app.fraud.rules import item_key
from app.schemas import Money, _Input

# Codes the insurer assigns, shaped so that no account, phone, plate or VIN fits: a fixed
# prefix and at most six digits (red line 1; review F01).
GARAGE_ID_PATTERN = r"^GAR-[0-9]{1,6}$"
# A rate version: lower-case words and digits; the recognisers also check it (service).
RATE_VERSION_PATTERN = r"^[a-z][a-z0-9-]{0,31}$"
MAX_ITEMS = 100
MAX_RATES = 1000
MAX_ITEM_NAME = 200


def _decimal_string(value: Any) -> Any:
    """ADR-049: amounts arrive as decimal strings; a JSON number may already be a float."""
    if not isinstance(value, str):
        raise ValueError("amount must be a decimal string")
    return value


DecimalString = Annotated[Money, BeforeValidator(_decimal_string)]


class RepairRatesIn(_Input):
    version: str = Field(pattern=RATE_VERSION_PATTERN)
    rates: dict[str, DecimalString] = Field(min_length=1, max_length=MAX_RATES)

    @field_validator("rates", mode="before")
    @classmethod
    def _one_name_per_item(cls, rates: Any) -> Any:
        """Checked on the names as sent, before whitespace is stripped, so two spellings of
        one item are refused rather than one silently replacing the other."""
        if isinstance(rates, dict):
            keys = [item_key(str(name)) for name in rates]
            if any(not key or len(key) > MAX_ITEM_NAME for key in keys):
                raise ValueError("an item name is empty or too long")
            if len(set(keys)) != len(keys):
                raise ValueError("two item names are the same item")
        return rates


class EstimateLineIn(_Input):
    item: str = Field(min_length=1, max_length=MAX_ITEM_NAME)
    amount: DecimalString


class EstimateIn(_Input):
    garage_id: str = Field(pattern=GARAGE_ID_PATTERN)
    garage_name: str = Field(min_length=1, max_length=200)
    currency: Literal["INR"]
    items: list[EstimateLineIn] = Field(min_length=1, max_length=MAX_ITEMS)
    total: DecimalString

    @model_validator(mode="after")
    def _consistent(self) -> EstimateIn:
        if sum(line.amount for line in self.items) != self.total:
            raise ValueError("total is not the sum of the items")
        # Without quantities, a repeated item would count its market rate twice and hide
        # inflation (review F11): one line per item.
        keys = [item_key(line.item) for line in self.items]
        if len(set(keys)) != len(keys):
            raise ValueError("an item is listed twice")
        return self


class DismissalIn(_Input):
    """Why a signal is dismissed or a case closed as cleared (ADR-155): a code, no text."""

    reason_code: SignalDismissalReason


INPUT_MODELS: tuple[type[BaseModel], ...] = (
    RepairRatesIn,
    EstimateLineIn,
    EstimateIn,
    DismissalIn,
)


def input_field_names() -> frozenset[str]:
    return frozenset(name for model in INPUT_MODELS for name in model.model_fields)


class RepairRatesOut(BaseModel):
    version: str
    items: int
    created: bool


class EstimateOut(BaseModel):
    estimate_id: str
    claim_id: str
    garage_id: str
    created: bool


class FraudSignalOut(BaseModel):
    signal_id: str
    code: str
    linked_claims: list[str]


class EstimateComparison(BaseModel):
    estimate: Money
    market: Money
    above_market_pct: str


class FraudReview(BaseModel):
    holding_signal: bool
    inflated_signal_id: str | None
    comparison: EstimateComparison | None


class FraudCheckOut(BaseModel):
    claim_id: str
    signals: list[FraudSignalOut]


class FraudCheckView(FraudCheckOut):
    review: FraudReview | None = None


class DismissalOut(BaseModel):
    signal_id: str
    claim_id: str
    reason_code: str
    # The claim's signals still open after this one was dismissed.
    open_signals: list[str]
