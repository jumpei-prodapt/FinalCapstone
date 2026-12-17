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

## 7. Names by context and damaged identifiers (ADR-156, 2026-12-16)

Measured 2026-12-16, offline, no key. Before: main at b1b69da (after ADR-138). After: this
branch (`task/pii-names-misreads`). Files: [pii-recall/adr-156/](pii-recall/adr-156/).
ADR-156 is high; the owner accepted it on 2026-12-17. The numbers below are what it puts on main once PR #98 is merged.

What changed (`app/privacy`):

- names in any case after a cue (a title, "I am", "this is", "I,", a relation such as
  "my brother" or "S/o", also as OCR misreads it: "S/|", a closing, "spoke to",
  "contact", "reported by"); role words ("insured", "customer") only as a label;
- names before a verb that takes a person ("called", "told", "phoned");
- a listed name word takes the name-like words beside it, so "rajesh sundaram" is one
  token (ADR-138 left both words for the gateway to hold);
- a lower-case initial ("k. Pavithra"), "DSouza", plates written "MH12 AP 880";
- after a class word ("PAN", "IFSC", "Regn No", "Cell", "Account No"), a value of about
  the class's length and mix, even with a character lost or misread;
- every rule that reads lower-case words stops at an ordinary word: a new list of
  ordinary English and claim words (`wordlists.ORDINARY_WORDS`), written from general
  English and the claim vocabulary, sharing no word with the name lists (a unit test);
- after the review of 2026-12-16 (Fable advisor and PM, section 7.3): insurers, banks,
  authorities and more past-tense verbs added to that list; lower-case Hinglish words
  (`wordlists.HINGLISH_WORDS`) stop a name too; four lower-case words in a row after a
  cue are a sentence, not a name; a role word's start of line is read back over white
  space only (it re-read the whole line before, section 7.7).

The after figures below are from the code after the review (the working tree committed
as 69d84f3; the JSON files name the commit they were run on, f77832d plus those changes).

### 7.1 Recall per class (`measure_recall`, the same draws as sections 1 to 5)

Leak rate, %. Before is today's main, so the before column equals section 1's after
column. Rows with no change in any column are left out (VIN, Aadhaar, licence, e-mail,
address, UPI, engine and policy numbers: same rates).

| Class | Setting | As written | One look-alike misread | Two misreads | One character dropped |
|---|---|---|---|---|---|
| personal.name | undeclared | 27.0 → **0.3** | 41.0 → **5.3** | 50.7 → **12.3** | 37.7 → **1.3** |
| personal.name | declared | 0.7 → **0.0** | 1.0 → **0.7** | 2.3 → **0.7** | 8.0 → **0.7** |
| personal.pan | undeclared | 0.0 → **0.0** | 7.3 → **0.0** | 20.7 → **0.0** | 99.0 → **0.0** |
| financial.ifsc | undeclared | 0.0 → **0.0** | 12.0 → **3.3** | 17.3 → **4.7** | 69.7 → **17.7** |
| financial.ifsc | declared | 0.0 → **0.0** | 0.0 → **0.0** | 0.0 → **0.0** | 14.0 → **3.7** |
| vehicle.plate | undeclared | 0.0 → **0.0** | 18.3 → **5.7** | 17.7 → **8.3** | 43.7 → **19.0** |
| vehicle.plate | declared | 0.0 → **0.0** | 0.0 → **0.0** | 0.3 → **0.0** | 17.0 → **9.0** |
| personal.phone | undeclared | 0.0 → **0.0** | 0.0 → **0.0** | 2.3 → **0.3** | 14.3 → **3.7** |
| personal.phone | declared | 0.0 → **0.0** | 0.0 → **0.0** | 0.0 → **0.0** | 14.3 → **3.7** |
| financial.account | undeclared | 0.0 → **0.0** | 13.0 → **3.7** | 16.7 → **3.7** | 2.7 → **2.7** |

Undeclared names with any letter left (leaked or partly masked): 50.3% → 17.3% as
written, 68.7% → 37.3% with one misread. Most of what is left partly is a title or an
initial left beside a masked name ("Mr." stays readable on purpose). Whole texts refused:
97 → 90 of 28,800.

These sentences are measure_recall's own, and the rules were written while looking at
examples of them on another seed (777). So the next table is the check.

### 7.2 A held-out sentence set and the gateway (`measure_names`)

`measure_names` draws its own values (seed 20261217, 300 a class) and puts each in two
sentence sets: measure_recall's ("official") and 16 name sentences and 3 to 6 sentences
for each identifier ("held-out", listed in the script). **The held-out set is not
independent** (review, 2026-12-16): it was written by the author of the rules and added
in the same commit as the rules (79161ac), and every cue its name sentences use
("handed over by", "Statement of", "I,", "met", "told by") is one of the rules' cues. No
rule was changed on its results, but it is a second development set, not a check (W284).
The near-real sample below is generated separately. *Sent* counts leaked values whose
tokenised sentence the gateway's own check passes: what would reach the model in
production.

| Undeclared names | Official: leaked (sent) | Held-out: leaked (sent) |
|---|---|---|
| As written | 58 (23) → **0 (0)** | 74 (33) → **10 (10)** |
| One misread | 109 (74) → **14 (13)** | 134 (90) → **26 (25)** |
| Two misreads | 133 (109) → **49 (47)** | 153 (118) → **60 (57)** |
| One character dropped | 105 (71) → **6 (5)** | 120 (74) → **17 (15)** |

Of 300 each. Held-out rates: 24.7% → **3.3%** as written, 44.7% → **8.7%** with one
misread. These count a name as leaked only when half or more of its letters are left in
clear. Names with some letters left (leaked or partly masked) on the held-out set: as
written 139 → **60** of 300 (46.3% → 20.0%; 50 of the 60 partly), with one misread 220 →
**111** (73.3% → 37.0%). Most partly-left names keep a title or initial beside a masked
name. The gap between the two sets (0% against 3.3% as written) shows the tuning to
measure_recall's sentences; it does not show how the rules do on sentences nobody wrote
them for.

| Undeclared identifiers, one character dropped | Official (the rules' own sentences) | Held-out |
|---|---|---|
| PAN | 300 → **0** (100% → 0.0%) | 299 → **0** (99.7% → 0.0%) |
| IFSC | 209 → **56** (69.7% → 18.7%) | 212 → **10** (70.7% → 3.3%) |
| Plate | 117 → **45** (39.0% → 15.0%) | 127 → **25** (42.3% → 8.3%) |
| Phone | 37 → **12** (12.3% → 4.0%) | 33 → **27** (11.0% → 9.0%) |
| Account | 5 → **5** | 8 → **8** |

The identifier rates in 7.1 and the ADR (IFSC 17.7%, plate 19.0%, phone 3.7%) are from
measure_recall's sentences, which the cue rule was written against. On the held-out
sentences phone hardly improves (11.0% → 9.0%: "Phone no", "Mob." with a dropped digit
in a group the rule does not join, W282). Every leaked identifier was also sent: the
gateway has no check of its own for a value the recognisers miss.

### 7.3 Over-masking (the cost)

| Text | Before | After |
|---|---|---|
| Eval gate (`python -m harness.eval_gate`, 165 recorded calls) | PASS, 0 held | **identical output** (compared line by line): same prompts, 0 held, recording valid (ADR-090) |
| No personal data (`measure_names`): garage names, estimate lines, dense wording clauses, claim numbers, wording in lower case and in capitals, estimate lines in capitals, motor phrases in lower, upper and sentence case (11 sets, 450 texts) | 63 texts with a span, 93 spans | **63, 93: the same** |
| No personal data after a cue (`measure_names`, set `after_a_cue`, added after the review): a cue followed by a word not in the lists, such as Hinglish, an insurer, an authority, a verb (60 texts) | main 22894af: 0 texts with a name span | before the review fix (f77832d): **28**; after: **0** |
| Letters outside the value masked, held-out name sentences | 0 of 22,907 (0%) | **698 (3.0%)** |
| Letters outside the value masked, official name sentences | 2,044 of 21,347 (9.6%) | 2,044 (9.6%) |
| Letters outside the value masked, plate sentences (official / held-out) | 1,531 / 24 | 1,618 / 33 |
| Letters outside the value masked, other identifier sentences | — | within 0.1 point of before |

**The 450 texts held no cue followed by an unknown word**, so they could not show the
largest over-masking. The review (Fable advisor, PM) found it with 58 harmless sentences of
its own: main 0, this branch before the fix 15 with words masked as a name ("driver ne
bola brake fail ho gaya" as one five-word name, "Spoke to ICICI Lombard", "my friend
borrowed the car"). The fix added words to the lists and the four-lower-case-words rule,
and the `after_a_cue` set above went from 28 to 0 of 60; but that set was written while
fixing, so 0 is a development figure. The reviewer's own sentences are the check: re-run
on 264a005 (relayed by the PM, 2026-12-16), 2 of 58 still had a word masked, one word each
("bosch" in "contact bosch service workshop for estimate", "sai" in "sent to sai motors
garage for repair"); its 24 sentences of numbers had nothing new masked (as main); its 22
name sentences with a cue lost no name, and "driver ravi kumar ne bola ..." masks "ravi
kumar" only. Words still missing from the lists are masked when they follow a cue (W283):
an open vocabulary cannot be listed in full.

Adding the Hinglish words first to the ordinary list (any case) made misread names leak
more (one misread, held-out 26 → 31): "Ka", "Pe", "SE" in capitals are pieces of a
misread name more often than Hindi words. They now stop a name in lower case only; the
figures above are with that.

The 3.0% on the held-out name sentences is ordinary words beside a name that are not in
the list: on the development seed, "recorded" after "Statement of <name>" and "Ph" on the
line after a signature, as the name's neighbour. They were left as they are, so that the
held-out set stays a check (W283). The 9.6% on the official sentences is the same before
and after ("the same village" read as an address after "resident of").

During development three over-masking cases were found and fixed before this measurement,
none on the held-out set:

- the eval gate held all 106 runs: the system prompt's "call transcripts" was read as
  "call <name>". "call" and "ask" are no longer cues (both are nouns too often).
- the wording: "the insured bears", "the insured's permission". A role word now counts as
  a cue for a lower-case name only as a label (":", "-", "name", or at the start of its
  line).
- the copilot judge's calibration set: "Caller: A stone thrown up". A capital "A" with no
  dot does not start a name.

### 7.4 The near-real sample (160 claims, stand-in model)

`uv run python -m scripts.eval_near_real --fake` on the same `data/near_real` build
(seed 20261216).

| | Before (b1b69da) | After |
|---|---|---|
| Held runs | 37 | **23** (fewer values left for the gateway to hold, see below) |
| Extraction held on the prompt | 12 | **5** |
| Coverage held on the prompt | 22 | **15** |
| Extraction held on an embedding input (W208) | 3 | 3 |
| Held prompts with a listed name word | 16 | **4** |
| Prompts held only by the tripwire (would be sent in production, W196) | 6 (names) | **4 (a locality, not a name)** |
| Calls made | 689 | 709 |
| Planted values sent | 0 | 0 |
| Coverage agreement (stand-in, not a quality figure) | 29 / 160 | 31 / 160 |

**Why held runs fell (37 → 23):** not because fewer runs were held by mistake. The
held runs before were mostly right to be held: a name was in clear and the gateway caught
it. Now intake tokenises more of those names, so the prompt carries a token and the
gateway has nothing to hold. Fewer held runs means fewer stages waiting for a person, not
a gateway that holds less.

**The 4 prompts held only by the tripwire after the change hold no person's name.** They
were traced by shape (a scratch wrapper of the gateway check, nothing committed): 2
documents, each in an extraction and a coverage prompt, are police reports whose place
of occurrence is the Chennai locality "T. Nagar" (OCR read it as `Tt. Nagar`). One planted
name of the sample is an initial and a short given name (shape `A. Aaaa`) that is a
substring of the locality's name, and the tripwire matches values inside words. So, as
far as the tripwire can see, no prompt of the after run would send a person's name in
production (before: 6, all names, section 3). The gateway was right to hold them (a
value that looks like a planted name is in the text); nothing needs fixing there. The
tripwire cannot see a misread name; the held-out figures above cover that case.

### 7.5 OCR text of the near-real scans (`measure_ocr`)

The OCR text is the same before and after (same CER and fields read at every level).
What tokenisation leaves:

| Level | Declared values left in clear, before → after | Undeclared names left, before → after |
|---|---|---|
| L0 | 1 / 200 → **0 / 200** (a plate) | 0 / 30 → 0 / 30 |
| L1 | 0 / 190 → 0 / 190 | 1 / 28 → **0 / 28** |
| L2 | 1 / 57 → 1 / 57 | 3 / 7 → **0 / 7** |
| L3 | 1 / 30 → 1 / 30 | 3 / 10 → **2 / 10** |

### 7.6 Method and limits

- `uv run python -m scripts.datagen.nearreal.measure_recall --out <file>` (seed 20261217).
- `uv run python -m scripts.datagen.nearreal.measure_names --out <file>` (seed 20261217;
  the rules were written looking at examples on seed 777 of the official sentences only).
- `uv run python -m harness.eval_gate` before and after, compared line by line.
- `uv run python -m scripts.eval_near_real --fake` and
  `uv run python -m scripts.datagen.nearreal.measure_ocr` on the same `data/near_real`
  build. Before: a worktree of main at b1b69da, same machine, same day.
- Limits: synthetic values; the held-out sentences have the same author, commit and
  cues as the rules (W284); **the effect of the extra masking on extraction and coverage
  quality with a real model is not measured** (the stand-in answers the same whatever the
  prompt, W283); whether to measure it in the sandbox with a key is the owner's decision;
  the tripwire cannot see misread values.

### 7.7 Speed of `split_values` and `misread_values` (2026-12-16)

A `make check` elsewhere failed `test_long_adversarial_runs_take_linear_time[text8]`
("AB 12 " × 20,000, bound 3.0 s, unchanged). Profiling showed `misread_values` and
`split_values` calling a regex per shape for every join. They now try only the shapes whose
length fits the joined string, read each gap once, keep the answer for a joined string seen
before (bounded cache), and skip starts whose pieces cannot reach seven characters. The
spans are the same: on 100,000 random texts of upper- and lower-case pieces, digits,
look-alikes, state codes and cue words (three seeds), the spans of `split_values`,
`misread_values` and `find_spans` hashed equal before and after; the eval gate's output is
identical.

Seconds for `find_spans`, median of 5 rounds, the three trees run in turn so they share the
load (load average 11 to 13; other sessions were running, so read the columns against each
other, not as absolute figures). main = 22894af; before = this branch at c09a7bb.

| Input (the test's parameters) | main | before | after |
|---|---|---|---|
| `"a-" * 50_000` | 0.863 | 0.926 | 0.301 |
| `"x." * 50_000` | 0.493 | 0.780 | 0.319 |
| `"a" * 100_000 + "@"` | 0.120 | 0.235 | 0.095 |
| `"Abc " * 25_000` | 0.572 | 0.846 | 0.313 |
| `"From:" + " " * 20_000 + "x"` | 0.025 | 0.062 | 0.026 |
| `"No. 1" + ", Abc" * 20_000` | 0.290 | 0.459 | 0.242 |
| `"Flat 1 " + " " * 20_000` | 0.026 | 0.038 | 0.027 |
| `"I live at " * 5_000 + "600020"` | 0.500 | 0.479 | 0.279 |
| `"AB 12 " * 20_000` | 1.990 | 0.877 | 0.398 |

At the 500,000-character intake limit (eight repeated units, two rounds, main and after in
turn, load 9 to 13), one `find_spans` call took 0.7 to 5.6 s on main and 0.8 to 4.5 s
after; for "AB 12 " 3.02 and 5.64 s on main, 1.40 and 3.27 s after. On one text of each
unit after the change, the rules this branch adds took at most 0.45 s (`cued_near_values`,
on "PAN AB12 " repeated) and the name rules at most 0.49 s. That is W285.

Commands: `uv run python -m scripts.datagen.nearreal.time_recognisers --rounds 5` (the
test's inputs) and `... --limit --rounds 2` (500,000 characters), run in a worktree of each
version in turn. The figures above came from the same inputs and timer driven from outside
the trees (the script was added after); the equality check of spans is not in the
repository.

The review of 2026-12-16 found a second slow path, in the name rules: for each role word
("driver", "insured") the rule read the line back to its start to see whether the word
began it, so a long line repeating a role word took quadratic time. It now reads back
over white space only. `find_spans` on "driver is " repeated (50,000 / 100,000 / 200,000
characters, median of 3, load about 5): main 22894af 0.13 / 0.28 / 0.56 s, after 0.14 /
0.28 / 0.60 s (the reviewer measured 0.24 / 0.56 / 1.88 s before the fix). The input is
now a parameter of the timing test (100,000 characters, bound 3.0 s unchanged).
