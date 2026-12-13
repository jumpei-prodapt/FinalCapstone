"""API contracts of the fraud checks (ADR-049). Inputs reject unknown fields; a signal
carries an id, a code and linked claim ids only."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.fraud.rules import item_key
from app.schemas import Money, _Input

GARAGE_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9-]{0,31}$"
RATE_VERSION_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$"
SIGNAL_ID_PATTERN = r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
MAX_ITEMS = 100
MAX_RATES = 1000


class RepairRatesIn(_Input):
    version: str = Field(pattern=RATE_VERSION_PATTERN)
    rates: dict[str, Money] = Field(min_length=1, max_length=MAX_RATES)

    @field_validator("rates")
    @classmethod
    def _item_names(cls, rates: dict[str, Money]) -> dict[str, Money]:
        keys = [item_key(name) for name in rates]
        if any(not key or len(key) > 200 for key in keys):
            raise ValueError("an item name is empty or too long")
        if len(set(keys)) != len(keys):
            raise ValueError("two item names are the same item")
        return rates


class EstimateLineIn(_Input):
    item: str = Field(min_length=1, max_length=200)
    amount: Money


class EstimateIn(_Input):
    garage_id: str = Field(pattern=GARAGE_ID_PATTERN)
    garage_name: str = Field(min_length=1, max_length=200)
    currency: Literal["INR"]
    items: list[EstimateLineIn] = Field(min_length=1, max_length=MAX_ITEMS)
    total: Money

    @model_validator(mode="after")
    def _total_is_the_sum(self) -> EstimateIn:
        if sum(line.amount for line in self.items) != self.total:
            raise ValueError("total is not the sum of the items")
        return self


INPUT_MODELS: tuple[type[BaseModel], ...] = (RepairRatesIn, EstimateLineIn, EstimateIn)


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


class FraudCheckOut(BaseModel):
    claim_id: str
    signals: list[FraudSignalOut]
