"""The comparison rules of ADR-146 as pure functions (app/damage_estimate.py)."""

from __future__ import annotations

import pytest

from app.damage_estimate import (
    ITEM_PARTS,
    REPLACE_FOR_MINOR_DAMAGE,
    EstimateLine,
    ItemParts,
    SeenDamage,
    compare,
)
from app.damage_vocabulary import OTHER, PARTS
from app.fraud.rules import item_key
from app.schemas import Severity

BUMPER = ITEM_PARTS["rear bumper assembly"]  # replace
BOOT = ITEM_PARTS["boot lid repair and paint"]  # repair
LABOUR = ITEM_PARTS["labour and consumables"]  # not visible


def _line(item: ItemParts | None, line_no: int = 1) -> EstimateLine:
    return EstimateLine(line_no, 100_00, item)


def test_every_table_row_names_vocabulary_parts_and_is_a_normalised_key() -> None:
    for name, item in ITEM_PARTS.items():
        assert item_key(name) == name
        assert item.parts <= PARTS and OTHER not in item.parts
        assert (item.work == "not_visible") == (not item.parts)


def test_c1_an_item_not_in_the_table_is_unclear() -> None:
    [line] = compare([_line(None)], [SeenDamage("rear_bumper", "severe")]).lines
    assert (line.rule, line.outcome, line.parts, line.check) == ("C1", "unclear", (), None)
    assert line.expected_parts == ()


def test_c2_labour_is_no_visible_part_even_with_damage_seen() -> None:
    [line] = compare([_line(LABOUR)], [SeenDamage("rear_bumper", "severe")]).lines
    assert (line.rule, line.outcome, line.expected_parts) == ("C2", "no_visible_part", ())


def test_c3_damage_on_a_line_part_is_seen_with_the_most_severe_kept() -> None:
    damages = [SeenDamage("boot_lid", "minor"), SeenDamage("tailgate", "severe")]
    [line] = compare([_line(BOOT)], damages).lines
    assert (line.rule, line.outcome) == ("C3", "seen_in_photos")
    assert (line.parts, line.severity_seen) == (("boot_lid", "tailgate"), "severe")
    assert line.expected_parts == ("boot_lid", "tailgate")


def test_c4_damage_on_other_makes_an_unseen_line_unclear() -> None:
    [line] = compare([_line(BUMPER)], [SeenDamage(OTHER, "minor")]).lines
    assert (line.rule, line.outcome) == ("C4", "unclear")


def test_c5_nothing_on_the_line_parts_is_not_seen_in_photos() -> None:
    """The line still says which parts were looked for, so "not seen" can be checked."""
    [line] = compare([_line(BUMPER)], [SeenDamage("bonnet", "severe")]).lines
    assert (line.rule, line.outcome) == ("C5", "not_seen_in_photos")
    assert (line.expected_parts, line.parts) == (("rear_bumper",), ())
    [line] = compare([_line(BUMPER)], []).lines
    assert (line.rule, line.outcome) == ("C5", "not_seen_in_photos")


@pytest.mark.parametrize(
    ("item", "severities", "check"),
    [
        (BUMPER, ["minor"], REPLACE_FOR_MINOR_DAMAGE),
        (BUMPER, ["minor", "minor"], REPLACE_FOR_MINOR_DAMAGE),
        (BUMPER, ["minor", "moderate"], None),
        (BUMPER, ["unclear"], None),
        (BUMPER, ["minor", "unclear"], None),
        (BOOT, ["minor"], None),  # a repair line is never asked
    ],
)
def test_s1_a_replacement_with_only_minor_damage_is_a_question(
    item: ItemParts, severities: list[Severity], check: str | None
) -> None:
    part = sorted(item.parts)[0]
    damages = [SeenDamage(part, s) for s in severities]
    [line] = compare([_line(item)], damages).lines
    assert line.check == check


def test_damage_no_line_covers_is_listed_apart_never_other() -> None:
    result = compare(
        [_line(BUMPER, 1), _line(None, 2)],
        [
            SeenDamage("rear_bumper", "minor"),
            SeenDamage("windscreen", "minor"),
            SeenDamage("windscreen", "severe"),
            SeenDamage(OTHER, "severe"),
        ],
    )
    assert [(d.part, d.severity) for d in result.seen_without_estimate_line] == [
        ("windscreen", "severe")
    ]


def test_no_estimate_lists_every_placeable_damage() -> None:
    result = compare([], [SeenDamage("rear_bumper", "minor"), SeenDamage(OTHER, "minor")])
    assert result.lines == ()
    assert [d.part for d in result.seen_without_estimate_line] == ["rear_bumper"]


def test_lines_come_back_in_line_order() -> None:
    result = compare([_line(BOOT, 3), _line(BUMPER, 1), _line(None, 2)], [])
    assert [line.line_no for line in result.lines] == [1, 2, 3]
