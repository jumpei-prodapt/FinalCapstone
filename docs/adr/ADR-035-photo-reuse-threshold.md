---
id: ADR-035
title: A photo is the same picture as another when their 64-bit difference hashes differ in at most 4 bits
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-12
sources:
  - "command: uv run pytest tests/unit/test_intake_readers.py -k 'photo or threshold' (re-saved, resized and recompressed copies match; different pictures do not; on the committed fixture photos only the photo-reuse claims fall within the threshold)"
  - docs/adr/ADR-027-intake-formats-and-linking.md (a perceptual match, not bytes; a re-saved copy counts)
  - https://www.hackerfactor.com/blog/index.php?/archives/529-Kind-of-Like-That.html (dHash; checked 2026-12-12)
revisit_when: Reuse with crops, mirrors or heavy edits must be caught, or false matches appear on real claims
reviewed: false
---

## Context

ADR-027 asks for a warning when the same picture is already on another claim, also when
it was re-saved. That needs a perceptual hash and a threshold. Measured on 2026-12-12 in this
worktree: re-saved copies (another JPEG quantiser and a comment, quality 50, half size) differ
by 0 to 1 bits of 64; the fixture's reused photos (CL-30418 with CL-30431 and CL-30502) by 0
to 1; different real photos by 20 or more; the test suite's synthetic flat-block photos by 6
or more.

## Options

- dHash (64 bits) with Pillow only, threshold 4: no new dependency, deterministic, robust to
  recompression, resizing and metadata; misses crops and mirrored copies.
- The imagehash library (pHash, wavelet): more hash kinds, but pulls in numpy, scipy and
  PyWavelets for one comparison.
- Byte hash: misses every re-saved copy, which the acceptance test requires.

## Decision

dHash with Pillow, same picture when the Hamming distance is at most 4: it sits well above
every re-saved copy measured (1) and below the closest different pictures (6 synthetic, 20
real).

## Consequences

A cropped, mirrored or heavily edited copy is not flagged (fraud correlation can add stronger
image checks later). The hash is stored per photo (`documents.perceptual_hash`) and compared in
Python against every photo on other claims, linear in the number of photos: fine for the
prototype's 2,100 photos, an index (BK-tree, or bit-band buckets) at production volume.
