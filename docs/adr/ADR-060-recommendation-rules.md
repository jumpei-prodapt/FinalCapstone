---
id: ADR-060
title: The recommendation is a fixed rule over the stage outcomes; anything unchecked gives standard_review, never fast_track, and the claim status does not move
importance: high
criteria: [red_line_control, spec_change, presented_claim]
decided_by: human
status: accepted
approved_in: Owner in chat in the spec-recommendation-reserve session on 2026-12-13 ("推奨案のとおり" to the recommended option as stated in the question; after the multi-review, "引用されるまで残る", meaning a signal stays open until a case cites it; the multi-review clarifications approved in the same session ("Approve all four"))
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
state: `completed`, `held`, `not_run` or `stale`, taken from the stage's latest
`*.completed` or `*.held` audit row on the claim (`extraction.*`, `coverage.*`,
`damage.*`, `fraud.checked`). A held run is reported as `held`, also when an earlier run
completed: the latest run decides. A completed stage is `stale` when an input it reads
arrived after the run read its inputs (a document that lands while the run is in progress
counts as after):

| Stage | Made stale by |
|---|---|
| extraction | a text document (email, transcript, form text) |
| coverage | any document, photos included (photos are its evidence) |
| damage | a photo |
| fraud | any document, an estimate, or a payee change |

**Damage stage contract (I5).** The recommendation reads only the outcome of the latest
`POST /claims/{id}/damage` run on the claim, through its audit rows: `damage.completed`
(200) or `damage.held` (202), or none (`not_run`). I5 or I7 must write those rows. It
does not read I5's tables or its findings, and does not compare damage with the estimate
(left open, see Consequences).

**Rule** (`rules_version: recommendation-v1`). Every reason that applies is listed, also
when the claim is referred (the handler sees all of them).

- `refer_to_investigation` if any of:
  - `investigation_open`: an investigation case on the claim is open (cites the case);
  - `fraud_signal_open`: a signal raised by any fraud check on the claim that no case
    cites (cites the signal). A signal stays open until a case cites it, even when a later
    check no longer raises it (owner, 2026-12-13): a re-estimate must not clear it.
- else `standard_review` if any of:
  - `stage_not_checked`: a stage is not `completed` (cites the stage and its state);
  - `coverage_not_met` / `coverage_unclear`: a condition of the latest assessment (cites
    the assessment, the condition and its clause; unclear also cites each missing
    document kind). `not_met` is a finding on one condition, never a decision on the claim;
  - `facts_pending_review`: an extracted fact waits for a person (cites each fact);
  - `late_notice`: reported more than 7 days after the incident (cites clause CN-1);
    exactly 7 days is in time;
  - `reserve_not_computed`: an input of the reserve is missing (cites `estimate`,
    `policy_schedule` or `policy_wording`);
  - `reserve_provisional`: an estimate line's depreciation is unresolved (ADR-062; cites
    each line);
  - `reserve_above_fast_track_limit`: the reserve is above Rs 2,00,000 (cites the reserve).
- else `fast_track`, with exactly one reason, `all_checks_clear`.

**Reasons.** Each reason is exactly `{code, stage, evidence}` with at least one evidence
item. `stage` is `fraud` for the two refer codes, `coverage`, `extraction`, `notice` for
late notice, `reserve` for the three reserve codes, `all` for `all_checks_clear`, and the
stage concerned for `stage_not_checked`. Evidence items, each `{type, id, ...}`:

| type | id | extra keys |
|---|---|---|
| `investigation_case` | case id | |
| `fraud_signal` | signal id | |
| `stage_state` | stage name | `state` |
| `coverage_result` | assessment id | `condition_code`, `clause_code` |
| `missing_document` | document kind | |
| `fact` | fact id | |
| `policy_clause` | clause code | |
| `missing_input` | `estimate`, `policy_schedule` or `policy_wording` | |
| `estimate_line` | `<estimate_id>:<line_no>` | |
| `reserve` | recommendation id | |
| `coverage_assessment` | assessment id | |
| `extraction_run`, `damage_run`, `fraud_check` | id of the stage's latest completion audit row (`extraction.completed`, `damage.completed`, `fraud.checked`) | |

`all_checks_clear` cites `coverage_assessment`, `extraction_run`, `damage_run`,
`fraud_check` and `reserve`, each once. No reason, evidence item or other field carries a
word of rejection (red line 2).

**API.**
- `POST /claims/{claim_id}/recommendation` (adjuster, senior adjuster, claims manager):
  under the claim lock (`lock_claim`), computes the recommendation and the reserve
  (ADR-061) from the stored stage results, stores both, sets the claim's reserve, and
  returns 200 `{recommendation_id, claim_id, recommendation, reasons, stages, reserve,
  rules_version}`. Missing inputs are reasons, never an error: it always answers for an
  existing claim; 404 `claim_not_found` otherwise.
- `GET /claims/{claim_id}/recommendation` (intake agent, adjuster, senior adjuster,
  claims manager, committee, injury handler, investigator): the latest stored result,
  equal to what the POST returned; 404 `recommendation_not_found` before the first.
- The settlement service, garages and claimants are refused both, and intake agents,
  investigators, the committee and injury handlers are refused the POST: 403 `role`,
  audited as `recommendation.run` or `recommendation.view` with the claim id, and nothing
  stored changes.
- No LLM, no embedder, no search: `app/recommendation` and `app/reserve` (each a module or
  a package) import nothing that reaches a model: `app.llm`, `app.vectors`, `app.search`,
  the stage runners `app.extraction`, `app.coverage`, `app.damage`, `app.imaging`, or a
  model SDK. They read stored results from the models and audit rows. The same inputs give
  the same answer, also while the model is down.
- Audit: `recommendation.completed` (target: recommendation id, reason: the value) and
  `reserve.set` (target: recommendation id, reason: `final` or `provisional`). Logs use
  the allow-listed fields (claim id, outcome, status); I7 may add `recommendation_id` to
  the allow-list. No reason text, item names or amounts beyond the reserve go to logs.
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
- With no endpoint to close a case or dismiss a signal, a signal is dealt with only by a
  case citing it; a signal raised in error keeps the claim referred until then (W60).
- Stage state depends on audit rows: a stage that runs without writing its completion or
  held row is `not_run`.
