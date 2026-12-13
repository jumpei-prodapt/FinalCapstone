"""The plate lighting evaluation script (W55): the variant sets are what it says, the counts
use the harness measure, and a redactor that sends the plate sharp is counted as a leak."""

from __future__ import annotations

from harness import image_blur
from scripts import eval_plate_lighting as evaluation


def _one_photo() -> list[image_blur.Case]:
    return image_blur.fixture_cases()[:1]


def test_the_sets_have_20_and_9_variants_per_photo_and_are_repeatable() -> None:
    relit = list(evaluation.variants("relit", _one_photo()))
    held_out = list(evaluation.variants("held_out", _one_photo()))
    assert (len(relit), len(held_out)) == (20, 9)
    again = list(evaluation.variants("held_out", _one_photo()))
    assert [v.image for v in again] == [v.image for v in held_out]


def test_the_default_redactor_sends_no_relit_plate_sharp() -> None:
    report = evaluation.evaluate("relit", cases=_one_photo())
    assert report["photos"] == 20
    assert report["sent_sharp"] == 0
    assert report["sent_blurred"] > 0


def test_a_redactor_that_sends_the_photo_unchanged_counts_as_sent_sharp() -> None:
    report = evaluation.evaluate("held_out", redact=lambda image: image, cases=_one_photo())
    assert report == {"photos": 9, "sent_blurred": 0, "held": 0, "sent_sharp": 9}
