---
id: ADR-156
title: Read names in any case by context, and damaged identifiers after their class word, at intake
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
date: 2026-12-16
approved_in: 'Owner in chat in the pii-names-misreads session on 2026-12-17, asked "ADR-156（文脈で名前を読み、類の語の後の壊れた識別子をマスクする）を承認しますか？" after the Fable re-run on 264a005 relayed by the PM (harmless sentences masked 15 of 58 before the fix, 2 after), answered "承認する"; the real-model extraction and coverage quality stays unmeasured'
sources:
  - "command: uv run python -m scripts.datagen.nearreal.measure_recall --out <file> (300 values a class, seed 20261217; before and after in evidence/pii-recall.md section 7)"
  - "command: uv run python -m scripts.datagen.nearreal.measure_names --out <file> (names and identifiers, the official and a held-out sentence set, gateway pass count, over-masking)"
  - "command: uv run python -m harness.eval_gate (offline replay: output identical to main b1b69da)"
  - "command: uv run python -m scripts.eval_near_real --fake (160 near-real claims, stand-in model)"
  - "Fable decision advisor's review and the PM's acceptance check of PR #98, relayed by the PM on 2026-12-16: advice, not approval (quadratic role-word path, over-masking after cues, how the figures are shown)"
  - docs/adr/ADR-138-ocr-misreads-and-near-values.md (options 1 to 5; "これ以上は広げない")
  - docs/adr/ADR-040-gateway-name-word-list.md
  - docs/adr/ADR-031-free-text-recognition-method.md (cue, shape and word-list rules; no NER)
  - docs/weaknesses.md W195, W196, W206 (the gaps this addresses)
revisit_when: A name recogniser beyond rules (NER) is chosen, real consented documents can be measured, or the over-masking measured here hurts extraction in the owner's real-model run
reviewed: false
---

## Context

After ADR-138, undeclared names leaked 27.0% as written and 41.0% with one misread
(`measure_recall`, W195). Almost all of them were names in lower case or ALL CAPS: the name
rules required a capital followed by a lower-case letter, even after a cue such as
"Insured:" or "My brother". A listed name word beside an unlisted one ("rajesh sundaram")
was left in clear on purpose, for the gateway to hold. On the near-real sample 6 prompts
were held only by the measuring tripwire (W196, W206), so in production they would have
been sent. Identifiers that lost one character to a poor scan leaked even right after
their class word: PAN 99.0%, IFSC 69.7%, plate 43.7% (W205). ADR-138 was approved with
"no wider than this", so widening the rules again needs its own decision. It changes what
red line 1 masks, so it is high.

## Options

1. **Names in any case after a cue.** After a title, "my name is", "I am", "this is",
   "I,", a relation ("my brother", "S/o", also as OCR misreads it: "S/|"), a closing
   ("Regards,"), a verb of meeting ("spoke to", "contact", "met") or "reported by", read
   up to five words in any case. A role word ("insured", "driver", "customer") counts in
   any case only as a label: followed by ":" or "-" or "name", or starting its line. In a
   sentence ("the insured bears the cost") only a capitalised name after it is read.
2. **Names before a verb that takes a person** ("manasi gaikwad called twice"): one to
   three name-like words right before called, phoned, rang, told, informed, spoke, asked,
   requested, replied, visited, emailed, messaged, complained. Verbs a document can be the
   subject of ("says", "states", "mentioned") are left out.
3. **A listed name word takes the name-like words beside it** (spaces or a line break):
   "rajesh sundaram" is one name token. This replaces ADR-138's rule that left both words
   for the gateway to hold.
4. **Small shape fixes:** a lower-case initial ("k. Pavithra", not "e.g."); a word with two
   capitals before a lower-case letter ("DSouza"); an unpadded or one-digit-short plate
   written with the state code joined ("MH12 AP 880").
5. **Damaged identifiers after their class word** (`cued_near_values`): after "PAN",
   "IFSC", "Regn No", "Car no.", "Cell", "Account No" and the like, a value of about the
   class's length and mix of letters and digits is that class, even with a character lost
   or misread. Exact values are found by the rules before it.
6. **A statistical name recogniser (NER)**: better on names with no cue, but a new heavy
   dependency, a model licence to check, and weaker on Indian names in lower case without
   training; not possible to evaluate well before the freeze.
7. **Do nothing**: keep the gateway holding what it can, and present the leak rates.

Every rule that reads names in any case stops at an ordinary word: a new list of
ordinary English and claim words, insurers and authorities (`wordlists.ORDINARY_WORDS`,
sharing no word with the name lists), lower-case Hinglish words
(`wordlists.HINGLISH_WORDS`), the function words, the common capitalised words, the
titles, and lower-case words ending in -ing or -ly. Four lower-case words in a row after a
cue are read as a sentence, not a name.

## Recommendation

Options 1 to 5, masking; option 6 after the freeze (W206). Measured on 2026-12-16
(evidence/pii-recall.md section 7):

- undeclared names left in clear (half or more of the letters), on the held-out
  sentences: 24.7% → 3.3% as written, 44.7% → 8.7% with one misread. Names with some
  letters left (also partly masked): 46.3% → 20.0% as written (60 of 300, 50 of them
  partly), 73.3% → 37.0% with one misread. On measure_recall's own sentences: 27.0% →
  0.3% and 41.0% → 5.3%. **The held-out set is not independent**: same author, same
  commit as the rules, and its cues are the rules' cues (W284). It is a second
  development set;
- identifiers with one character dropped, undeclared, on measure_recall's sentences
  (which the cue rule was written against): PAN 99.0% → 0.0%, IFSC 69.7% → 17.7%, plate
  43.7% → 19.0%, phone 14.3% → 3.7%. On the held-out sentences: PAN 99.7% → 0.0%, IFSC
  70.7% → 3.3%, plate 42.3% → 8.3%, phone 11.0% → 9.0% (hardly better, W282);
- near-real sample (stand-in model): held runs 37 → 23. They fell because intake now
  tokenises names the gateway used to hold (rightly), not because fewer runs were held
  by mistake. Prompts held only by the tripwire (sent in production) 6 → 4, and the 4
  left hold a locality that contains a planted name, not a person's name; holding them
  is right;
- the eval gate's output is byte-for-byte the same as on main, so the recording (ADR-090)
  stays valid and no re-recording with the owner's key is needed.

The cost is over-masking (W283). On the held-out name sentences 3.0% of the letters
around a name are now masked (0% before). The 450 texts with no personal data are masked
exactly as before, but they held no cue followed by an unknown word, so they could not
show the largest case: the review's 58 harmless sentences found 15 with ordinary words
masked as a name (main 0), such as "driver ne bola brake fail ho gaya" and "Spoke to
ICICI Lombard". After the fix, re-run by the reviewer on 264a005: 2 of 58, one word each
("bosch" in "contact bosch service workshop", "sai" in "sent to sai motors garage"); its
24 sentences of numbers had nothing new masked, and its 22 cued name sentences lost no
name. A set of 60 such sentences written while fixing has 0 (28 before the fix). A word
missing from the lists is still masked after a cue (W283). **The effect on extraction and coverage quality with a
real model is not measured**; whether to measure it in the sandbox is the owner's call.

## Decision

Accepted by the owner on 2026-12-17 in the pii-names-misreads session, as recommended above:
names in any case by context, and damaged identifiers after their class word, read at intake.
The two harmless words still masked after a cue ("bosch", "sai") stay open in W283, and the
real model's extraction and coverage quality under the wider masking is not measured.

## Consequences

- Fewer prompts are held at the gateway (a stage done by hand) and fewer names reach it.
- An ordinary word missing from the lists is masked when it follows a cue, which can hide
  a word extraction needs (W283). Adding a word only makes masking narrower; the lists
  can never be complete, and code-mixed text (Hinglish) is the likeliest to miss.
- Intake tokenisation changes, so tokenised texts stored before this change differ from
  ones stored after (the vault keeps the clear values; nothing is lost).
- Names with no cue, no listed word and no capital ("{name} parked outside") still leak
  (W206); an IFSC that lost its "0" has no rule (W282).
