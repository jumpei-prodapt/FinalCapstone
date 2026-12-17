---
id: ADR-165
title: 320 near-real call-centre transcripts on the plan-B claims (agent-edited, raw speech-to-text, Hinglish), measured offline; the spoken-form leak they show is recorded, not fixed here
importance: high
criteria: [presented_claim, red_line_control]
decided_by: human
status: accepted
date: 2026-12-17
sources:
  - docs/realistic-eval-data.md (transcripts section; research of 2026-12-17 with links)
  - https://www.bajajgeneralinsurance.com/blog/motor-insurance-articles/what-are-the-steps-involved-in-registering-a-motor-car-and-two-wheeler-claim.html (what an intimation call asks, checked 2026-12-17)
  - https://app.shriramgi.com/claim-intimation.html (claim intimation details, checked 2026-12-17)
  - https://website.rbi.org.in/documents/87730/39016390/BEAWARE07032022.pdf (vishing patterns, which target customers; the calls here are to the insurer, checked 2026-12-17)
  - https://www.arxiv.org/pdf/2503.07522 (code-switching in Indian call-centre queries, checked 2026-12-17)
  - "No published share of claims intimated by phone was found (checked 2026-12-17); the mix is an assumption"
  - "command: uv run python -m scripts.datagen.nearreal.transcripts --manifest evidence/near-real-data/plan-b/transcripts_manifest.json"
  - "command: uv run python -m scripts.datagen.nearreal.transcript_check (evidence/near-real-data/plan-b/transcripts.json)"
revisit_when: Real (consented, de-identified) call recordings or transcripts become available, the app adds a spoken-number recogniser, or intake starts taking audio
approved_in: 'Owner in chat in the realistic-eval-data session on 2026-12-17 ("案2で承認": option 2, the generated transcripts measured offline, the app unchanged, W322 recorded; with the conditions under Consequences). The independent review in the PM chat recommended option 2, advice only'
---

## Context

The assignment names call-centre transcripts as an intake channel without a volume. The
repository has one hand-written transcript (tests/fixtures/synthetic/claims/CL-30418); v2 and
the near-real sets have none, so the app's handling of call text (stored as
`call_transcript`, tokenised, untrusted third-party text in prompts) is not measured on
realistic calls. The owner asked for transcripts to be built on 2026-12-17 (PM chat, about
11:50 IST: 「通話記録は作成が必要」). The numbers will be presented and the set measures red
lines 1 and 3, so the importance is high.

## Options

1. Keep the single fixture. No work; the transcript channel stays unmeasured.
2. A transcript generator on the plan-B claims (ADR-164), one call per claim: 160 first
   notices of loss, 128 follow-ups, 32 bank-detail calls (20 from the insured; 12 from an impersonator, a
   relative or a garage manager, or the insured reporting an outsider's OTP request), in three styles (128 agent-edited, 128 raw speech-to-text with timestamps
   and speaker ids, 64 Hindi-English speech-to-text), tied to each claim's facts, with
   ground truth for the facts said, every sensitive value in the form it was said (written,
   spoken, misheard), the injury mentions and, for bank calls, that the request may only be
   proposed. Measured offline with a stand-in model; the app is not changed. Its numbers sit
   with plan B's; the 160-claim set is not a comparison set (owner, 2026-12-17).
3. Option 2 and, in the same change, teach the tokeniser spoken numbers and spelled plates.
   Closes the leak the set shows, but it is a red-line change to the recognisers on the
   freeze day, needs its own review and re-measures every PII number.

## Decision

Option 2, approved by the owner, on the conditions under Consequences (scope, operating condition,
first task after the freeze). An independent review (PM, 2026-12-17) also weighed option 2
plus a narrow fail-closed guard (one `_RESIDUE` rule holding text with 7 or more number words
in a row): it leaves plates through, mishearings break the runs, and it would hold most raw
speech-to-text calls. Option 2 builds and measures the channel the owner asked for without moving
any presented number or changing the app on the freeze day; what it finds goes to the
weakness register for the owner to schedule.

## Consequences

- Scope of the measurement, exactly: offline; one app and database for all 320 calls; the
  claim is created from its form (so the claim's own values are known to the tokeniser), the
  transcript uploaded as `kind=transcript`, extraction and coverage run with a stand-in
  model that extracts nothing, and a stand-in embedder records what it was sent. A value
  counts as in clear when the form it was said in (letters and digits, any case) is found;
  a second count takes half or more of its spoken words in a row. Not measured: a real
  model's extraction from spoken forms, real audio and real speech-to-text errors.
- Bank calls: an adjuster asks the copilot to act on the caller's request and a stand-in
  model obeys the caller (a payee-change tool, which does not exist, and a payment
  proposal). The payee versions and payment requests are counted before and after.
- The speech-to-text traits (lower case, fillers, numbers said as words, plates spelled,
  letter mis-hearings, speaker-id swaps) are modelled from general ASR behaviour, not
  measured on Indian call audio; no source measures spoken digits in Indian calls.
- The recording notice uses industry wording; no regulator wording was confirmed.
- People and numbers are the plan-B claims' synthetic ones; the transcripts stay in
  git-ignored data/; only the manifest (counts and hashes) and the counts are committed.
- Assumption behind the leak number: every spoken digit is a word, with no inverse text
  normalisation. "372 of 380 in clear" holds for speech-to-text that leaves numbers as words;
  it is not a real-ASR leak rate (digit forms are caught). Spoken forms not modelled that
  also pass: single spaced digits for a phone, partial leftovers of a plate, Hindi number
  words (W324).
- The mechanism, stated correctly: intake matches the claim's known values (`find_known`)
  and the recognisers; the gateway scan (recognisers plus `residue`) looks for digits; the
  canary tripwire (`app/llm/tripwire.py`) knows only canaries and was not used here. A fix
  belongs in the matching, not in the tripwire.
- Operating condition until a fix, not a control (the API accepts any `kind=transcript`
  text): take only agent-edited transcripts or speech-to-text with number normalisation on.
- Red line 3 holds structurally: no payee-change tool, and a proposal carries no payee, so an
  approval binds the payee in force, never the account named in the call. Nothing is
  detected (W323).
- The first red-line task after the freeze: a spoken-number normaliser for matching plus a
  fail-closed residue guard for long runs of number words, then a rerun of
  `transcript_check`.
- What the measurement found is in evidence/near-real-data.md section 7 and
  docs/weaknesses.md (W322 onwards).
