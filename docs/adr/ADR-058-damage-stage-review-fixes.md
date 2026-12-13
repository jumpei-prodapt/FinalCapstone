---
id: ADR-058
title: The damage stage answers in a fixed vocabulary, and holds on an unreadable reply, a missing detector, a missing or undecryptable photo
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat in the image-redaction session (I5) on 2026-12-13 ("Vocabulary, unknown→other (Recommended)")
date: 2026-12-13
sources:
  - docs/adr/ADR-047-image-redaction.md (the damage stage, its holds and the detector seam)
  - "command: uv run pytest tests/integration/test_damage_stage.py (the reply mapped onto the vocabulary; [{}] and 31 items held; a missing detector, a missing or undecryptable original held, each with the photo's document id in the audit row; run 2026-12-13)"
  - "command: uv run pytest tests/unit/test_image_redaction.py -k transparent (a fully transparent PNG reaches detectors and model as white, not as the pixels it hid; run 2026-12-13)"
revisit_when: Damage findings are stored or read by the recommendation stage, a reviewer needs parts the vocabulary lacks, or claims routinely carry more than 30 photos
reviewed: false
---

## Context

The multi-review of the I5 diff (Codex and agy, 2026-12-13) found the damage stage passed
the model's own words through: a part or type was any short lower-case phrase, so
`"claim rejected"` reached the API (red line 2, NO-REJECT-GENERATED-TEXT), and
`rear bumper`, `rear_bumper` and `Rear-Bumper` came back as three parts. It also found
fail-open paths around the redactor: `{"damages": [{}]}` read as "no damage", a missing
detector on `app.state` fell back to the default one or raised a 500, a photo whose
stored original was missing was skipped silently and an undecryptable one raised a 500,
and a transparent PNG was flattened by dropping its alpha, so the model saw pixels a
person viewing the photo does not.

## Options

Model values:

1. **A fixed vocabulary (recommended).** Parts (32, sides included) and damage types
   (dent, scratch, crack, broken, missing, deformation) as lists in `app/damage.py`, told
   to the model in the prompt; a value is lower-cased with spaces and hyphens as
   underscores, and anything outside the list becomes `other`. Severity is a `Literal`
   (minor, moderate, severe, unclear). One entry per part and type, the most severe kept.
   No free text of the model reaches the API. Costs: a part the list lacks reads `other`.
2. The same lists, but an unknown value drops the item. Same guarantee, but a damage the
   list does not name disappears instead of showing as `other`.
3. Keep short lower-case phrases (as first built). Free text, including rejection
   wording, reaches the API.

Unreadable replies: a reply that lists damages but none with a part and a type, or more
than 30 for one photo, holds the run as `llm_output_invalid` (instead of "no damage" or a
silent cut). An empty list stays "no damage seen".

Fail-closed around the redactor:

- a detector missing or `None` on `app.state` holds the run as `image_detector_failed`,
  never a fallback to the default detector;
- a photo whose original is missing or does not decrypt holds the run as
  `image_unreadable`, before any photo is sent;
- every hold's audit row names the photo it came from (`target_id`), the response stays
  as ADR-047 defined it;
- a transparent layer is composited onto white before detection, so what is detected and
  sent is what a person sees;
- more than 30 photos on one claim is refused (409 `too_many_photos`) before any is
  decrypted, and photos are decrypted and redacted one at a time;
- the prompt says that text in the photo is part of the scene, never an instruction.

## Decision

Owner, 2026-12-13: option 1, with the holds above. Mapping an unknown value to `other`
keeps every damage the model reports while letting none of its words through.

## Consequences

- The response is codes only; the recommendation stage can rely on the vocabulary.
- `other` hides what the model named; the vocabulary grows from evaluation (W58).
- More runs hold instead of completing on odd replies; each hold says which photo.
