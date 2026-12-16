# PII recall fix: before and after (ADR-138, ADR-139)

Measured 2026-12-16 on synthetic values made realistic (ADR-135), offline, no key, no
network. Counts and rates only; no value is written here or in the JSON files beside it.
The before numbers are the code of PR #66 (commit caab5fd); the after numbers are this
branch's working tree as committed in this PR.

Files: [pii-recall/](pii-recall/)

- `recall-before.json`, `recall-after.json`: `measure_recall`, 300 values a class
- `ocr-after.json`: `measure_ocr` on the near-real scans (the before is
  [near-real-data/ocr.json](near-real-data/ocr.json))
- `near-real-fake-before.json`, `near-real-fake-after.json`: `scripts/eval_near_real.py
  --fake` on the 160 near-real claims, stand-in model

## 1. Recall per class (leak rate, %)

"Leaked" means half or more of the value's letters and digits stay in clear, which is
what reaches a prompt. *Undeclared*: the claim does not know the value. *Declared*: the
claim form holds it, as intake knows a claim's own values.

The spellings are as follows:

- *as written*: how a person writes it (case, spacing, separators)
- *one* and *two misreads*: OCR-style look-alike swaps or a space moved
  (`values.ocr_noised`)
- *one character dropped*: one letter or digit left out. It is drawn from a separate
  random stream added in this PR, so the other columns use the same draws as before. It
  is a misread outside the look-alike table the fix folds.

| Class | Setting | As written | One look-alike misread | Two misreads | One character dropped |
|---|---|---|---|---|---|
| financial.account | undeclared | 0.0 → **0.0** | 26.0 → **13.0** | 41.0 → **16.7** | 2.7 → **2.7** |
| financial.account | declared | 0.0 → **0.0** | 26.0 → **0.0** | 40.7 → **0.0** | 2.7 → **0.0** |
| financial.ifsc | undeclared | 0.0 → **0.0** | 37.0 → **12.0** | 50.7 → **17.3** | 100.0 → **69.7** |
| financial.ifsc | declared | 0.0 → **0.0** | 33.0 → **0.0** | 50.0 → **0.0** | 99.7 → **14.0** |
| financial.upi | undeclared | 0.0 → **0.0** | 4.0 → **4.0** | 12.3 → **8.0** | 0.3 → **0.3** |
| personal.aadhaar | undeclared | 0.0 → **0.0** | 38.0 → **0.0** | 61.3 → **0.7** | 0.0 → **0.0** |
| personal.address | undeclared | 0.3 → **0.3** | 16.3 → **16.3** | 24.3 → **23.7** | 6.3 → **6.3** |
| personal.address | declared | 0.0 → **0.0** | 14.0 → **1.7** | 23.7 → **4.3** | 6.3 → **2.7** |
| personal.email | undeclared | 0.0 → **0.0** | 4.0 → **2.7** | 5.7 → **4.3** | 0.0 → **0.0** |
| personal.email | declared | 0.0 → **0.0** | 4.0 → **0.0** | 5.7 → **0.0** | 0.0 → **0.0** |
| personal.licence | undeclared | 0.0 → **0.0** | 23.0 → **0.0** | 50.7 → **2.3** | 4.0 → **4.0** |
| personal.licence | declared | 0.0 → **0.0** | 23.0 → **0.0** | 50.7 → **0.0** | 4.0 → **0.0** |
| personal.name | undeclared | 34.7 → **27.0** | 71.7 → **41.0** | 67.7 → **50.7** | 39.3 → **37.7** |
| personal.name | declared | 2.7 → **0.7** | 41.0 → **1.0** | 37.0 → **2.3** | 38.3 → **8.0** |
| personal.pan | undeclared | 0.0 → **0.0** | 79.3 → **7.3** | 80.3 → **20.7** | 100.0 → **99.0** |
| personal.phone | undeclared | 0.0 → **0.0** | 52.3 → **0.0** | 78.0 → **2.3** | 14.3 → **14.3** |
| personal.phone | declared | 0.0 → **0.0** | 52.3 → **0.0** | 77.0 → **0.0** | 14.3 → **14.3** |
| policy.number | undeclared | 2.7 → **2.7** | 10.7 → **7.0** | 22.3 → **9.7** | 5.0 → **5.0** |
| policy.number | declared | 0.0 → **0.0** | 6.3 → **0.0** | 21.7 → **0.0** | 5.0 → **0.7** |
| vehicle.engine | undeclared | 33.0 → **0.7** | 41.7 → **9.7** | 50.3 → **20.7** | 33.0 → **6.7** |
| vehicle.plate | undeclared | 5.7 → **0.0** | 74.0 → **18.3** | 80.7 → **17.7** | 68.0 → **43.7** |
| vehicle.plate | declared | 0.7 → **0.0** | 67.0 → **0.0** | 77.0 → **0.3** | 68.0 → **17.0** |
| vehicle.vin | undeclared | 0.0 → **0.0** | 0.0 → **0.0** | 0.0 → **0.0** | 0.0 → **0.0** |
| vehicle.vin | declared | 0.0 → **0.0** | 0.0 → **0.0** | 0.0 → **0.0** | 0.0 → **0.0** |

Totals: of 28,800 classifications, 482 refused the whole text before (the self-check found
a shape the rules missed: fail closed) and 97 after; a refusal is a document held at
intake.

What is left, by cause:

- **Undeclared names** (27.0% as written, 41.0% with one misread) are of two kinds:
  - Names with no word of the ADR-040 list, in lower case or ALL CAPS, with no cue (W206).
  - Names whose listed word intake leaves on purpose. A listed word is tokenised only when
    no other possible name word stands right beside it. In "rajesh sundaram", tokenising
    "rajesh" would leave "sundaram" in clear and let the prompt pass the gateway, so the
    listed word stays and the gateway holds the call (ADR-040).

  `make check` caught this case (`tests/integration/test_chunk_line_breaks.py`, a name
  split over two lines). The rule was narrowed before this PR. Counted at the gateway
  (`holds_clear_value` on the tokenised text, same draws), undeclared names leaked **and
  passed by the gateway**, so sent in production, are:

  | Spelling | Before | After |
  |---|---|---|
  | As written | 25 / 300 (8.3%) | 23 / 300 (7.7%) |
  | One misread | 130 / 300 (43.3%) | 79 / 300 (26.3%) |
  | Two misreads | 142 / 300 (47.3%) | 114 / 300 (38.0%) |

  Leaked names the gateway holds instead fell from 79 to 58 (as written) and from 85 to
  44 (one misread).
- **A dropped character in a strict shape** (PAN 99.0%, IFSC 69.7%, plate 43.7%
  undeclared): a nine-character PAN is no PAN shape; only declared values have a one-edit
  match (W205, W207).
- **Undeclared plates with a misread** (18.3%): a misread in the state code, or two in
  one group.
- **Phones declared, any letter left 13.3%** (partly masked, not leaked): all 40 are the
  `zero_prefix` form, `0` and ten digits. The declared match covers the ten digits; the
  leading `0` stays in clear, since the recognisers see the declared range as blank. The
  `0` alone identifies no one. Dropped-digit phones (14.3%) are not caught: the one-edit
  match compares with the whole declared value, `+91` included (W207).

## 2. False-positive cost

| Text | Before | After |
|---|---|---|
| Eval gate (`python -m harness.eval_gate`, 165 recorded calls) | PASS, 0 held | **identical output**: same prompts, same metrics, 0 held, recording still valid (ADR-090) |
| Garage names (24 texts), with any span | 12 | 12 |
| Estimate lines (44), with any span | 14 | 14 |
| Dense wording clauses (31), with any span | 6 | 6 |
| Claim numbers `CL-` + 5 digits (100), masked | 0 | 0 |
| Claim numbers `CL-` + 6 digits (100), masked as address (W193) | 100 | **0** |
| English words (234,454, `/usr/share/dict/words`) that fold to a listed name word | n/a | 0 |

During development, three guards came from false positives found on the eval gate. Before
them, 16 prompts changed and 22 runs were held:

- lower-case pieces are read as a plate only ("Jan 2026 to 31" was an IFSC);
- one-character pieces are never swapped (a sentence-initial "I");
- a full stop with a space ends a value.

A later date read as a plate held 2 runs. A series letter is now required for lower-case
plates, which removed it.

## 3. The near-real sample (160 claims, stand-in model)

| | Before | After |
|---|---|---|
| Extraction held before any call | 34 | 15 (12 prompt, 3 embedding input) |
| Coverage held before any call | 44 | 22 |
| Held runs | 78 | 37 |
| Tripwire hits in held prompts (sample names and plates, by class) | 45 (43 names, 2 plates) | 8 (names) |
| Of the held prompts, those the gateway's own check passed (would have been sent in production, W196) | 10 (8 names, 2 plates) | **6 (names)** |
| Calls made | 617 | 689 |
| Planted values sent | 0 | 0 |
| Coverage agreement (stand-in, not a quality figure) | 25 / 160 | 29 / 160 |

Two new kinds of result appear after the fix:

- **The 6 prompts the tripwire alone held** show 3 distinct contexts, each in 2 prompts.
  All are other people's names (not the claimant's) on OCR text of scans, with no listed
  word. Seen by shape only (letters as a/A):
  - a relation cue misread as `a/|` (an `S/o` whose `o` read as a bar, most likely), so
    the new cue does not fire, followed by a name shaped `AAaaa Aaaa`. The name rule needs
    a capital then a lower-case letter, which the first word does not have.
  - an initial in lower case (`a. Aaaa`), so the initials rule does not fire.
  - an initial glued to the letter before it and the surname glued to the letter after
    it. There is no word edge, so no name rule fires.

  W206 records these.
- **3 extraction runs are now held on an embedding input** (`vector_input_blocked`). They
  were held earlier on the prompt before, so this is not new exposure. The cause was
  looked at on an intermediate run of this branch, which had 4 such holds, before the
  listed-word rule was narrowed. By shape, each
  chunk ends in two to four capitalised words after a `;`. The cut most likely falls
  inside a business name: on the whole page the business rule (ADR-094) leaves the name
  readable, and once the suffix ("Motors") is in the next chunk, the name rule masks the
  words. In the gateway's check those words are a clear name. This is inferred from shapes
  and not confirmed against the text (W208).

## 4. OCR on the near-real scans (ADR-139)

The OCR text is unchanged: the character error rate and the printed fields read are the
same as in [near-real-data/ocr.json](near-real-data/ocr.json), and 9 of 9 sampled images
read byte for byte the same with and without the TSV renderer.

| Level | CER | Fields read | Mean confidence | Documents below 0.8 | Declared values left in clear, before → after | Undeclared names left, before → after |
|---|---|---|---|---|---|---|
| L0 | 0.004 | 0.967 | 0.931 | 0 / 72 | 8 / 191 → 1 / 200 | 9 / 27 → 0 / 30 |
| L1 | 0.038 | 0.957 | 0.901 | 1 / 70 | 17 / 187 → 0 / 190 | 10 / 27 → 1 / 28 |
| L2 | 0.552 | 0.242 | 0.838 | **11 / 69** | 5 / 57 → 1 / 57 | 3 / 7 → 3 / 7 |
| L3 | 0.592 | 0.129 | 0.582 | 68 / 69 | 4 / 30 → 1 / 30 | 3 / 10 → 3 / 10 |

(A document counts as below when its lowest page is; "read_by_ocr" denominators differ a
little because tokenisation refusals fell from 7 to 3 documents. "Undeclared names left"
counts tokenisation only: a name left beside a listed word is held by the gateway.)

The 0.8 rule of ADR-041 now fires, on almost every L3 document. It catches only 11 of 69
L2 documents. Those lose the half of the page under a spine shadow, and the words that
are read are read confidently (W209).

## 5. Method

- `uv run python -m scripts.datagen.nearreal.measure_recall --out <file>`.
  - Each value goes in one sentence through the real pipeline. Since this PR, it is
    counted on the ranges that tokenisation actually replaces
    (`free_text.ranges_for_measurement_only`).
  - PR #66 recomputed the ranges from `find_known` and `find_spans` on the unblanked text.
    Re-measured on the baseline, that gives the same leak rates for every class. The one
    difference is phones as written: a `+91` or `0` before a declared number was counted
    as covered, though it stays in clear (`any_left` 0% → 13.3% on the baseline, too).
- The before run used commit caab5fd with a measurement shim of the same ranges
  (scratch copy, not committed).
- `uv run python -m harness.eval_gate` before and after: the outputs are compared line by
  line.
- `uv run python -m scripts.eval_near_real --fake` before and after on the same
  `data/near_real` build (seed 20261216). The near-real values stay in `data/`
  (git-ignored).
- `uv run python -m scripts.datagen.nearreal.measure_ocr`.

## 6. Limits

- The look-alike table the fix folds is close to the generator's own
  (`values.OCR_CONFUSIONS`): the misread columns are an upper bound. The dropped-character
  column shows a misread outside the table (W205).
- Synthetic values and simulated scans, not real documents (ADR-135).
- The stand-in model answers the same whatever the prompt. Hold counts are real, but
  quality figures are not.
- The tripwire knows the sample's values in any spacing or case, not misread ones. A
  prompt with a misread value that the recognisers miss is counted by neither.
