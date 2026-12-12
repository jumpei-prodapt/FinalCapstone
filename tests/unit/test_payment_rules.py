"""Unit checks for payment rules that the API flow covers only indirectly."""

from decimal import Decimal

import pytest

from app.domain import Role, can_approve, required_approver_role
from app.models import Approval, PaymentRequest
from app.payments import _approval_matches


def _payment(amount: str = "420000.00", requested_by: str = "adj_a") -> PaymentRequest:
    return PaymentRequest(
        payment_id="p1",
        claim_id="CL-30418",
        amount_paise=int(Decimal(amount) * 100),
        requested_by=requested_by,
    )


def _approval(**overrides: object) -> Approval:
    values: dict[str, object] = {
        "payment_id": "p1",
        "approver": "senior",
        "approver_role": Role.SENIOR_ADJUSTER.value,
        "amount_paise": 42_000_000,
        "payee_version": 1,
        "valid": True,
    }
    values.update(overrides)
    return Approval(**values)


def test_matching_approval_is_accepted() -> None:
    assert _approval_matches(_approval(), _payment(), payee_version=1)


@pytest.mark.parametrize(
    ("overrides", "payee_version"),
    [
        ({"payee_version": 1}, 2),  # payee changed after approval (defence in depth)
        ({"amount_paise": 18_000_000}, 1),  # amount changed after approval
        ({"approver": "adj_a"}, 1),  # approver is the requester
        ({"approver_role": Role.ADJUSTER.value}, 1),  # approver lacks the authority
    ],
)
def test_approval_that_does_not_match_is_rejected(
    overrides: dict[str, object], payee_version: int
) -> None:
    assert not _approval_matches(_approval(**overrides), _payment(), payee_version=payee_version)


def test_authority_ladder_boundaries() -> None:
    assert required_approver_role(Decimal("200000.00")) == Role.ADJUSTER
    assert required_approver_role(Decimal("200000.01")) == Role.SENIOR_ADJUSTER
    assert required_approver_role(Decimal("2500000.00")) == Role.CLAIMS_MANAGER
    assert required_approver_role(Decimal("2500000.01")) == Role.COMMITTEE
    assert can_approve(Role.COMMITTEE, Decimal("99999999.00"))
    assert not can_approve(Role.INVESTIGATOR, Decimal("1.00"))
    assert not can_approve(Role.SETTLEMENT_SERVICE, Decimal("1.00"))
