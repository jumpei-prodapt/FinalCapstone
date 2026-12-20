---
id: ADR-182
title: Numbers and codes said as words in call transcripts are read in a normalised view, tokenised in their original words, and held fail-closed when a long spoken run is left (W322)
importance: high
criteria: [red_line_control, presented_claim]
decided_by: human
status: accepted
date: 2026-12-20
sources:
  - "command: grep -n 'W322' docs/weaknesses.md (372 of 380 spoken numbers and codes in clear in prompts and embedder input)"
  - "evidence/near-real-data.md section 7.2 and docs/adr/ADR-165-near-real-call-transcripts.md (the measurement and its assumption: no inverse text normalisation)"
  - "command: uv run python -m scripts.datagen.nearreal --profile plan-b && uv run python -m scripts.datagen.nearreal.transcripts --manifest <tmp>/m.json (manifest equal to evidence/near-real-data/plan-b/transcripts_manifest.json, checked 2026-12-20)"
  - "command: uv run python -m scripts.datagen.nearreal.transcript_check --out <tmp>/before.json (equal to the committed evidence/near-real-data/plan-b/transcripts.json on main ea88bd3, checked 2026-12-20)"
  - "command: .venv/bin/python -c \"from app.privacy.recognisers import find_spans; print(find_spans('wb 20 hc 5996', []))\" (the existing recognisers find plates, phones, accounts, IFSC and policy numbers once they are written in digits and letters)"
  - "command: uv run python -m scripts.datagen.nearreal.transcript_check --out evidence/near-real-data/plan-b/transcripts_after_adr182.json (after: 0 of 380)"
  - "command: uv run python -m scripts.datagen.nearreal.spoken_check (what the rules add: spans and holds on listed values or elsewhere)"
  - "command: uv run pytest -q tests/unit/test_spoken_numbers.py tests/integration/test_spoken_transcript.py"
revisit_when: Real speech-to-text output (with or without its own number normalisation) is available, intake takes audio, or Hindi number words are modelled
reviewed: false
approved_in: 'Owner in the spoken-numbers session chat on 2026-12-20, answering 「(c) a＋b で承認」 to the options of this record. The independent advisor review relayed by the PM (advice only) recommended (c) with five conditions; the owner did not choose among them, and the agent applied all five as checks (see As built)'
---

## Context

Call transcripts reach intake as text (`kind=transcript`). When the speech-to-text leaves
numbers as words, the claim's phone, plate, policy, account and IFSC arrive as "nine eight
four five double one ..." and "m h one two a b ...". The tokeniser (`app/privacy/free_text`)
and the gateway's scan (`app/privacy/scan.py`) look for digits, and the known-value match
(`find_known`) looks for the declared value's characters, so on the 320 generated plan-B
calls 372 of 380 spoken numbers and codes reach the stored text, the prompts and the
embedder in clear (W322, ADR-165). That is red line 1, and a mock grading capped Security
at 2 of 5 on it. The owner decided on 2026-12-20 to fix it.

## Options

**(a) A normalised view before the recognisers and `find_known` (inverse text
normalisation for matching only).** A new module (`app/privacy/spoken.py`) finds runs of
spoken tokens: digit words (zero to nine, "oh" inside a run), teens and tens ("thirty
nine" = 39), "double" / "triple" + digit, single letters and radio-alphabet words, with
only spaces, hyphens or commas between them. Inside a run, the mishearings the generator
models ("to", "for", "fine", "nein", "hero") count as digits only between two other run
tokens, and a lone "a" between two digits counts as 8. A run is rewritten in the view
(digits joined, letters upper case, a space where letters meet digits) only when it gives
6 or more characters and at least one digit. The existing `find_known`, `find_near_known`
and recognisers then run on the view; a finding is kept only when it overlaps a rewritten
run, and it is mapped back to the original words, so **the original words are what gets
tokenised** (the declared value's token for the claim's own values). The stored text keeps
the transcript's wording with tokens in place of the values. Ordinary text ("one or two
days", "a two wheeler") gives runs too short to rewrite, and a rewritten run is only
tokenised when an existing rule fires on it.
- Buys: the claim's own values match whole, in the declared token (linking and fraud
  checks keep working); new values (a caller's account, an impersonator's mobile) get
  tokens of their class.
- Costs: a second pass over transcripts with spoken runs; no guard when no rule fires
  (a misheard plate, the last 8 digits of a "POL-MTR-..." policy said alone).

**(b) A fail-closed guard.** The same view, used only to check: at intake the self-check
(`residue`) and at the gateway the scan (`holds_clear_value`) also look at the normalised
text outside tokens, and hold it when an existing recogniser or self-check shape fires
inside a spoken run, or when a run holds **7 or more digits said one by one**. Seven:
identifiers said in these calls have 8 or more digits (policy suffix 8, phone 10, account
9 to 18), so a value with one digit lost still trips; dates and amounts are said as
words ("twentieth september", "one lakh forty thousand"), not digit by digit. Written
digits keep their threshold of 9 (`long_digits`).
- Buys: what (a) misses and still looks like an identifier is held, not sent.
- Costs: alone, it would withhold the text of nearly every spoken transcript, since the
  values are never tokenised and almost every call says a phone digit by digit (not
  measured; review F06, W327); with (a), only the calls (a) could not finish.

**(c) Both, (a) then (b).** Recommended.

**(d) Keep W322 open** with the operating condition of ADR-165 (only agent-edited
transcripts or speech-to-text with number normalisation on). No code risk on the last
days; the Security cap stays.

## Expected effect (prototype, measured offline 2026-12-20, not in the repository)

A scratchpad prototype of (a) and (b), patched into `free_text._find`, the intake
self-check and the scan, run through the unchanged `transcript_check` on the 320 calls:

| | Spoken numbers and codes in clear (stored text = prompts = embedder input) | Transcripts kept with no text |
|---|---|---|
| main ea88bd3 | 372 / 380 | 5 |
| (a) | 8 / 380 (policy 4: the 8-digit suffix said alone; plate 4: misheard letters) | 5 |
| (a) + (b) | 4 / 380 (plate 4) | 9 |

Spoken names (0 of 197), written values (1 of 382) and injury text (1 of 22) did not
change. These are prototype numbers; the PR reports the numbers of the code it merges.

## Decision

(c), approved by the owner. The one reason: (a) alone leaves values the rules cannot place
in clear, and (b) alone throws away almost every spoken transcript; together the claim's own
values keep their tokens and what is left is held, which is the fail-closed direction red
line 1 asks for.

## As built (2026-12-20)

Changed from the proposal, after measuring:

- **No list of the generator's mishearings.** The prototype read "nein", "fine", "hero" and
  a lone "a" as digits; those come from the generator's own table
  (`scripts/datagen/nearreal/transcripts.py` MISHEARD), so the built rules keep only common
  sound-alikes ("oh", "to", "too", "for", "won", "ate") between two run tokens, and instead
  take **any one other word** between two halves as a lost part of one number when the
  halves together say 7 or more digits one by one, or give a code of 2 or more letters and 4
  or more digits in 8 or more characters (each half 3 or more). The lost word gives no
  character in the view, so a declared value one edit away still matches (`find_near_known`).
- **The guard carries across** fillers, timestamps and speaker labels, and counts written
  digits in a run that also has a digit said as a word. It holds a run with **7 or more
  digits said one by one, or 8 or more digits in all**, a run of **3 or more letter and digit
  groups**, or **2 groups with 2 or more letters and 4 or more digits** (a plate said in two
  parts), and any run where an existing recogniser finds a value. Both digit thresholds are
  kept: on the generated calls the stricter pair adds no hold over 7 alone, and a date said
  in pairs ("twelve twelve twenty twenty five") is held (a false positive, W396).
- **The vault keeps the value as written** (digits and capitals), not the words, so a value
  said and heard right gets the same token as when written: cross-claim linking sees one
  account. A misheard value gets its own token (W397).
- **The claim's own values as a caller says them**: a phone without its country code, and a
  policy number's last group of 6 or more digits said alone ("POL-MTR-12345678" said as
  "one two three ..."), keep the declared token.
- **The system's claim reference said aloud** ("c l eight zero ...", a letter maybe said
  twice) is never rewritten: it is no personal data, and the PIN rule read its six digits
  as an address (18 false tokens on the generated calls before this exception).
- Also read: Hindi digit words ("ek", "do", ... "nau"), and seven or more single digits
  written one by one ("9 8 1 2 ...").

Code: `app/privacy/spoken.py` (new); `app/privacy/free_text.py` (`_find` adds the spoken
findings, `_plan` adds the spoken self-check, `_Found.value`); `app/privacy/scan.py`
(`_findings_in`). `recognisers.py` is unchanged.

The advisor's five conditions, applied as checks: (1) the eval-gate and demo texts give no
spoken run, and every eval document tokenises byte for byte as without the rules
(`tests/unit/test_spoken_numbers.py`); (2) a hand-written set of 22 cases not made by the
generator; (3) the stronger guard above; (4) W397; (5) the stop rule: the eval gate and
`make demo-check` did not move (below).

## Consequences

Measured offline on 2026-12-20 (evidence/near-real-data.md section 7.2, "After ADR-182"):

- Spoken numbers and codes in clear on the 320 generated calls: **0 of 380** in the stored
  text, the prompts and the embedder input (was 372); spoken names 0 of 197, written values
  1 of 382 and injury text 1 of 22, unchanged.
- Transcripts stored with no text: **12 of 320** (was 5). The 7 newly withheld hold 17 runs,
  each on a value the ground truth lists (misheard phones and plates no rule places); no
  run was held, and no span tokenised, elsewhere. Extraction facts reaching a prompt: 829
  of 866 (was 854): the price of failing closed (W395).
- Hand-written set (22 cases): 18 caught, 1 held (a date said in pairs), 3 ordinary texts
  untouched; the gateway holds each of the 19 identifier texts when not tokenised.
- Unchanged: offline eval gate 0.971 / 0.887 / 1.000 with 0 leaks (165 recorded calls
  replayed); `make demo-check` 103/103; agent-edited transcripts tokenise as before (0 of
  128 changed).
- Left open: the data are generated, with no real audio or speech-to-text, so 0 of 380 is
  not a real-call leak rate; the thresholds were set on these calls (W396); number words
  outside digits ("hundred", Hindi tens), other scripts and languages (W398).
