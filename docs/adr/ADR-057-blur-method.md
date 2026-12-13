---
id: ADR-057
title: Each found box is padded and Gaussian-blurred with a radius that grows with the box; the photo is re-encoded as a new JPEG with no metadata
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat in the image-redaction session (I5) on 2026-12-13 ("Padded Gaussian (Recommended)")
date: 2026-12-13
sources:
  - docs/adr/ADR-047-image-redaction.md (the measure is the inner 70% edge energy at most 12% of the original, or at most 2.5; a fixed small radius fails large boxes)
  - harness/image_blur.py (blur_ratio, metadata_found)
  - "command: uv run --with opencv-python-headless==4.14.0.94 python <scratch prototype: pad 20% of the long side, radius k times the short side, over harness.image_blur.fixture_cases()> (worst plate ratio 0.033 at k=0.15, 0.027 at 0.25, 0.025 at 0.35, 0.024 at 0.5; no metadata left; run 2026-12-13)"
  - https://pillow.readthedocs.io/en/stable/reference/ImageFilter.html#PIL.ImageFilter.GaussianBlur (checked 2026-12-13)
revisit_when: The blur measure changes, a reviewer shows a blurred plate can be read back, or photos larger than the cap are common
---

## Context

ADR-047 fixed what "blurred" means and that the blur must grow with the box (S4 measured a
fixed radius 8, blurring only the exact box, at 0.13 on a 120 px box). The method decides
whether a plate the detector found can still be read in what leaves, so it is a red-line
control.

## Options

1. **Pad, then Gaussian blur with a radius proportional to the box (recommended).** Pad
   each box by 20% of its long side (at least 4 px), clip to the image, and Gaussian-blur
   it with radius max(6, 0.25 x the short side of the box). Overlapping boxes are merged
   first. Worst fixture ratio 0.027, four times under the limit. The damage around a plate
   stays visible.
2. Pixelate (mosaic) the box. Simple, but coarse blocks of a large plate can still hint at
   characters, and the block edges are sharp, so edge energy stays high: it can fail the
   measure.
3. Fill the box with a flat colour. Strongest, but a black rectangle hides any damage
   under it, and the model may read it as a damaged part.

Re-encoding: decode, apply the Exif orientation (so boxes are in the coordinates the
detectors saw), convert to RGB, blur, scale down only when the long side exceeds 2048 px,
and save a new JPEG (quality 88) without passing `exif`, `icc_profile` or comments, so
nothing from the original file is copied. The redactor checks its own output with a
decoder before returning it and holds (`image_unreadable`) on a photo it cannot decode,
or one over Pillow's decompression-bomb limit.

## Decision

Owner, 2026-12-13: option 1 with the re-encoding above. It passes the measure with margin and
keeps the damage readable around the plate.

## Consequences

- Blur strength comes from the box size, so a plate photographed close up gets a
  proportionally stronger blur; nothing depends on the image size.
- `image_unreadable` is a fourth hold code next to ADR-047's three.
- Gaussian blur is not proven irreversible against a determined attacker with the
  font and plate format; with a radius a quarter of the plate height the characters
  are gone on the fixtures, but this is a measured threshold, not a guarantee (W56).
