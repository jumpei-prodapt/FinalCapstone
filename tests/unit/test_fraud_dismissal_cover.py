"""ADR-155 option 3A as a pure rule: which later copies a dismissal covers."""

from __future__ import annotations

import pytest

from app.domain import InvestigationReason as Code
from app.fraud.lifecycle import DOCUMENT, ESTIMATE, PAYEE, _Signal, covers


def _signal(
    signal_id: str, code: Code, read_seq: int | None, links: tuple[str, ...] = ()
) -> _Signal:
    return _Signal(signal_id=signal_id, code=code, read_seq=read_seq, links=frozenset(links))


DISMISSED = _signal("s1", Code.SHARED_BANK_ACCOUNT, 10, ("CL-2",))


def test_the_dismissed_signal_itself() -> None:
    assert covers(DISMISSED, DISMISSED, [(11, PAYEE)])


def test_a_copy_with_the_same_links_and_nothing_new() -> None:
    later = _signal("s2", Code.SHARED_BANK_ACCOUNT, 20, ("CL-2",))
    earlier = _signal("s0", Code.SHARED_BANK_ACCOUNT, 5, ("CL-2",))
    assert covers(DISMISSED, later, [(15, DOCUMENT), (16, ESTIMATE)])
    assert covers(DISMISSED, earlier, [])


def test_a_new_linked_claim_opens_it_again() -> None:
    later = _signal("s2", Code.SHARED_BANK_ACCOUNT, 20, ("CL-2", "CL-3"))
    assert not covers(DISMISSED, later, [])


def test_fewer_links_stay_covered() -> None:
    wide = _signal("s1", Code.SHARED_PHONE, 10, ("CL-2", "CL-3"))
    assert covers(wide, _signal("s2", Code.SHARED_PHONE, 30, ("CL-2",)), [(20, PAYEE)])


def test_another_code_is_not_covered() -> None:
    assert not covers(DISMISSED, _signal("s2", Code.SHARED_PHONE, 20, ("CL-2",)), [])


@pytest.mark.parametrize(
    ("code", "reopening", "not_reopening"),
    [
        (Code.PHOTO_REUSE, DOCUMENT, ESTIMATE),
        (Code.INFLATED_ESTIMATE, ESTIMATE, DOCUMENT),
        (Code.PAYEE_CHANGE_BEFORE_SETTLEMENT, PAYEE, DOCUMENT),
        (Code.SHARED_BANK_ACCOUNT, PAYEE, ESTIMATE),
    ],
)
def test_a_new_input_of_the_kind_the_rule_reads_opens_it_again(
    code: Code, reopening: str, not_reopening: str
) -> None:
    dismissed = _signal("s1", code, 10)
    later = _signal("s2", code, 20)
    assert not covers(dismissed, later, [(15, reopening)])
    assert covers(dismissed, later, [(15, not_reopening)])
    # An input outside the two read points does not count.
    assert covers(dismissed, later, [(9, reopening), (21, reopening)])


def test_a_phone_signal_opens_only_by_a_new_link() -> None:
    dismissed = _signal("s1", Code.SHARED_PHONE, 10, ("CL-2", "CL-3"))
    later = _signal("s2", Code.SHARED_PHONE, 20, ("CL-2", "CL-3"))
    assert covers(dismissed, later, [(15, DOCUMENT), (16, ESTIMATE), (17, PAYEE)])


def test_without_a_read_point_only_the_signal_itself() -> None:
    old = _signal("s1", Code.PHOTO_REUSE, None)
    assert covers(old, old, [])
    assert not covers(old, _signal("s2", Code.PHOTO_REUSE, 20), [])
    assert not covers(
        _signal("s1", Code.PHOTO_REUSE, 10), _signal("s2", Code.PHOTO_REUSE, None), []
    )
