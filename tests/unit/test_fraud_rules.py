"""The fraud rules as pure functions (ADR-049, ADR-050): boundaries and the cases the
acceptance fixtures do not reach."""

from __future__ import annotations

from app.fraud import rules
from app.fraud.rules import EstimateFacts

RATES = {"bumper": 48_000_00, "paint": 72_000_00, "labour": 36_000_00}


def estimate(
    total_rupees: int,
    items: tuple[str, ...] = ("bumper", "paint", "labour"),
    claim_id: str = "CL-10001",
    garage_id: str = "GAR-1",
    incident_type: str = "collision",
) -> EstimateFacts:
    share = total_rupees * 100 // len(items)
    return EstimateFacts(
        claim_id=claim_id,
        incident_type=incident_type,
        garage_id=garage_id,
        total_paise=total_rupees * 100,
        items=tuple((item, share) for item in items),
    )


def test_the_ratio_boundary_is_inclusive() -> None:
    market = 156_000  # rupees: 48 + 72 + 36 thousand
    assert rules.is_inflated(estimate(market * 3 // 2), RATES)
    assert not rules.is_inflated(estimate(market * 3 // 2 - 1), RATES)


def test_an_unpriced_item_means_no_judgement() -> None:
    assert not rules.is_inflated(estimate(900_000, ("bumper", "spoiler")), RATES)


def test_no_rates_or_no_items_mean_no_judgement() -> None:
    assert not rules.is_inflated(estimate(900_000), {})
    empty = EstimateFacts("CL-10001", "collision", "GAR-1", 100, ())
    assert not rules.is_inflated(empty, RATES)


def test_only_collision_claims_are_judged() -> None:
    for incident_type in ("flood", "fire", "theft", "vandalism", "other"):
        assert not rules.is_inflated(estimate(900_000, incident_type=incident_type), RATES)
    assert rules.is_inflated(estimate(900_000), RATES)


def test_links_are_other_inflated_claims_of_the_same_garage_only() -> None:
    own = estimate(900_000)
    others = [
        estimate(900_000, claim_id="CL-10003"),
        estimate(900_000, claim_id="CL-10002"),
        estimate(156_000, claim_id="CL-10004"),  # same garage, at market rates
        estimate(900_000, claim_id="CL-10005", garage_id="GAR-2"),
        estimate(900_000, claim_id="CL-10006", incident_type="flood"),
        estimate(900_000, claim_id="CL-10001"),  # itself
    ]
    assert rules.same_garage_inflated(own, others, RATES) == ["CL-10002", "CL-10003"]


def test_item_names_match_in_any_case_and_spacing() -> None:
    assert rules.item_key("  Rear   Bumper\tAssembly ") == "rear bumper assembly"
    assert rules.item_key("ＲＥＡＲ bumper") == "rear bumper"  # full-width letters (NFKC)


def test_photo_reuse_links_are_unique_sorted_and_never_the_claim_itself() -> None:
    assert rules.photo_reuse_links(["CL-2", "CL-1", "CL-2", "CL-9"], "CL-9") == ["CL-1", "CL-2"]
    assert rules.photo_reuse_links([], "CL-9") == []


def test_only_a_payee_change_void_is_a_payee_signal() -> None:
    assert rules.payee_changed_before_settlement([None, "payee_changed"])
    assert not rules.payee_changed_before_settlement([None, "amount_changed"])
    assert not rules.payee_changed_before_settlement([])
