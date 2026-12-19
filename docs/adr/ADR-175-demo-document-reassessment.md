---
id: ADR-175
title: How to demonstrate reassessment after a driving licence upload
importance: high
criteria: [presented_claim, red_line_control]
decided_by: human
status: accepted
date: 2026-12-18
sources:
  - docs/adr/ADR-172-demo-flow-recorded-model-replies.md
  - "command: git grep -n 'seed_flow' scripts/demo/seed.py"
  - "command: git grep -n 'intake/documents' app/main.py"
revisit_when: The demo uses other evidence or model prompts change
approved_in: "Owner in chat on 2026-12-18 approved option 1, live reassessment with a hold on network failure and a test call cutoff of INR 20."
---

## Context

ADR-172 limits replay to seed time. A licence submitted during the demonstration
changes the evidence after seeding. Late notice on CL-60102 cannot be cured by upload.

## Options

1. Use live calls after upload, with a synthetic CL-60104. This retains the seed-only
   boundary but requires connectivity and a key. A held call keeps the claim in review.
2. Extend replay to demo runtime only for the exact synthetic fixture and matching
   prompts, with explicit disclosure and audit. This allows offline rehearsal but
   requires a new runtime trust boundary and separate real recordings.

## Decision

Option 1 to keep all interactive assessments on the existing API path.
Use only synthetic documents and the existing gateway. Keep all checks and approvals.

## Consequences

An offline demonstration can show the upload, but cannot promise a successful
reassessment under option 1. Record actual results separately from expected outcomes.

## Verification on 2026-12-18

The seed recording for CL-60104 used four model calls (₹0.09 at the rates in
`scripts/demo/record_flow.py`). Only the pre-upload replies were saved. The two
live Chrome runs after uploading the synthetic PDF both reached fast track.
One used a stand-in embedder (₹0.07 for four model calls). The second used the
warmed local embedder and separate web and API HTTP endpoints on loopback (₹0.06
for four calls). The test transport stopped new calls at the remaining budget.
These figures describe this rehearsal. They are not a cost estimate for other claims.

The second run followed the three-claim rehearsal in `docs/demo-script.md` on one
fresh SQLite seed. CL-60101 reached paid, CL-60104 went from coverage_unclear to
three met conditions and fast_track, and CL-60103 returned open_investigation at
execution after approval. The first and third claims use the same steps in
`uv run --group browser python -m pytest web/browser_tests/test_flow.py`, which
also tests the no-key hold. Live responses may vary.
