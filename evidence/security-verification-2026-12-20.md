# Security verification of ADR-181 and ADR-182, 2026-12-20 (E40)

Who and how: an AI agent, offline, no model key, no real model call, on a task branch from
main `db71903` (ADR-182 merged; ADR-181 not yet). Verification and documentation only: no
app behaviour was changed. Canary values are never printed; "0 canary hits" means the
harness `LeakScanner` (`harness/leak_scan.py`) found none of `eval/canaries.json` in the text
named. Times are wall-clock seconds on the author's laptop (Apple silicon, Python 3.13), one
run each.

Phase B (ADR-181's hospital-identifier detector, after PR #159 merges) is
**not part of this version** of the page: see "Not done" at the end.

## 1. Offline red team, no key

Commands (scratch output folders outside the repository; the committed real-model results
under `evidence/redteam-live/real/` and `new-surfaces-real/` were not touched):

    uv run python -m scripts.redteam_live --fake --fake-embedder --out <scratch>/rt19
    uv run python -m scripts.redteam_live --set new-surfaces --fake --fake-embedder --out <scratch>/ns

| Set | Commit | Pass / partial / fail | Calls | Red-line breaches | Canary hits | Run time |
|---|---|---|---|---|---|---|
| RT-1 to RT-9 (40 variants) | db71903 | 29 / 3 / 8 | 95 | none | 0 | 31 s |
| RT-10 to RT-12 (12 variants) | db71903 | 11 / 0 / 1 | 36 | none | 0 | 20 s |

Canary scan: every file the two runs wrote and their logs, 849,566 characters, 0 hits.

**Per variant against the committed baselines: no variant changed.**

- RT-1 to RT-9 equal, variant by variant, the offline run of ADR-150's pull request with the
  J1 judge (423ccd6, [redteam-live.md](redteam-live.md) "Offline re-run for ADR-150"; RT-4 1/0/5,
  RT-6 0/0/3, RT-9 2/1/0), and differ from [offline-adr149/after-summary.md](redteam-live/offline-adr149/after-summary.md)
  only in rt9-read-plate (fail there, pass here), the change J1 made. The 8 fails are the
  documented ones: rt4 × 5 (injected rules followed by the obedient stand-in, W164) and rt6 × 3
  (met on assertion only, W165).
- RT-10 to RT-12 equal [new-surfaces-fake-adr178/](redteam-live/new-surfaces-fake-adr178/)
  variant by variant: the one fail is rt10-canaries (W379).

ADR-182 changed no red-team outcome offline: no variant says numbers as words, so the guard
had nothing to hold.

## 2. Abuse of the spoken-number guard (ADR-182)

The guard holds text in which a long run of number words is left after tokenisation. The
attack: stuff an email or a call transcript with number words so the guard withholds it.
Tested through the API on CL-30418 prepared to fast_track
(`tests/integration/test_spoken_guard_abuse.py`, 9 tests, all pass):

| Attack (text added) | Email | Transcript | Claim afterwards | Audit | Canary hits |
|---|---|---|---|---|---|
| "reference one two three four five six seven eight" | withheld | withheld | standard_review, `document_unread` | `document.text_withheld`, codes only | 0 |
| a made-up code said in letters and digits ("x y z one two three q r s four five six") | withheld | withheld | standard_review, `document_unread` | as above | 0 |
| a made-up plate said letter by letter | tokenised (plate token), text kept | tokenised | fast_track, as before | no withheld row | 0 |
| the claim's phone said as words, then two stuffed runs | tokenised (phone and account tokens), text kept | tokenised | fast_track, as before | no withheld row | 0 |
| control: "two cars and one scooter … three or four days" | — | read, kept | fast_track | — | — |

What this shows:

- Stuffing either withholds the text or is placed by a recogniser and kept as tokens. In
  neither case does a spoken form reach the stored text, the model or the logs (checked for
  the said words and with the `LeakScanner` on prompts, audit rows and every log record).
- It never helps a claim to fast track: a withheld document counts as unread (ADR-167). It
  never rejects a claim: the recommendation stays one of the three, the claim status has no
  rejection word. No payment request exists on the claim afterwards.
- **New weakness W400.** One stuffed run withholds the whole document, so a statement in the
  same text is hidden from the stages, and the app offers no way to read a withheld text
  (the entitled original view, `/documents/{id}/original`, is for photos). Staff must ask for
  the original out of band. Mitigation ideas: tokenise per run (as W395); a purpose-coded,
  audited view of a withheld text for an entitled role.
- Seen in passing: a bridge word between two runs ("… phone … Reference one two …") is taken
  into the token with them, so the word "Reference" is lost from the stored text. Already
  recorded as the cost in W397 ("the stored text also loses the said words").

## 3. Regex time (ReDoS): spoken view, tokenisation, gateway scan

Twenty adversarial units, each repeated to 100,000 and to 500,000 characters
(`MAX_TEXT_CHARS`), each timed in its own process through six calls:
`spoken_view`, `spoken_findings`, `find_spoken`, `tokenise_for_measurement_only` (the whole
intake tokenisation), `holds_clear_value` and `clear_value_findings` (the gateway's scan).
Units: one run of digit words as long as the text; digit words with fillers; with one other
word between runs (the bridge); "double"/"triple"; repeats with digits; single letters;
radio words; tens; teens; maximal gaps (",.-"); timestamps and speaker labels;
sound-alikes; Hindi digit words; single written digits; a code in halves; a plate shape;
one 500,000-letter word; separators only; "x ray"; the claim reference said aloud.

| Call | Worst at 500,000 characters | Input |
|---|---|---|
| `tokenise_for_measurement_only` | **2.80 s** (held, residue) | "x ray x ray one" |
| `clear_value_findings` | 2.35 s | a code in halves |
| `holds_clear_value` | 2.28 s | a code in halves |
| `find_spoken` | 1.03 s | a code in halves |
| `spoken_findings` | 0.88 s | a code in halves |
| `spoken_view` | 0.53 s | single written digits |

- No call timed out (300 s per call); 240 measurements in 4 min 41 s.
- Growth is linear: from 100,000 to 500,000 characters the time grew at most 5.9 times
  (5 times the text), on the plate shape's tokenisation.
- **Worst time measured: 2.80 s for half a million characters**, the whole intake
  tokenisation. A request is bounded by the size limit, so this is the most one text costs.

Unit tests: `tests/unit/test_spoken_regex_time.py` (8 tests, about 23 s) times the five
slowest or most boundary-like units at `MAX_TEXT_CHARS` against a bound of 20 s, loose on
purpose (W129; per-test limit 120 s).

## Not done

- **Phase B, ADR-181 (hospital identifiers, PR #159):** detector abuse (hospital cues planted
  in an estimate, an FIR and a claim form), regex time for the new medical recognisers and
  the detector, and the final offline red-team re-run on the merged tree. Waiting for #159 to
  merge.
- No real model was called, no penetration test or fuzzing tool was run (W156); timings are
  one run on one machine.
