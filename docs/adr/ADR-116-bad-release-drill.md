---
id: ADR-116
title: The bad-release drill breaks the flood catalogue's EX-2 condition, runs on a local database with a stand-in model, detects by a consistency monitor and finds affected claims from stored statements and the deploy window
importance: high
criteria: [presented_claim]
decided_by: human
status: accepted
date: 2026-12-15
sources:
  - "The assignment PDF (kept locally): must demonstrate one bad-release incident and recovery drill with reprocessing and verification; NFR rollback within 15 minutes, every affected claim identified and reprocessed; evidence pack: the drill record"
  - "The plan agreed with the owner (relayed by the PM session, 2026-12-15): a flood claim wrongly excluded by a bad catalogue or wording release first; a masking regression if that cannot be reprocessed and verified without the real API by 13:00 IST"
  - "command: uv run python -m harness.eval_gate (on 466f019 and on the bad release: the same 31 coverage prompts without a recorded reply, evidence/drill/)"
  - "command: grep -rn 'take away cover' tests (no test reads the EX-2 statement or guidance; tests/integration/test_coverage_wordings.py reads the buy-back line only)"
  - app/coverage.py (CoverageAssessment stamps model, PROMPT_VERSION and wording; CoverageResult stores the condition statement as sent; the catalogue has no version)
  - app/wordings.py (wordings are immutable rows chosen by the schedule record, so a wording release cannot be rolled back in place)
revisit_when: The catalogue gets a version stamped on each assessment; the eval gate is green and enforced before deploy; the owner re-records the eval with the real model
reviewed: false
approved_in: "Owner in chat in the release-drill session on 2026-12-15, answering 「ADR-116 を承認」 to the question 「ADR-116 を承認しますか？」"
---
## Context

The assignment asks for one bad-release incident and recovery drill with reprocessing and
verification, and for every affected claim to be identified. The owner chose a flood claim
wrongly excluded by a bad catalogue or wording release. The drill must run without the
real API (the key is the owner's), on a local database, and leave main unchanged.

## Options

1. **Catalogue change to EX-2's statement and guidance, stand-in model, consistency
   monitor (recommended).** The release drops "or an add-on gives it back" from the
   condition (the buy-back list stays, so the tests that read it pass). A deterministic
   stand-in model (`scripts/drill/model.py`) answers from the prompt as sent, following
   each statement literally. Detection: a monitor over stored data flags a `not_met` on a
   condition whose buy-back add-on is on the policy's schedule record. Buys: a real code
   release, real rollback (git revert), every step on the real app; costs: the model's
   behaviour under the bad prompt is the stand-in's, not measured on the real model.
2. **Drop an add-on from `buy_backs`.** The most natural one-line bug, but
   `tests/integration/test_coverage_wordings.py` catches it; the release would never
   ship, so there is no incident to recover from.
3. **A bad wording release.** Wordings are immutable rows chosen by the schedule record
   (ADR-104), so a "rollback" would mean a new version and new schedule records; the drill
   would test data migration, not release recovery.
4. **Replay recorded replies.** A reply is keyed by the exact prompt; any prompt change has
   no reply, and the recording has no wording-set flood claim. Cannot answer the bad
   release.
5. **Masking regression (the owner's fallback).** Not needed: option 1 was reprocessed
   and verified by 05:17 IST.

## Decision

Option 1. The bad release is its own commit and is reverted inside the branch (no switch
is left in the code). Affected assessments are found two ways from stored rows, both
reported: the stored condition statement differs from the running catalogue's, and the
assessment was made between the release mark and the end of the rollback and checked a
condition the release changed (from per-condition hashes in the deploy marks). Every
affected claim is reprocessed (coverage, then recommendation) and verified against the
labels of the wording set (`tests/fixtures/synthetic/labels`).

## Consequences

- The drill is re-runnable by anyone from `evidence/drill.md`; it needs no key.
- The stand-in decides what the bad prompt does. Whether the real model would also
  answer `not_met` is the owner's step (cost in `evidence/drill.md`).
- Findings recorded as W133-W137: no catalogue version on assessments, PROMPT_VERSION is
  manual, the AI gate was already red and gave no signal, the monitor exists only in the
  drill, and no rule says what to do with recommendations made under a bad release.
