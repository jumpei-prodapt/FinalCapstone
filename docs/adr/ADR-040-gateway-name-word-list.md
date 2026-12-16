---
id: ADR-040
title: The gateway also holds a call when a common Indian given name or surname appears in any case outside tokens, a second view on names that does not rely on capitals
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat in the I3 llm-gateway session on 2026-12-12 ("リストで止める", as recommended; changing intake recognisers is a separate ADR-031 task)
date: 2026-12-12
sources:
  - docs/weaknesses.md W24 (names in lower case or ALL CAPS without a cue, 80 of 160 missed by the recognisers)
  - docs/adr/ADR-031-free-text-recognition-method.md (names by capitals and cue words; option 3 NER stays the path)
  - docs/adr/ADR-003-llm-gateway-boundary.md (hold on any doubt)
  - "command: uv run python -m tests.integration.gateway_measure --name-check (2026-12-12): list of 153 given names and 78 surnames; held 156 of 160 hard name rows (lower case, ALL CAPS, no cue); overlap with that set's 30 first and 30 last names is 46 words, so the recall is an upper bound; extra holds on legitimate texts 0 of 19 clauses, 0 of 36 tokenised documents, 0 of 47 built prompts"
revisit_when: The accuracy evaluation (PLAN.md 7.2) measures name leaks on varied text, holds from the list exceed what people can clear, intake recognisers gain the same view (ADR-031 change), or a non-English channel arrives
---

## Context

The recognisers find names by capitals and cue words (ADR-031). A name written in lower
case or ALL CAPS without a cue (transcripts, OCR, forms) passes them at intake and would
pass the gateway too if it only re-ran the same rules (W24). The gateway is the last point
before text leaves for OpenAI, so a second view there narrows the gap for prompts and
vectors, even though storage keeps the intake gap.

## Options

1. **A word list of common Indian given names and surnames, any case, outside tokens;
   hold on a hit (recommended).** Tightens ADR-003 without changing its mechanism. Measured:
   156 of 160 hard rows held (upper bound: the list and the test names overlap in 46 of 60
   words), 0 extra holds on 102 legitimate texts. A name outside the list is not caught;
   lower-case place names built from a surname ("patel nagar") are held.
2. No extra check now; keep W24 open until the accuracy evaluation. No new holds, no gain.
3. The same list, but mask hits with a placeholder and continue. Fewer holds, but it
   changes ADR-003's accepted "hold" and the placeholder is not a token, so facts cannot be
   matched across claims.
4. Put the list into the intake recognisers (ADR-031 change). Closes the storage gap too,
   but changes `tokenise_free_text`, which intake (I2) uses; a separate task.

## Decision

Option 1, as the owner approved. The list is `app/privacy/name_words.py`, the count
`app/privacy/scan.listed_name_words`, used only by the gateway (prompts, the response
format, replies and texts to embed). Option 4 is left as a separate task.

## Consequences

- A lower-case or capitalised name from the list now holds the stage with
  `llm_prompt_blocked` (or `vector_input_blocked`, `llm_response_blocked`) and a person
  looks; the text in storage is unchanged.
- Names outside the list still pass where the recognisers miss them; the list is a
  partial view, not recall. The recall number is an upper bound for the reason above.
- The list is ours to maintain; words that are also English or motor words were left out,
  which lowers recall on such names.
- After the review of 2026-12-12 (agy), "bharat" (Bharat Stage, Bharat Benz) and "bose"
  (car audio) were taken out of the list as motor words, which narrows the check for
  those two names; the owner approved this in chat in the I3 session on 2026-12-13
  ("承認する"). The list is now 152 given names and 77 surnames.
  The measurement is unchanged (156 of 160 hard rows, 0 extra holds on 102 texts).
- Extended by ADR-138 (owner, 2026-12-16): intake now tokenises a listed name word in any
  case or misread when no other possible name word stands next to it, so such a name is
  masked before storage, not only held at the gateway.
