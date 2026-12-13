---
id: ADR-060
title: The recommendation is a fixed rule over the stage outcomes; anything unchecked gives standard_review, never fast_track, and the claim status does not move
importance: high
criteria: [red_line_control, spec_change, presented_claim]
decided_by: human
status: accepted
approved_in: Owner in chat in the spec-recommendation-reserve session on 2026-12-13 ("推奨案のとおり" to the recommended option as stated in the question)
date: 2026-12-13
sources:
  - "PLAN.md 2.2 (routing and the reserve are deterministic, not LLM), 2.3 (recommendation and reserve once every stage is in; an unchecked stage is never 'no problem' and never fast-tracked), 2.4 (only fast_track | standard_review | refer_to_investigation), section 4 (authority limits: adjuster Rs 2 lakh), section 8 Q1"
  - docs/adr/ADR-008-no-claim-rejection.md, ADR-034-extraction-coverage-api.md, ADR-047-image-redaction.md (damage outcome completed or held), ADR-049-fraud-signals.md (a claim with an open signal is not fast-tracked)
  - tests/fixtures/synthetic/policy/motor_package_2026_1.json (CN-1 notice within 7 days, late notice reviewed by a person)
  - tests/acceptance/test_recommendation.py
revisit_when: Real data shows how often claims fast-track, the damage stage starts comparing photos with the estimate, or an investigator gets a way to dismiss a signal without a case
---

## Context

PLAN.md P0 needs a recommendation that never rejects a claim (red line 2). PLAN 2.3 says
it is computed deterministically once every stage is in, and that a stage that did not run,
was held or is out of date never counts as "no problem". The tests are written first, so the
rule, its reasons, the API and the damage stage's contract are fixed here. The damage stage
(I5, `POST /claims/{id}/damage`) is built in parallel and is not merged yet.

## Options

What happens when a stage is missing, held or stale (the main choice):

1. **Always answer, with `standard_review` and a reason naming the stage (recommended).**
   The three values stay the only values (NO-REJECT-ENUM), the handler sees why, and
   nothing changes the claim. Costs: a claim that only waits for a photo shows as
   `standard_review`, not as "waiting".
2. The claim waits: no recommendation, and the claim status moves to `pending_docs`.
   Closer to PLAN 2.3's wording, but it adds status moves the system makes on its own,
   needs a rule to move the claim back, and changes what existing tests expect
   (extraction and coverage never move the claim).

A value cap on fast_track:

- **fast_track only when the reserve is within the adjuster's authority, Rs 2 lakh
  (recommended).** A fast-tracked claim is one an adjuster can settle alone.
- No cap: fast_track can reach a payout that needs a senior adjuster anyway.

## Decision

Option 1 and the cap (owner, 2026-12-13).

**Stages and their state.** Coverage, extraction, damage and the fraud check each have a
state: `completed`, `held`, `not_run` or `stale`. A stage counts only when its latest run
completed and nothing it judged has changed since: a document attached after the coverage
check or after the fraud check, or an estimate submitted after the fraud check, makes that
stage `stale`. Where a held run leaves no record, `not_run` is acceptable for it; the
tests accept either.

**Damage stage contract (I5).** The recommendation reads only the outcome of the latest
`POST /claims/{id}/damage` run on the claim: `completed` (200), `held` (202) or none
(`not_run`), plus an id it can cite. It does not read I5's tables or its findings, and does
not compare damage with the estimate (left open, see Consequences). A photo attached after
the run makes the stage `stale`.

**Rule** (`rules_version: recommendation-v1`). Every reason that applies is listed.

- `refer_to_investigation` if any of:
  - `investigation_open`: an investigation case on the claim is open (cites the case);
  - `fraud_signal_open`: a signal of the latest fraud check is cited by no case (cites
    the signal). A signal cited by a case is dealt with by that case.
- else `standard_review` if any of:
  - `stage_not_checked`: a stage is not `completed` (cites the stage and its state);
  - `coverage_not_met` / `coverage_unclear`: a condition of the latest assessment (cites
    the assessment, the condition and its clause; unclear also cites each missing
    document kind). `not_met` is a finding on one condition, never a decision on the claim;
  - `facts_pending_review`: an extracted fact waits for a person (cites each fact);
  - `late_notice`: reported more than 7 days after the incident (cites clause CN-1);
  - `reserve_not_computed`: an input of the reserve is missing (cites `estimate`,
    `policy_schedule` or `policy_wording`);
  - `reserve_provisional`: an estimate line's depreciation is unresolved (ADR-062; cites
    each line);
  - `reserve_above_fast_track_limit`: the reserve is above Rs 2,00,000 (cites the reserve).
- else `fast_track`, with one reason `all_checks_clear` that cites the coverage
  assessment, the extraction run, the damage run, the fraud check and the reserve.

Every reason is `{code, stage, evidence: [{type, id, ...}]}` with at least one evidence item.

**API.**
- `POST /claims/{claim_id}/recommendation` (adjuster, senior adjuster, claims manager):
  computes the recommendation and the reserve (ADR-061) from the stored stage results,
  stores both, sets the claim's reserve, and returns 200
  `{recommendation_id, claim_id, recommendation, reasons, stages, reserve, rules_version}`.
  Missing inputs are reasons, never an error: it always answers for an existing claim.
- `GET /claims/{claim_id}/recommendation` (staff roles): the latest stored result, equal
  to what the POST returned; 404 `recommendation_not_found` before the first.
- Other roles get 403 `role`, audited as `recommendation.run` or `recommendation.view`
  with the claim id, as the existing routes do.
- No LLM, no embedder, no search: modules `app/recommendation.py` and `app/reserve.py`
  import nothing that reaches a model (`app.llm`, `app.vectors`, `app.search`, and the stage
  runners `app.extraction` and `app.coverage`; they read the stored results from the
  models). The same inputs give the same answer, also while the model is down.
- Audit: `recommendation.completed` (target: recommendation id, reason: the value) and
  `reserve.set` (target: recommendation id, reason: `final` or `provisional`). Logs carry
  the claim id, recommendation id, value and reserve status only.
- The claim's status never changes here.

**Requirement ids.** Functional: `RECOMMEND-FAST-TRACK-ONLY-ALL-CLEAR`,
`RECOMMEND-UNCHECKED-NOT-FAST-TRACK`, `RECOMMEND-FRAUD-REFERS`. Security:
`NEG-RECOMMENDATION-ROLES`. AI: `RECOMMEND-DETERMINISTIC-NO-LLM`.

## Consequences

- Q1 on CL-30418 shows `standard_review` with its reasons (licence unclear, the estimate
  amount waiting for a person, damage not run) next to the reserve basis.
- The fast-track tests need the damage stage, so they turn green only after I5 and I7 are
  both merged.
- A claim waiting for a document is not marked `pending_docs` by the system (W60).
- Comparing the photographed damage with the estimate lines is not part of the rule (W60).
- With no endpoint to close a case or dismiss a signal, the "dealt with" paths are
  specified but not exercised by the tests.
