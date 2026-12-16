---
id: ADR-028
title: Free text is tokenised for every required data class in every channel before it is stored or returned, tested with no declaring field
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat with the PM session on 2026-12-12 ("推奨どおりで承認", option 1); confirmed by the owner in this session the same day
date: 2026-12-12
sources:
  - The assignment PDF, Data Protection and Access Control (data classes; masking validated at every sink; zero leaks); kept locally, read 2026-12-12
  - eval/canaries.json (required_data_classes, 15 classes) and ADR-020
  - docs/weaknesses.md W1 (undeclared values in free text stay clear on main)
  - tests/leakage/test_undeclared_free_text.py
  - "command: make check (on main on 2026-12-12 the claim-form and payment-reason tests find 7 undeclared classes stored and returned in clear)"
revisit_when: A new free-text channel or data class, the leak-rate measurement on generated documents falls short, or recognition costs too much latency at catastrophe volume
---

## Context

Red line 1 says no clear sensitive value reaches storage outside the vault, API
responses, prompts or vectors. Values a form declares are masked wherever they reappear
(app/privacy/text.py), but an Aadhaar number, a PAN, a diagnosis or a UPI id typed into
an email, a transcript, a scan's text, a description or a payment reason is stored and
returned in clear (W1). Which classes the recognisers must find, in which channels, is
the coverage of a red-line control, so the human decides it. How they find them (Presidio,
our own patterns, both) is the implementation's choice and is not decided here.

## Options

1. Every class in `required_data_classes` (15), in every free-text channel: email subject,
   body and sender, transcript, document text (PDF text layer, OCR), claim description,
   payment reason, upload file name. Tested with documents that carry every canary and no
   claim to borrow declared values from, so only recognisers can pass. Strongest; names,
   addresses, diagnoses and engine numbers have no fixed format and are the hard part.
2. Only the classes with a fixed format (phone, email, PAN, Aadhaar, plate, VIN, IFSC,
   UPI, account, policy, licence; 11), and names, addresses and diagnoses masked only when
   a linked claim declares them. Easier to make reliable, but a diagnosis or a third
   party's name in an email would reach the LLM in clear: the rubric caps security at 2/5
   for one such value.
3. Option 1, plus holding back from LLM and vector use any free text in which recognition
   failed or is unsure, until a person clears it (fail closed). Safest, but stalls most
   emails and transcripts, and "unsure" has to be defined per recogniser.

## Recommendation

Option 1, which is what the tests in this change check. If recognition fails on a
document, its text is neither stored nor returned until it succeeds, while the encrypted
original is kept (fail closed, nothing lost; not tested yet). Option 3's hold can be
added later for channels where measured recall stays low.

## Decision

Option 1, approved by the owner on 2026-12-12 (see `approved_in`), as recommended above.

## Consequences

The tests prove that the canaries are caught, not recall on other names, addresses or
diagnoses: an implementation could pass by knowing the canaries. A guard test therefore
fails if a canary value appears in app/ or if the canary file is read outside the LLM
gateway (app/llm/). Recall on other values has to be measured on generated documents (the
leak-rate metric in PLAN.md 7.2) before any claim about it is made. In-house OCR text is
not exercised yet (no OCR engine in the test loop); the PDF text layer stands in for OCR
output. Prompts and vectors do not exist yet: they are built from the stored tokenised text,
and LEAK-LLM-PROMPT and LEAK-VECTOR must feed the same texts (tests/support/free_text.py).

Follow-up decided with the approval (2026-12-12): for values without a fixed format (names,
addresses, diagnoses, engine numbers) the recogniser implementation (I1) masks when in
doubt, preferring over-masking to a miss. I1 also defines "recognition failed" and adds the
fail-closed test.
