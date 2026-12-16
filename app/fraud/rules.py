"""The rules of ADR-049 and ADR-145 as pure functions: no database, no clock, no LLM.

Each takes facts already read from the claim and returns whether the claim is a candidate.
None of them reads the evaluation labels (ADR-024), and none returns a score.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import Decimal

# An estimate is inflated when its total is at least this many times the sum of the market
# rates of its items (ADR-049, owner-approved; on the fixtures normal estimates reach at
# most 1.04 and inflated ones at least 2.0).
INFLATION_RATIO = Decimal("1.5")
# The market rates are collision body-repair rates, so only collision claims are compared
# with them (ADR-050, owner-approved): a flood's labour is not priced like a bumper's.
# Other incident types get no judgement until they have rates of their own.
JUDGED_INCIDENT_TYPES = frozenset({"collision"})
# The reason the payment workflow writes on approvals a payee change voided (app/payments.py).
PAYEE_CHANGE_VOID_REASON = "payee_changed"
# ADR-145: how many other people (distinct licences) must share a value before it is a
# candidate. An account shared by unrelated people is the mule pattern, so one other person
# is enough; a household phone is common, so a phone needs at least two other people.
SHARED_ACCOUNT_MIN_PEOPLE = 1
SHARED_PHONE_MIN_PEOPLE = 2


def item_spelling(name: str) -> str:
    """The name as written, NFKC with inner spaces collapsed, case kept: what the
    recognisers see before an item name is stored (a name recogniser needs the capitals)."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFKC", name)).strip()


def item_key(name: str) -> str:
    """One spelling per repair item: NFKC, case folded, inner spaces collapsed."""
    return item_spelling(name).casefold()


@dataclass(frozen=True)
class EstimateFacts:
    claim_id: str
    incident_type: str
    garage_id: str
    total_paise: int
    # (the item's match key, amount in paise); rates are keyed the same way. The service
    # uses a keyed MAC of item_key(name), so no clear item name is compared (ADR-051).
    items: tuple[tuple[str, int], ...]


def market_value_paise(estimate: EstimateFacts, rates: Mapping[str, int]) -> int | None:
    """The sum of the market rates of the estimate's items, or None when any item has no
    rate (an unpriced item means no judgement) or there are no rates or no items."""
    if not rates or not estimate.items:
        return None
    total = 0
    for item, _amount in estimate.items:
        rate = rates.get(item)
        if rate is None:
            return None
        total += rate
    return total


def is_inflated(estimate: EstimateFacts, rates: Mapping[str, int]) -> bool:
    if estimate.incident_type not in JUDGED_INCIDENT_TYPES:
        return False
    market = market_value_paise(estimate, rates)
    if market is None or market <= 0:
        return False
    return Decimal(estimate.total_paise) >= INFLATION_RATIO * Decimal(market)


def same_garage_inflated(
    estimate: EstimateFacts, others: Iterable[EstimateFacts], rates: Mapping[str, int]
) -> list[str]:
    """The other claims whose latest estimate from the same garage is also inflated: the
    links of an inflated estimate. The same garage alone is never a signal."""
    return sorted(
        {
            other.claim_id
            for other in others
            if other.claim_id != estimate.claim_id
            and other.garage_id == estimate.garage_id
            and is_inflated(other, rates)
        }
    )


def photo_reuse_links(other_claims_with_same_picture: Iterable[str], claim_id: str) -> list[str]:
    """The claims that had this claim's pictures first. Intake's photo_reused warning
    (ADR-027, ADR-035) is written only on the later upload, so the earlier claim gets none."""
    return sorted({other for other in other_claims_with_same_picture if other != claim_id})


def payee_changed_before_settlement(voided_reasons: Iterable[str | None]) -> bool:
    """A payee change voided an approval: the payee changed while a payment of the claim
    stood approved and not yet executed (only approved or held payments are voided, T06)."""
    return any(reason == PAYEE_CHANGE_VOID_REASON for reason in voided_reasons)


@dataclass(frozen=True)
class Holder:
    """Who filed a claim, as tokens (ADR-145): keyed and deterministic, so equal values give
    equal tokens on every claim and no clear value is compared. The claimant's name is not
    used: anyone can type the same name, while a licence identifies one driver."""

    claim_id: str
    policy: str
    licence: str


def another_person(own: Holder, other: Holder) -> bool:
    """A different claim on another policy by a claimant with another licence. The same
    policy or the same licence is the same holder (one person's own claims, a person with
    two cars, a name typed two ways), so sharing with them is no signal."""
    return (
        other.claim_id != own.claim_id
        and other.policy != own.policy
        and other.licence != own.licence
    )


def shared_with_others(own: Holder, sharers: Iterable[Holder], min_people: int) -> list[str]:
    """The other people's claims that share a value with this claim, when they come from at
    least min_people distinct people (licences); else none. One other person filing twice
    is one person."""
    others = [other for other in sharers if another_person(own, other)]
    if len({other.licence for other in others}) < min_people:
        return []
    return sorted({other.claim_id for other in others})
