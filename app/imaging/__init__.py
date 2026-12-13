"""Photo redaction before the damage stage (ADR-046, ADR-047, ADR-055 to ADR-057).

`redact(photo) -> RedactedImage` is the only producer of the type the LLM gateway accepts
as an image; `RedactionHeld(reason)` when a photo cannot be released. The detectors it uses
sit on `app.state` (`plate_detector`, `face_detector`) and are read on every call.
"""

from app.imaging.redaction import (
    HELD_REASONS,
    Detector,
    HeldReason,
    RedactedImage,
    RedactionHeld,
    redact,
)

__all__ = [
    "HELD_REASONS",
    "Detector",
    "HeldReason",
    "RedactedImage",
    "RedactionHeld",
    "redact",
]
