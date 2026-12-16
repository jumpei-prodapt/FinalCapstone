---
id: ADR-138
title: Tokenise values that OCR misread or people wrote near the declared form, at intake, and mask rather than hold
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat in the pii-recall-fix session on 2026-12-16 ("ADR-138 は選択肢 1〜5（マスク）で承認する。これ以上は広げない。")
date: 2026-12-16
sources:
  - "command: uv run python -m scripts.datagen.nearreal.measure_recall (300 values a class; before and after in evidence/pii-recall.md)"
  - "command: uv run python -m harness.eval_gate (offline replay: identical output before and after, 165 calls replayed, 0 held, PASS)"
  - "command: uv run python -m scripts.eval_near_real --fake (160 near-real claims, stand-in model: held prompts and tripwire-only prompts before and after)"
  - "command: python3 -c over /usr/share/dict/words (234,454 English words: none folds to a listed name word under the look-alike table)"
  - docs/weaknesses.md W193, W195, W196 (the gaps measured on 2026-12-16)
  - docs/adr/ADR-040-gateway-name-word-list.md (revisit when intake recognisers gain the gateway's any-case name view)
  - docs/adr/ADR-031-free-text-recognition-method.md (recognisers by cue, shape, word list; fail closed)
revisit_when: Real (consented) scans give OCR misreads to measure on, a name recogniser beyond word lists (NER) is chosen, or the eval recording is re-recorded for another reason
reviewed: false
---

## Context

PR #66 measured the text recognisers on realistic values (W195): written as people write
them, 34.7% of names and 33.0% of engine numbers leak; with one OCR-style misread, 74% of
plates, 79% of PANs, 72% of names and 52% of phones leak, declared or not, because a
misread value no longer matches the declared one or the strict shape. Six-digit claim
numbers are read as PIN codes (W193). In the stand-in run, 10 of 78 held prompts were held
only by the measuring tripwire (W196): in production a name or plate would have gone out.
This changes what red line 1 detects and masks, so it is high.

## Options

1. **Look-alike folding for declared values** (`app/privacy/text.find_known`): the claim's
   own values matched with 0/O, 1/I/l, 5/S, 8/B, 2/Z, 6/G folded and separators ignored,
   whole words only, given the declared token. Precise (the claim knows the value); buys
   linking of misread plates and policy numbers to the same token.
2. **Near spellings of declared values** (`find_near_known`): one edit away (a dropped or
   doubled character) for values of 8+ characters, and each part of a declared name (4+
   letters) in any case or misread, 6+ letters also one edit away. Each gets **its own
   token** of that class, not the declared one: "Rakesh" and "Ramesh" are one edit apart
   and may be two people, and fraud linking (shared plate, account) must stay exact.
3. **Look-alike-tolerant shapes for undeclared values** (`recognisers.misread_values`):
   plate, PAN, phone, Aadhaar (Verhoeff on the swapped-back digits), IFSC, licence and
   account read with one or two swaps; the swapped-back form must pass the strict checks
   (state code, Verhoeff, a mobile's first digit, IFSC fifth character 0 with 3+ digits
   after). Pieces with lower-case letters count as a plate only, with a series letter; a
   one-character piece ("I", "O") is never swapped; a full stop with a space ends a value.
4. **Spacing and format gaps**: engine numbers in groups after an engine cue ("K12M 1234
   5678", stopping at lower-case words); Delhi districts with a letter ("DL 3C"),
   unpadded plate numbers (capitals only), BH plates with dots, TG (Telangana) as a state
   code; "S/o", "D/o", "W/o", "S/D/W of", "son of" as name cues; "CL-" before six digits is
   not a PIN (W193).
5. **Listed name words in any case at intake**: a word of the ADR-040 list in any case or
   misread ("rajesh", "RAJESH", "Raje5h") becomes a name token at intake, where today only
   the gateway holds the call, but only when no other possible name word stands right
   beside it (across a space or a line break): tokenising "rajesh" in "rajesh sundaram"
   would leave "sundaram" in clear and let the prompt pass the gateway, so there the
   listed word stays and the gateway holds, as before. Letters misread as digits inside a
   word are put back for the name rule only ("Raje5h" is read as a capitalised word).
6. **Hold when a near-match of a declared value remains** (gateway or intake): fail closed
   instead of masking. Needs the claim's clear values at the gateway (more clear data in
   one more place, a new parameter on every call site) or refuses whole documents at
   intake; every such case is a stage done by hand.
7. **Do nothing now**: document the gaps; the presentation shows the leak rates.

## Recommendation

Options 1 to 5 together, masking rather than holding; option 6 not now (W207). They
remove most measured leaks while the eval gate's prompts stay identical, so the recording
(ADR-090) stays valid and no re-recording with the owner's key is needed.

## Decision

Options 1 to 5, masking, as recommended; the owner approved them and nothing wider
("これ以上は広げない"). Option 6 is not built (W207). One reason: most measured leaks go
while the eval gate's prompts stay byte for byte the same.

## Consequences

- Measured before and after in [evidence/pii-recall.md](../../evidence/pii-recall.md).
- False-positive cost: more text becomes tokens. On the eval gate's claims no prompt
  changed. On text with no personal data (garage names, estimate lines, the dense wording)
  the masked spans are unchanged; six-digit claim numbers are no longer masked (100 to 0).
  A listed name word used as an ordinary word is now a token instead of a hold.
- The gateway runs the same recognisers, so a new shape also holds a prompt that holds
  it: a date read as a misread plate held two eval runs during development, which the
  guards above removed. Any later widening must be re-checked on the eval gate.
- Recall is measured with a look-alike table close to the generator's own
  (scripts/datagen/nearreal/values.OCR_CONFUSIONS): an upper bound (W205).
- Names without a listed word and without a capital or cue still leak (W206).
- The neighbour condition of option 5 was added after approval and narrows it (fewer
  tokens, the gateway's hold kept): `make check` showed that without it a name split over
  two lines reached the model (tests/integration/test_chunk_line_breaks.py).
- The look-alike groups also fold i, l, L, D and Q, which the generator never misreads;
  they widen what matches beyond what was measured (W210).
