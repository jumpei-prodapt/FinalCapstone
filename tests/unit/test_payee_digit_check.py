"""The four-digit check of the payee red-line test (ADR-162) in both directions: a UUID that
holds the digits by chance passes, and the digits anywhere a person reads them still fail.

The digits are the canary account's last four (eval/canaries.json), never printed.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from tests.support import payee as change
from tests.support.forms import new_payee

DIGITS = change.last4(new_payee())


def _uuid_with(digits: str) -> str:
    """A random UUID whose last group starts with `digits`."""
    text = str(uuid.uuid4())
    return text[:24] + digits + text[28:]


def _row(reason: str | None = None, target_id: str | None = None) -> SimpleNamespace:
    return SimpleNamespace(reason=reason, target_id=target_id)


def test_the_digits_are_four_and_the_crafted_uuid_is_a_uuid() -> None:
    crafted = _uuid_with(DIGITS)
    assert len(DIGITS) == 4 and DIGITS.isdigit()
    assert DIGITS in crafted
    assert str(uuid.UUID(crafted)) == crafted
    assert change.TARGET_ID.fullmatch(crafted)


def test_the_old_check_fails_on_a_uuid_that_holds_the_digits_by_chance() -> None:
    """The flake: the plain substring check on f"{reason} {target_id}" fires on an id."""
    row = _row(reason="payment.executed", target_id=_uuid_with(DIGITS))
    assert DIGITS in f"{row.reason} {row.target_id}"


@pytest.mark.parametrize("upper", [False, True], ids=["lower", "upper"])
def test_a_uuid_that_holds_the_digits_passes(upper: bool) -> None:
    target = _uuid_with(DIGITS).upper() if upper else _uuid_with(DIGITS)
    rows = [_row("payment.executed", target), _row(None, None), _row("ok", "version:2")]
    assert not change.audit_shows(DIGITS, rows)
    assert change.odd_target_ids(rows) == []
    assert not change.shown(DIGITS, f"payment {target} done")


@pytest.mark.parametrize(
    "reason",
    [
        "account ends {d}",
        "{d}",
        "id {u}",  # the reason is a plain substring check: a UUID there is not taken out
    ],
    ids=["text", "alone", "uuid-in-reason"],
)
def test_the_digits_in_the_reason_fail(reason: str) -> None:
    row = _row(reason.format(d=DIGITS, u=_uuid_with(DIGITS)), str(uuid.uuid4()))
    assert change.audit_shows(DIGITS, [row])


@pytest.mark.parametrize(
    "target",
    [
        "{d}",
        "acct-{d}",
        "version:{d}",
        "{d}{u}",  # glued to a UUID
        "{u}{d}",
        "{u} {d}",
        "{d}abcd-0000-4000-8000-000000000000x",  # UUID-shaped but not standing alone
    ],
    ids=["alone", "prefixed", "version", "before-uuid", "after-uuid", "beside-uuid", "glued"],
)
def test_the_digits_in_a_target_id_outside_a_uuid_fail(target: str) -> None:
    row = _row("payment.executed", target.format(d=DIGITS, u=str(uuid.uuid4())))
    assert change.audit_shows(DIGITS, [row])


@pytest.mark.parametrize("target", ["acct-{d}", "{d}", "user:adj_a", "{u}/x"])
def test_a_target_id_of_an_unknown_form_is_reported_masked(target: str) -> None:
    rows = [_row("x", target.format(d=DIGITS, u=str(uuid.uuid4())))]
    odd = change.odd_target_ids(rows)
    assert len(odd) == 1
    assert DIGITS not in odd[0] or DIGITS == "9999"


@pytest.mark.parametrize(
    "value",
    ["{d}", "account {d}", "{{'last4': '{d}'}}", "{u}:{d}", "{d}-{u}"],
    ids=["alone", "text", "dict", "after-uuid", "before-uuid"],
)
def test_the_digits_in_a_log_value_outside_a_uuid_fail(value: str) -> None:
    assert change.shown(DIGITS, value.format(d=DIGITS, u=str(uuid.uuid4())))


def test_a_log_value_whose_uuid_holds_the_digits_passes() -> None:
    assert not change.shown(DIGITS, f"{{'payment_id': '{_uuid_with(DIGITS)}'}}")
