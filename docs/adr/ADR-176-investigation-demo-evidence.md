---
id: ADR-176
title: Show the estimate signal after all four checks on CL-60103
importance: high
criteria: [presented_claim]
decided_by: human
status: accepted
approved_in: "Owner in chat on 2026-12-18 requested all three proposed improvements, including completing CL-60103 with documents, a separate damage photo and freshly recorded initial assessments."
date: 2026-12-18
sources:
  - docs/adr/ADR-172-demo-flow-recorded-model-replies.md
  - scripts/demo/flow/ATTRIBUTION.md
  - "command: make demo-check"
  - "command: uv run --frozen --group browser python -m pytest web/browser_tests/test_flow.py"
revisit_when: The fixture, model or prompt changes, or a check no longer completes on replay
---

## Context

The presentation previously showed one completed check and three checks never run.
A presenter could not demonstrate the difference between missing evidence and an
inflated estimate with complete evidence.

## Options

1. Keep the estimate alone. This demonstrates early referral but leaves three
   outstanding checks in the assessment.
2. Add documents and a distinct synthetic photo, then use the same seed replay as
   the other claims. This needs a new recording and a disclosure in the script.

## Decision

Use option 2. Preserve the original estimate and market rates. Only the estimate
comparison raises the signal. The fraud check and recommendation run on request.
Opening a case remains a separate action by an investigator.

## Consequences

The presenter can show four completed checks alongside a referral. The recorded
assessment identifies rear bumper damage. It does not establish the cost of repair
or independently verify every item on the estimate. A held or missing recording
must still surface as an incomplete check. The presentation must disclose that
the photo is synthetic and the initial model responses were recorded.
