---
id: ADR-046
title: Photos reach the model only as redacted images passed to the one LLM gateway, for the damage stage only
importance: high
criteria: [red_line_control, spec_change]
decided_by: human
status: accepted
approved_in: Owner in chat in the spec-image-fraud session (S4) on 2026-12-13 ("images= argument (Recommended)")
date: 2026-12-13
sources:
  - docs/adr/ADR-003-llm-gateway-boundary.md (one exit; the transport interface is spec; message content is text)
  - AGENTS.md red line 1 ("Photos reach a model only blurred and without Exif")
  - PLAN.md 2.1 (photos, thumbnails and Exif kept apart; only blurred, Exif-free images go to a model) and 2.2 (damage classification from blurred photos)
  - tests/support/llm.py (FakeLLM records `images`), tests/leakage/test_image_blur.py
  - https://platform.openai.com/docs/guides/images-vision (images as base64 data URLs in a content part; checked 2026-12-13)
revisit_when: A second stage needs images (document pages as images, say), or the provider's API needs images in another form than one the transport can build from JPEG bytes
---

## Context

The damage stage (PLAN.md 2.2) classifies damage from photos, but the gateway of ADR-003
sends text only: `messages` content is a string. Red line 1 allows a photo to reach a
model only blurred and without Exif, and ADR-003 allows one exit only. So the image path
has to be added to the gateway, and the tests need to see the exact bytes that would
leave. ADR-003 says its transport interface is spec, so this changes an accepted high
decision.

## Options

1. **An `images` argument next to the messages (recommended).** `gateway.complete(*,
   purpose, messages, response_format=None, images=None)`; the transport gets
   `images: list[bytes] | None`, JPEG bytes. The gateway accepts only the redactor's
   output type and only for `purpose="damage"`. Text checks are unchanged. The transport
   builds the provider's format (a base64 data URL in a content part for OpenAI).
2. OpenAI content parts inside `messages` (`image_url` with a data URL). Matches the wire
   format, but content stops being a string, every text check must learn to skip parts,
   and the tests depend on OpenAI's format.
3. A second module for vision calls. Simple, but two exits to the model.

## Decision

Option 1 (owner, 2026-12-13). In detail:

- `app.state.llm_gateway.complete(*, purpose, messages, response_format=None,
  images=None) -> str`. `images` is a sequence of the redactor's output
  (`app.imaging.RedactedImage`, ADR-047); anything else (bytes, a PIL image, a path) is
  refused with `LLMHeld(reason="image_not_redacted")` before the transport is called, and
  so is any image on a purpose other than `damage`.
- The transport: `complete(*, purpose, model, messages, response_format=None,
  images=None) -> str`, where `images` is a list of JPEG bytes with no Exif, XMP or
  comment. A text-only call passes no `images` (or `None`), so transports and callers that
  predate this keep working; `FakeLLM` takes the keyword with a default and records it
  (`LLMCall.images`, `FakeLLM.images_sent()`), so I4's tests are unchanged.
- The text of a damage call (instructions, task) is checked as any other prompt. The
  images are not scanned by the gateway: their safety comes from the redactor, which is
  the only producer of the type the gateway accepts (ADR-047).
- New reason code: `image_not_redacted`. The others of ADR-003 are unchanged.

## Consequences

- One exit still: the tests read every image that would have left from the fake
  transport, as they read prompts.
- The type check is a code-level guarantee, not a scan: code inside `app/` could build a
  `RedactedImage` by hand. The architecture guard should allow its construction only in
  `app/imaging` (follow-up for the implementation task, or a later spec).
- ADR-003 stays accepted; its transport interface is extended by this decision (noted in
  ADR-003).
- Image tokens cost money per call; the cost model (PLAN.md 9) must add them.
