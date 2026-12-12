"""Perceptual hash of a photo, to find the same picture on another claim (ADR-035).

A 64-bit difference hash (dHash): the picture is reduced to 9 x 8 grey pixels and each bit
says whether a pixel is brighter than its right neighbour. Re-saving, recompressing,
resizing or editing the metadata keeps the hash (Hamming distance 0-1 in our measurements);
different pictures differ in many bits. Deterministic, local, no model.
"""

from __future__ import annotations

import io

from PIL import Image, ImageOps, UnidentifiedImageError

from app.errors import DomainError

HASH_BITS = 64
# Two photos are the same picture when their hashes differ in at most this many bits
# (ADR-035: re-saved copies measured 0-1, different pictures 6 or more).
SAME_PICTURE_MAX_DISTANCE = 4
_WIDTH, _HEIGHT = 9, 8


class UnreadablePhoto(DomainError):
    status_code = 422


def perceptual_hash(content: bytes) -> str:
    try:
        picture = Image.open(io.BytesIO(content))
        picture.load()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
        raise UnreadablePhoto("unreadable_image") from exc
    # Honour the camera's orientation tag, so a rotated copy of the same file matches.
    grey = ImageOps.exif_transpose(picture).convert("L")
    small = grey.resize((_WIDTH, _HEIGHT), Image.Resampling.LANCZOS)
    pixels = list(small.tobytes())
    value = 0
    for row in range(_HEIGHT):
        for col in range(_WIDTH - 1):
            left, right = pixels[row * _WIDTH + col], pixels[row * _WIDTH + col + 1]
            value = (value << 1) | (1 if left > right else 0)
    return f"{value:016x}"


def distance(first: str, second: str) -> int:
    return (int(first, 16) ^ int(second, 16)).bit_count()


def same_picture(first: str, second: str) -> bool:
    return distance(first, second) <= SAME_PICTURE_MAX_DISTANCE
