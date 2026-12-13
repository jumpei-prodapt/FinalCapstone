"""Re-runnable evaluation of the default plate detector under changed lighting (W55).

    uv run python -m scripts.eval_plate_lighting

Builds two sets of variants of the 12 labelled synthetic fixture photos
(`harness.image_blur.fixture_cases()`), runs each through the application's redactor with
the default plate detector (ADR-056) and no face detection, and counts what happened:

- `sent_blurred`: the photo was released and its labelled plate box is blurred, by
  `harness.image_blur.is_blurred` (the LEAK-IMAGE-BLUR measure);
- `held`: the redactor held the photo (any reason);
- `sent_sharp`: the photo was released with the plate box not blurred. This is a leak.

Sets:

- `relit`: 20 lighting variants per photo (240): brightness 0.4 to 1.5, contrast 0.5,
  0.7 and 1.4, gamma 0.6 and 1.6, Gaussian noise (sigma 8), a soft blur (radius 1) and a
  warm colour cast. The detector was tuned on these after review F01.
- `held_out`: 9 variants per photo (108) it was not tuned on: scaled 0.6, 1.6 and 2.5
  times, JPEG quality 35, rotated 6 degrees each way (ground truth rotated with it), dark
  and noisy at quality 70, bright at quality 50, low contrast and dark.

The noise uses fixed seeds, so a run is repeatable. Only counts are printed: no image
data, no plate text, no box coordinates. Exit status 1 when any photo was sent sharp.
"""

from __future__ import annotations

import argparse
import io
import json
import math
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from typing import Any

import numpy as np
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

from harness import image_blur

Box = tuple[int, int, int, int]
NOISE_SEED = 7
DARK_NOISE_SEED = 3
SETS = ("relit", "held_out")


@dataclass(frozen=True)
class Variant:
    photo: str
    name: str
    image: bytes
    box: Box


class _NoFaces:
    """Faces are not what this measures; a face detector answering none keeps the run
    about plates only."""

    def detect(self, image: bytes) -> dict[str, Any]:
        return {"status": "ok", "boxes": []}


def _jpeg(picture: Image.Image, quality: int = 90) -> bytes:
    out = io.BytesIO()
    picture.save(out, "JPEG", quality=quality)
    return out.getvalue()


def _rgb(data: bytes) -> Image.Image:
    with Image.open(io.BytesIO(data)) as opened:
        return ImageOps.exif_transpose(opened).convert("RGB")


def _noisy(picture: Image.Image, sigma: float, seed: int) -> Image.Image:
    pixels = np.asarray(picture).astype(np.float64)
    noise = np.random.default_rng(seed).normal(0, sigma, pixels.shape)
    return Image.fromarray((pixels + noise).clip(0, 255).astype(np.uint8))


def _gamma(picture: Image.Image, gamma: float) -> Image.Image:
    pixels = np.asarray(picture).astype(np.float64) / 255
    return Image.fromarray((255 * pixels**gamma).clip(0, 255).astype(np.uint8))


def _warm(picture: Image.Image) -> Image.Image:
    channels = picture.split()
    gains = (1.1, 1.0, 0.8)
    tinted = [
        ch.point(lambda v, k=k: min(255, int(v * k))) for ch, k in zip(channels, gains, strict=True)
    ]
    return Image.merge("RGB", tinted)


def relit(picture: Image.Image) -> Iterator[tuple[str, Image.Image]]:
    """The 20 lighting variants of one photo."""
    for factor in (0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0, 1.1, 1.2, 1.3, 1.4, 1.5):
        yield f"bright{factor}", ImageEnhance.Brightness(picture).enhance(factor)
    for factor in (0.5, 0.7, 1.4):
        yield f"contrast{factor}", ImageEnhance.Contrast(picture).enhance(factor)
    for gamma in (0.6, 1.6):
        yield f"gamma{gamma}", _gamma(picture, gamma)
    yield "noise8", _noisy(picture, 8, NOISE_SEED)
    yield "soft1", picture.filter(ImageFilter.GaussianBlur(1))
    yield "warm", _warm(picture)


def _scaled_box(box: Box, factor: float) -> Box:
    x0, y0, x1, y1 = box
    return (round(x0 * factor), round(y0 * factor), round(x1 * factor), round(y1 * factor))


def _rotated_box(box: Box, size: tuple[int, int], degrees: float) -> Box:
    """The box around the labelled box's corners after PIL's rotate (counter-clockwise,
    about the centre, no expansion)."""
    cx, cy = size[0] / 2, size[1] / 2
    theta = math.radians(degrees)
    corners = [(x, y) for x in (box[0], box[2]) for y in (box[1], box[3])]
    moved = [
        (
            cx + (x - cx) * math.cos(theta) + (y - cy) * math.sin(theta),
            cy - (x - cx) * math.sin(theta) + (y - cy) * math.cos(theta),
        )
        for x, y in corners
    ]
    xs, ys = [p[0] for p in moved], [p[1] for p in moved]
    return (round(min(xs)), round(min(ys)), round(max(xs)), round(max(ys)))


def held_out(picture: Image.Image, box: Box) -> Iterator[tuple[str, Image.Image, Box, int]]:
    """The 9 variants of one photo the detector was not tuned on: (name, picture, box,
    JPEG quality)."""
    for factor in (0.6, 1.6, 2.5):
        size = (round(picture.width * factor), round(picture.height * factor))
        scaled = picture.resize(size, Image.Resampling.LANCZOS)
        yield f"scale{factor}", scaled, _scaled_box(box, factor), 90
    yield "q35", picture, box, 35
    for degrees in (-6, 6):
        turned = picture.rotate(
            degrees, resample=Image.Resampling.BICUBIC, expand=False, fillcolor=(128, 128, 128)
        )
        yield f"rot{degrees}", turned, _rotated_box(box, picture.size, degrees), 90
    dark = ImageEnhance.Brightness(picture).enhance(0.55)
    yield "dark_noisy", _noisy(dark, 10, DARK_NOISE_SEED), box, 70
    yield "bright_q50", ImageEnhance.Brightness(picture).enhance(1.35), box, 50
    low = ImageEnhance.Contrast(picture).enhance(0.6)
    yield "lowcontrast_dark", ImageEnhance.Brightness(low).enhance(0.7), box, 85


def variants(which: str, cases: Iterable[image_blur.Case] | None = None) -> Iterator[Variant]:
    """Every variant of one set, built from the fixture cases (default: all 12)."""
    if which not in SETS:
        raise ValueError("unknown set")
    for case in cases if cases is not None else image_blur.fixture_cases():
        picture = _rgb(case.image)
        box = case.boxes[0]
        if which == "relit":
            for name, changed in relit(picture):
                yield Variant(case.name, name, _jpeg(changed), box)
        else:
            for name, changed, moved, quality in held_out(picture, box):
                yield Variant(case.name, name, _jpeg(changed, quality), moved)


def outcome(variant: Variant, redact: Callable[[bytes], bytes]) -> str:
    """sent_blurred, held or sent_sharp for one variant."""
    from app.imaging import RedactionHeld

    try:
        sent = redact(variant.image)
    except RedactionHeld:
        return "held"
    if image_blur.is_blurred(variant.image, sent, variant.box):
        return "sent_blurred"
    return "sent_sharp"


def default_redactor() -> Callable[[bytes], bytes]:
    """The application's redactor with the default plate detector and no face boxes."""
    from app.imaging import redact
    from app.imaging.detectors import default_plate_detector

    plate, faces = default_plate_detector(), _NoFaces()

    def run(image: bytes) -> bytes:
        return redact(image, plate_detector=plate, face_detector=faces).jpeg

    return run


def evaluate(
    which: str,
    redact: Callable[[bytes], bytes] | None = None,
    cases: Iterable[image_blur.Case] | None = None,
) -> dict[str, int]:
    """Counts for one set: photos, sent_blurred, held, sent_sharp."""
    run = redact or default_redactor()
    counts: Counter[str] = Counter()
    for variant in variants(which, cases):
        counts[outcome(variant, run)] += 1
    report = {key: counts[key] for key in ("sent_blurred", "held", "sent_sharp")}
    return {"photos": sum(report.values()), **report}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--set", choices=(*SETS, "all"), default="all")
    args = parser.parse_args(argv)
    chosen = SETS if args.set == "all" else (args.set,)
    redact = default_redactor()
    results = {which: evaluate(which, redact) for which in chosen}
    sys.stdout.write(json.dumps(results, indent=2) + "\n")
    return 1 if any(r["sent_sharp"] for r in results.values()) else 0


if __name__ == "__main__":
    sys.exit(main())
