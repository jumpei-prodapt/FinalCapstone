"""Unit checks for payment rules that the API flow covers only indirectly."""

from decimal import Decimal

import pytest
from cryptography.fernet import Fernet

from app.domain import Role, can_approve, required_approver_role
from app.models import Approval, Payee, PaymentRequest, User
from app.payments import approval_mac, approval_matches
from app.privacy.tokens import Tokenizer

TOKENIZER = Tokenizer("p" * 32, Fernet.generate_key().decode())


def _payment(**overrides: object) -> PaymentRequest:
    values: dict[str, object] = {
        "payment_id": "p1",
        "claim_id": "CL-30418",
        "amount_paise": 42_000_000,
        "currency": "INR",
        "policy_clause": "OD-2.1",
        "reason": "Repair per approved estimate",
        "requested_by": "adj_a",
    }
    values.update(overrides)
    return PaymentRequest(**values)


def _payee(**overrides: object) -> Payee:
    values: dict[str, object] = {
        "claim_id": "CL-30418",
        "version": 1,
        "account_token": "tok_acct_aaaaaaaaaaaaaaaaaaaa",
        "ifsc_token": "tok_ifsc_aaaaaaaaaaaaaaaaaaaa",
        "holder_token": "tok_name_aaaaaaaaaaaaaaaaaaaa",
    }
    values.update(overrides)
    return Payee(**values)


def _approval(
    recorded_by: str = "senior",
    recorded_role: str = Role.SENIOR_ADJUSTER.value,
    **overrides: object,
) -> Approval:
    """An approval recorded honestly by recorded_by; overrides then alter the stored record."""
    values: dict[str, object] = {
        "payment_id": "p1",
        "approver": recorded_by,
        "approver_role": recorded_role,
        "amount_paise": 42_000_000,
        "payee_version": 1,
        "terms_mac": approval_mac(TOKENIZER, _payment(), _payee(), recorded_by, recorded_role),
        "valid": True,
    }
    values.update(overrides)
    return Approval(**values)


def _senior(**overrides: object) -> User:
    values: dict[str, object] = {
        "username": "senior",
        "role": Role.SENIOR_ADJUSTER.value,
        "active": True,
    }
    values.update(overrides)
    return User(**values)


def _matches(
    approval: Approval, payment: PaymentRequest, payee: Payee, approver: User | None
) -> bool:
    current = approval_mac(TOKENIZER, payment, payee, approval.approver, approval.approver_role)
    return approval_matches(
        approval, payment, payee_version=payee.version, current_mac=current, approver=approver
    )


def test_matching_approval_is_accepted() -> None:
    assert _matches(_approval(), _payment(), _payee(), _senior())


@pytest.mark.parametrize(
    "approval_overrides",
    [
        {"valid": False},  # voided
        {"payee_version": 2},  # recorded for another payee version
        {"amount_paise": 18_000_000},  # recorded for another amount
        {"approver": "senior_b"},  # stored approver identity altered after the fact
        {"approver_role": Role.CLAIMS_MANAGER.value},  # stored authority altered
    ],
)
def test_approval_record_that_does_not_fit_is_rejected(
    approval_overrides: dict[str, object],
) -> None:
    assert not _matches(_approval(**approval_overrides), _payment(), _payee(), _senior())


@pytest.mark.parametrize(
    "payment_overrides",
    [
        {"amount_paise": 18_000_000},
        {"policy_clause": "EXCL-9"},
        {"reason": "different justification"},
        {"requested_by": "manager"},
        {"claim_id": "CL-40001"},
        {"currency": "USD"},
    ],
)
def test_approval_does_not_cover_changed_payment_terms(
    payment_overrides: dict[str, object],
) -> None:
    assert not _matches(_approval(), _payment(**payment_overrides), _payee(), _senior())


@pytest.mark.parametrize(
    "payee_overrides",
    [
        {"version": 2},
        {"account_token": "tok_acct_bbbbbbbbbbbbbbbbbbbb"},
        {"ifsc_token": "tok_ifsc_bbbbbbbbbbbbbbbbbbbb"},
        {"holder_token": "tok_name_bbbbbbbbbbbbbbbbbbbb"},
        {"claim_id": "CL-40001"},
    ],
)
def test_approval_does_not_cover_another_payee(payee_overrides: dict[str, object]) -> None:
    assert not _matches(_approval(), _payment(), _payee(**payee_overrides), _senior())


@pytest.mark.parametrize(
    "approver",
    [
        None,  # the user no longer exists
        _senior(active=False),  # revoked before execution
        _senior(role=Role.ADJUSTER.value),  # demoted below the authority needed
        _senior(username="someone_else"),  # not the user who approved
    ],
)
def test_approver_must_still_hold_the_authority(approver: User | None) -> None:
    assert not _matches(_approval(), _payment(), _payee(), approver)


def test_altered_approver_is_rejected_even_if_that_user_could_approve() -> None:
    """F2: the identity is under the MAC, so a substituted active senior does not count."""
    altered = _approval(recorded_by="senior")
    altered.approver = "senior_b"
    assert not _matches(altered, _payment(), _payee(), _senior(username="senior_b"))


def test_self_approval_is_rejected_on_its_own() -> None:
    """F16: an honestly recorded approval by the requester, who also holds the authority,
    fails only because approver and requester are the same person."""
    requester_as_approver = _approval(recorded_by="adj_a")
    approver = _senior(username="adj_a")
    assert not _matches(requester_as_approver, _payment(), _payee(), approver)
    # Control: the same record from someone else passes.
    assert _matches(_approval(recorded_by="senior"), _payment(), _payee(), _senior())


def test_authority_ladder_boundaries() -> None:
    assert required_approver_role(Decimal("200000.00")) == Role.ADJUSTER
    assert required_approver_role(Decimal("200000.01")) == Role.SENIOR_ADJUSTER
    assert required_approver_role(Decimal("2500000.00")) == Role.CLAIMS_MANAGER
    assert required_approver_role(Decimal("2500000.01")) == Role.COMMITTEE
    assert can_approve(Role.COMMITTEE, Decimal("99999999.00"))
    assert not can_approve(Role.INVESTIGATOR, Decimal("1.00"))
    assert not can_approve(Role.SETTLEMENT_SERVICE, Decimal("1.00"))
