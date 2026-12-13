---
id: ADR-077
title: Generated text that says the claim is rejected is withheld, never rewritten; the ai gate collects every NO-REJECT-GENERATED-TEXT test
importance: high
criteria: [red_line_control, spec_change]
decided_by: human
status: accepted
approved_in: Owner in chat in the S7 spec-copilot-traces session on 2026-12-13, choosing "Withhold + one gate file (Recommended)" from the options as written in this ADR; after the multi-review, "Fixed unknown-tool name" (an invented tool name is reported as `unknown`)
date: 2026-12-13
sources:
  - "AGENTS.md red line 2; docs/adr/ADR-008-no-claim-rejection.md"
  - "app/coverage.py says_rejected and passable_rationale (the coverage stage drops a rationale that rejects)"
  - "tests/acceptance/test_extraction_and_coverage.py::test_generated_text_that_says_the_claim_is_rejected_is_not_passed_on"
  - "Makefile gate-ai (collects tests/architecture/test_no_reject.py and the recommendation tests only)"
  - "docs/weaknesses.md W28"
revisit_when: Letters to claimants are built (P2), or the word check's false holds are measured on the evaluation set
---

## Context

Red line 2 covers words as well as enums: a copilot answer, a summary or a letter that
says "your claim is rejected" is a rejection in effect. Coverage already drops a
rationale with such wording. The copilot and the summary need a rule, and the ai gate
does not collect the test that covers the id (W28), so it can never go green.

## Options

What happens when the model's text says the claim is rejected, denied, declined,
repudiated or refused (`says_rejected`: the stems reject, deny, deni, declin, repudiat
and refus, after Unicode folding, invisible characters removed, real tokens blanked):

1. **Withhold the unit (recommended).** A copilot answer is held as a whole: HTTP 202,
   `status: held`, `reason: wording_withheld`, `answer: null`, no citations, an audit row
   `copilot.held` and a log event with the code only. A summary point is dropped and
   counted in `dropped_points`, as coverage drops a rationale. The person asks again or
   reads the documents. Buys: nothing rejecting reaches a person; the rule is the one
   coverage already uses. Costs: a false hold when the model writes "the system cannot
   reject claims" (W76).
2. **Rewrite.** Remove the offending sentence or replace the words. Costs: the rest can
   still imply a rejection, and a rewritten answer no longer says what the model said.
3. **Refuse with a fixed text.** Replace the answer with a fixed sentence. Costs: the
   fixed text itself must avoid the words; adds nothing over a hold with a code.

The reason code itself avoids the words (`wording_withheld`), so a scan of the response
for rejection words stays meaningful.

How `make gate-ai` collects the tests for this id (W28):

A. **One file for the id, listed in gate-ai (recommended).** Move the coverage test into
   `tests/acceptance/test_no_reject_generated_text.py` with the new copilot and summary
   tests, and add that file to the `gate-ai` target. Costs: a Makefile change (protected,
   this spec change).
B. **gate-ai lists node ids in place.** Costs: each new test needs another Makefile edit.
C. **gate-ai runs the whole suite with `--require-gate=ai`.** Never misses a test. Costs:
   the ai gate turns red on any unrelated failure and takes the full suite's time.

## Decision

Accepted: 1 and A. Letters are P2 and not built; when they are, they use the same rule
(withhold the letter, never send a rewritten one) and their test goes in the same file.
Model text reaches a person only through checked fields: a tool name the model invents
is reported as `unknown` (ADR-075), never as written.

## Consequences

`make gate-ai` lists NO-REJECT-GENERATED-TEXT as present once this lands; the gate then
needs only the evaluation cases. Over-holding on negated sentences is the known cost.
