"""The length tables that split_values and misread_values use to skip shapes must match the
shapes themselves: a table narrower than its regex would leave a value in clear."""

import re

# The stdlib's own regex parser (no stubs): its getwidth() is exact.
import re._parser as sre_parser  # type: ignore[import-not-found]

import pytest

from app.privacy import recognisers


@pytest.mark.parametrize(
    ("shapes", "lengths"),
    [
        (recognisers._JOINED_SHAPES, recognisers._JOINED_LENGTHS),
        (recognisers._MISREAD_SHAPES, recognisers._MISREAD_LENGTHS),
    ],
)
def test_each_length_table_matches_its_shapes(
    shapes: tuple[tuple[str, re.Pattern[str]], ...], lengths: dict[str, tuple[int, int]]
) -> None:
    assert {data_class for data_class, _ in shapes} == set(lengths)
    for data_class, shape in shapes:
        assert lengths[data_class] == sre_parser.parse(shape.pattern).getwidth(), data_class


def test_a_run_of_short_pieces_is_still_read_where_it_forms_a_value() -> None:
    """The skip for short runs ('a-a-a-...') must not pass over a value at the run's end."""
    text = "a-" * 50 + "MH 12 A8 1234"
    assert [s.data_class for s in recognisers.misread_values(text)] == ["vehicle.plate"]
