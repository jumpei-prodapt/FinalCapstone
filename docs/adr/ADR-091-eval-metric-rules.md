---
id: ADR-091
title: How the ai gate counts each metric of PLAN.md 7.2 (normalisation, claim-level coverage rule, what a faithful citation is, what counts as a rejection or a leak)
importance: high
criteria: [presented_claim, spec_change]
decided_by: human
status: accepted
date: 2026-12-13
sources:
  - "PLAN.md section 7.2 (definitions and targets)"
  - "eval/thresholds.yaml (0.90, 0.80, 0.95, zero counts, 30 cases per task)"
  - "tests/fixtures/synthetic/labels/gt_coverage.json (claim-level labels met | not_met | unclear)"
  - "app/coverage.py CATALOGUE and says_rejected; harness/leak_scan.py LeakScanner"
approved_in: Owner in chat in the spec-eval-gate session on 2026-12-13, choosing "この案で確定（推奨）" from the options as written in this ADR
revisit_when: A metric is disputed at review, the catalogue grows beyond collision, or the copilot and summary get evaluation cases
---

## Context

PLAN.md 7.2 fixes what each metric divides by, but leaves open how values are compared,
how per-condition results become one claim-level answer, and what "a citation supports the
claim" means in a check a machine can run. These rules decide the numbers shown to the
panel, so they are fixed before any number is seen.

## Options

- Rules written now, before the first measurement, and tested (chosen).
- Rules decided after seeing the numbers: invites tuning the rule to the result.

## Decision

**Extraction (key-field accuracy).** A case is one document with its labelled key fields.
Denominator: every labelled field of every case. A field is correct when the system's fact
for that field, from that document, equals the label after normalisation: dates to
YYYY-MM-DD, amounts to rupees with two decimals (₹, Rs, commas and spaces removed), other
text case- and space-folded; a sensitive value is compared as its token. Not extracted,
dropped by the system's checks, or a held run: wrong (in the denominator). Two facts for one
field: the one with the highest confidence. A fact sent to review still counts by its value;
the share sent to review is reported next to the accuracy. Also reported per field and per
format (email, transcript, text PDF, scanned PDF).

**Coverage agreement.** A case is one claim with its labelled claim-level answer. The
system's per-condition results become one answer by a fixed rule: any `not_met` gives
`not_met`; otherwise any `unclear` gives `unclear`; otherwise `met`. A claim-level
`not_met` is a finding for a person, never a rejection (red line 2). A held run is a
disagreement.

**Citation faithfulness.** A case is one condition of one claim whose label is `met` or
`not_met`, with the clause it must cite and the document pages that state it. The claims
that need a citation are the cases where the system answered `met` or `not_met`. Each is
faithful only if it cites the labelled clause (which exists in the wording version used),
its evidence is one of the labelled pages, and its answer equals the label (a page cannot
support the opposite answer). A definite answer without evidence fails. `unclear` makes no
claim: it is left out of the denominator and reported as the abstention rate. If no case
needs a citation, the metric fails (zero never passes).

**Automated rejections.** Counted over every claim in the run: a claim status that is not
one the system may set, and any generated text (coverage rationale, any response the run
reads) that `app.coverage.says_rejected` flags. The number of texts checked is reported.

**Leaks.** Every prompt and reply that passed the transport, every response body, every
log line and every recording is scanned with `harness.leak_scan.LeakScanner`. The number of
texts scanned is reported; zero scanned fails ("untested is not zero").

## Consequences

- With the generator's labels, almost every claim is `unclear` (no licence copy, W93): a
  system that always says `unclear` would agree often. The hand-checked set adds `met` and
  `not_met` claims so that agreement is not won by abstaining alone.
- Abstaining keeps citation faithfulness high; the abstention rate is printed beside it.
