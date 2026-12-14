---
id: ADR-094
title: The recognisers leave motor-trade business names and listed places readable, and a cued address without a PIN code ends at a new clause
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat in the fix-w96-recognisers session on 2026-12-14 ("案1で承認", option 1 as recommended)
date: 2026-12-14
sources:
  - docs/weaknesses.md W96 (10 of 31 eval claims held as vector_input_blocked in a dry run)
  - docs/adr/ADR-031-free-text-recognition-method.md (names by capitals and cue words; over-masking of place and garage names noted)
  - docs/adr/ADR-040-gateway-name-word-list.md (the gateway's listed-name-word check, unchanged here)
  - "command: uv run python -m tests.integration.eval_dry_run -v (2026-12-14; a stand-in model that answers {facts: [], results: []}, no key). Before, on origin/main 713a435 (git archive, same script): extraction held 10 of 31 claims, all vector_input_blocked (personal.name 9: Velachery 5, Adyar 3, Guindy 1; personal.address 1: 'and my licence is'); gate line 'held runs (extraction or coverage) 38'. After: extraction held 0 of 31; gate line 28, all coverage runs held llm_output_invalid because the stand-in's empty reply is not a coverage answer (28 before too). Garage names in clear in extraction prompts 0 of 62 before, 41 of 62 after. The gate's leak check found 0 of 1042 texts before and after; it looks for the canaries only, so it says nothing about other names or addresses (the unit tests check those). Re-measured with the same numbers after the multi-review fixes"
  - "command: uv run python -m tests.integration.recogniser_measure (2026-12-14): recall per class unchanged before and after; over-masking 26 to 2 of 791 words (the three eval garage names no longer masked)"
  - "multi-review (Codex and agy) of 2026-12-14: Codex reproduced bypasses of the first draft (a cue word taken into the business name, the next field's label read as a suffix, an initial or a declared name before the business, listed places after a name cue, an address cut at 'and the' or 'and I'); each is now a regression case in tests/unit/test_recognisers_w96.py and the rules below are narrowed to close it"
revisit_when: A garage or place name outside the lists is over-masked in real documents, a person's name is found kept as a business name, the recognisers move to an NER model (ADR-031 option 3), or a non-Chennai region's documents arrive
---

## Context

The eval dry run (W96) held the whole extraction run of 10 of 31 claims. Three causes,
all in the recognisers (`app/privacy/recognisers.py`), which both intake tokenisation and
the gateway's check (`app/privacy/scan.py`) run:

1. A garage name is a run of capitalised words, so intake tokenises it as `personal.name`:
   "Sample Auto Works" whole, "Synthetic" of "Synthetic Motors" ("Motors" is a common
   word). `garage_name` is an extracted field in 41 of 48 extraction cases, so it can never
   be right while the name is a token.
2. Extraction chunks join a page's lines with spaces. "Velachery" alone on its line
   passes intake, but in the chunk "Velachery Date of accident" is a two-word capitalised
   run; "Date" is common and trimmed, so the gateway reads "Velachery" as a name and holds.
3. In "I live at <address token> and my licence is <token>.", the gateway sees the cue
   "I live at" followed by blanks; with no PIN code the cued address runs to the end of the
   clause, so "and my licence is" is read as an address.

Any change here is a red-line-1 control: a rule that keeps text readable can keep a real
name or address readable too.

## Options

1. **Narrow rules in the recognisers (recommended).**
   - Business names: one to three capitalised words and a motor-trade suffix (Motors,
     Auto Works, Body Shop, Garage, Service Centre, ...; `BUSINESS_SUFFIXES`) are claimed
     as an organisation just before the name rule, so the name rule cannot take them.
     Earlier rules (addresses, values, phones) still take anything inside. Fail closed, so
     the name rule keeps the words, when a capitalised word or an initial comes right
     before the run; a head word, split into letters as the gateway does, is a title (Mr,
     Sri, ...) or a listed given name or surname (ADR-040 list); the suffix is followed by
     a colon (the next field's label, "Garage:"); a name cue with its value ("Driver Ravi
     Teja Garage", "Regards ...") or a sender's display name overlaps it; or it touches or
     follows a value already taken (a declared name, or a token in the gateway's view).
   - Places: Chennai localities and Indian cities that are never part of a person's name
     (`PLACE_NAMES`) count as common words in a run of capitalised words with no cue only,
     like car makes and months there. After a name cue or an initial they are still names
     ("Driver: Thane"). Places that are names too (Anna, Ashok, Besant, Salem) are left out;
     a test keeps the list apart from the name lists.
   - Address cue: a cued address that finds no PIN code on its line ends where "and" or
     "but" is followed by "my" or "our" ("and my licence is"), unless an address word
     (street words, floor, unit, near, ...) follows in the clause. "and the", "and I" do not
     end it: landmarks and Roman-numbered roads hold them.
   Measured: extraction held 10 to 0 of 31; garage names readable in 41 of 62 extraction
   prompts; recall per class unchanged. Cost: a person's name used as a business name
   ("Ravi Teja Motors", both words unlisted, nothing before it) is kept readable unless the
   claim declares it (declared values are tokenised first); a place outside the list is
   still over-masked next to a capitalised word (W98, W99).
2. **Any capitalised word after "<business>, " is a place, no place list.** Covers every
   locality, but a person's name written after a business ("Sample Auto Works, Ravi") is
   kept readable. Wider false-negative surface than option 1 for the same eval result.
3. **Keep line breaks in extraction chunks** (`app/vectors.py`, `app/extraction.py`).
   Removes cause 2 at its root, but changes chunking and every embedding and prompt
   (re-record), and leaves causes 1 and 3. Outside the privacy package this task may touch.
4. **No change; let the eval count the holds.** Extraction accuracy stays below the 90%
   threshold whatever the model does, and garage names stay tokens.

## Decision

Option 1, approved by the owner. It fixes all three causes with rules that each name what
they keep readable, and each falls back to today's over-masking when in doubt.

## Consequences

The eval's garage names and places reach the model and the vectors in clear, which they
must for `garage_name` and `location` to be scored. Two new weak spots are recorded: W98
(a person's name used as a business name with no listed word and not declared is kept
readable) and W99 (places outside the list, and business names with other suffixes, are
still over-masked). Any change to intake tokenisation makes the eval recording stale
(ADR-090); this change lands before the first recording.
