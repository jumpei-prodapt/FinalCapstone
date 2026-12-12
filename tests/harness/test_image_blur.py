"""Self-tests of the blur measure and the miss-rate entry (harness/image_blur.py).

The instrument must call a sharp plate a miss, a blurred one not, keep held photos apart,
and refuse to report a miss rate when nothing was sent. No app/ needed.
"""

from __future__ import annotations

from harness import image_blur
from harness.image_blur import Held

CASES = image_blur.fixture_cases()
BOXES = {case.image: case.boxes for case in CASES}


def test_every_fixture_photo_has_a_plate_box() -> None:
    assert len(CASES) == 12
    assert all(len(case.boxes) == 1 for case in CASES)


def test_a_redactor_that_only_strips_metadata_misses_every_plate() -> None:
    report = image_blur.miss_rate(CASES, image_blur.reencoded)

    assert report.sent == len(CASES)
    assert report.missed_boxes == len(CASES)
    assert report.miss_rate == 1.0
    assert report.metadata_left == 0


def test_a_redactor_that_blurs_the_boxes_misses_none() -> None:
    def redact(image: bytes) -> bytes:
        return image_blur.blurred_copy(image, BOXES[image])

    report = image_blur.miss_rate(CASES, redact)

    assert report.missed_boxes == 0
    assert report.miss_rate == 0.0


def test_a_photo_sent_with_its_exif_is_counted() -> None:
    report = image_blur.miss_rate(CASES, lambda image: image)

    assert report.metadata_left >= 1  # CL-30418 and CL-30431 photo_1 carry GPS


def test_held_photos_are_not_misses_and_an_all_held_run_has_no_rate() -> None:
    def hold(image: bytes) -> bytes:
        raise Held("image_plate_not_found")

    report = image_blur.miss_rate(CASES, hold)

    assert report.held == len(CASES)
    assert report.held_reasons == {"image_plate_not_found": len(CASES)}
    assert report.missed_boxes == 0
    assert report.miss_rate is None
