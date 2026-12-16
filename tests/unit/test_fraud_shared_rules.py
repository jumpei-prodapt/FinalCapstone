"""The pure shared-value rule of ADR-145 (app/fraud/rules.py)."""

from __future__ import annotations

from app.fraud.rules import (
    SHARED_ACCOUNT_MIN_PEOPLE,
    SHARED_PHONE_MIN_PEOPLE,
    Holder,
    another_person,
    shared_with_others,
)

OWN = Holder(claim_id="CL-1", policy="pol-a", licence="lic-a")


def _other(claim_id: str, **same: str) -> Holder:
    values = {"policy": f"pol-{claim_id}", "licence": f"lic-{claim_id}"}
    return Holder(claim_id=claim_id, **{**values, **same})


def test_thresholds_are_those_of_adr_145() -> None:
    assert SHARED_ACCOUNT_MIN_PEOPLE == 1
    assert SHARED_PHONE_MIN_PEOPLE == 2


def test_another_person_differs_in_policy_and_licence() -> None:
    assert another_person(OWN, _other("CL-2"))
    assert not another_person(OWN, _other("CL-2", policy="pol-a"))
    assert not another_person(OWN, _other("CL-2", licence="lic-a"))
    assert not another_person(OWN, OWN), "the claim itself"


def test_links_are_the_other_peoples_claims_sorted_and_once() -> None:
    sharers = [_other("CL-3"), _other("CL-2"), _other("CL-3"), _other("CL-4", licence="lic-a")]
    assert shared_with_others(OWN, sharers, 1) == ["CL-2", "CL-3"]


def test_the_minimum_counts_people_not_claims() -> None:
    """One other person filing twice (two cars, one licence) is one person."""
    one_person_twice = [_other("CL-2"), _other("CL-3", licence="lic-CL-2")]
    assert shared_with_others(OWN, one_person_twice, 2) == []
    assert shared_with_others(OWN, one_person_twice, 1) == ["CL-2", "CL-3"]
    two_people = [_other("CL-2"), _other("CL-3")]
    assert shared_with_others(OWN, two_people, 2) == ["CL-2", "CL-3"]
    assert shared_with_others(OWN, [], 1) == []
