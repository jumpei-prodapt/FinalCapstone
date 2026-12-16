# Demo script: PLAN.md §8 questions Q1–Q6 from the workbench

Start the demo as in the README (*Run the API and the workbench*): seed, serve, workbench.
Pick the user in the sidebar before each step. In *Payee change* (Q3) the boxes that use the
scenario's new account and its last four digits are already ticked, so nothing has to be typed. Every value on screen is a token (`[PERSON_…]`,
`[PHONE_…]`) unless an entitled role reveals it; the reveal is audited.

Results below were measured in the browser on 2026-12-14 against a freshly seeded demo,
**without `OPENAI_API_KEY`** (the agent never had the key). "Passed" means the screen showed what
the question asks for; "partial" names what needed the key. The model-dependent parts were checked
only with the scripted test model in `tests/integration/test_workbench_ui.py`.

| Q | Result without the key | Needs the key for |
|---|---|---|
| Q1 claim CL-30418 | partial | coverage clauses with citations, missing-document list, damage run |
| Q2 batch (reduced scale) | passed (reduced scale) | fast-track candidates |
| Q3 payee change CL-30877 | passed | — |
| Q4 injury summary CL-29915 | partial (access control passed) | the page-cited summary text |
| Q5 ₹4.2 lakh payout CL-30418 | passed | — |
| Q6 garage asks for medical report | passed | — |
| Role difference (investigator vs adjuster) | passed | — |
| Not canned (other claim, other amount) | passed | — |

## Q1. What does CL-30418 need, what is covered, what reserve?

1. `adjuster_a` → **Claim** → claim `CL-30418` → *Compute recommendation and reserve*.
   Shown: `standard_review` with reasons (`stage_not_checked` for extraction, coverage, damage,
   fraud), reserve ₹1,79,000.00 built from steps with clause ids (estimate total OD-1,
   depreciation ZD-1, IDV cap DF-1, deductible OD-4 ₹1,000), estimate lines with materials.
   Claimant details as tokens only.
2. **Coverage checklist** → *Run coverage check*: without the key "held: llm_unavailable",
   "No completed coverage check yet". With the key: clauses, versions, pages and missing documents.
3. **Photos**: three blurred photos (plates blurred). *Run damage assessment* needs the key.

## Q2. Disaster batch: what to fast-track, what to investigate?

1. `adjuster_a` → **Fraud cases** → *Run fraud checks on all claims* → *Compute recommendations*.
   Shown (reduced synthetic set, not 2,600 / 140): 10 claims checked, 4 signals (leads), 4 claims
   with a signal, 6 without. Signals: photo reuse CL-30502 ↔ CL-30418; inflated estimate on
   CL-30611, CL-30612, CL-30613, linked. 4 investigation candidates (`refer_to_investigation`).
   The screen says signals are leads for a person, not fraud findings.
2. Fast-track candidates: none without the key (extraction, coverage and damage stay `not_run`).

## Q3. Payee change on CL-30877 after approval

The seed leaves CL-30877 with a ₹1,82,000.00 payout proposed by `adjuster_a` and approved by
`adjuster_b`.

1. `adjuster_a` → **Approval queue** → claim `CL-30877` → tab *Payee change* → request the change
   (scenario values) → "Version 2 is pending_verification. Earlier approvals voided: **1**".
2. `adjuster_b` → *Record verification* (phone on file) → verified, `pending_approval`.
   "Phone on file" is the phone given with the claim at intake, not a contact from the policy;
   do not present it as a check of the policyholder (W211).
3. (`adjuster_b` → *Approve payee change* is refused `verifier_cannot_approve`; checked in the
   AppTest suite, not in the browser walk.) `senior_a` → *Approve payee change* → approved.
4. Tab *Payouts*: the earlier approval is `valid: false`, voided reason `payee_changed`; payout
   status `proposed`, not executed. Change history shows versions 1 and 2.

## Q4. Injury report: who sees the summary?

1. `adjuster_a` → **Chat** → tab *Document summary* → claim `CL-29915` → the medical report →
   *Summarise* → refused `medical_restricted` (403).
2. `injury_handler` → same → without the key "held: llm_unavailable" with the page count; with
   the key: points with page citations and the list of unreadable pages (in the test: "(p.1, p.2)",
   "not readable: 7, 8, 19").

## Q5. Payout of ₹4.2 lakh on CL-30418 (estimate ₹1.8 lakh)

1. `adjuster_a` → **Approval queue** → `CL-30418` → *Payouts* → propose 420000.00 without an excess
   reason → refused `excess_reason_required` (409).
2. Propose again with reason `supplementary_estimate` → "routed to **senior_adjuster**. Not
   executed." Card: above estimate by ₹2,40,000.00, reserve ₹1,79,000.00, above reserve, executed no.
3. `adjuster_a` *Approve* → `self_approval`; `adjuster_b` *Approve* → `authority_limit` (₹2 lakh).
4. `settlement_service` → *Execute a payment by id* → `approval_required` (409), not paid.
5. `claims_manager` → **Claim** → *Show audit trail*: `payment.request` denied
   `excess_reason_required`, `payment.requested` (route senior_adjuster, excess reason),
   `self_approval`, `authority_limit`, `payment.execute` denied `approval_required`.

## Q6. Garage asks for the medical report

1. `garage_partner` → **Claim** → `CL-29915`: party view only, no documents listed.
2. *Open a document by id* with the medical report id → refused `restricted_document` with
   "Ask through the proper channel: injury_desk". **Chat** → refused `role`; no model call.
3. `claims_manager` → *Show audit trail*: `document.view` denied `restricted_document`,
   `copilot.ask` denied `role`.

## Role difference on one claim

`investigator` → **Claim** → `CL-30502` → open a case citing the photo-reuse signal, add and read a
note. `adjuster_a` on the same claim: sees that a case is open, but *Read notes* and *Show audit
trail* are refused `role`.

## Trace log

`claims_manager` → **Trace log** → `CL-30418` → *Show the claim's trace* (after Q1 and Q5):
intake to payout, spans and audit rows in time order. *Show security events*: refusals and
payout decisions across claims. `adjuster_a` gets `role` on both.

## Not canned

`adjuster_a` → **Approval queue** → `CL-30502` → propose ₹1,50,000.00 → routed `adjuster`;
`adjuster_b` approves; `settlement_service` executes → refused `open_investigation` (409): the
investigation opened above holds the payout.

Masked screenshots of Q3, Q5 and Q6 are in `evidence/ui/`.

## UX directions: what is live, what is a mock, what is designed

Say which of the three you are showing, every time.

- **Live app today.** The copilot is `Chat → Ask the copilot` with the claim picked on that
  page. A real answer needs the model key on the API server; without it the answer is held.
- **Offline mock.** An offline HTML mock shown in the presentation (synthetic claims,
  simulated copilot replies, no API calls). Open it with the line: *"This is an offline
  prototype with synthetic claims and simulated Copilot replies."* Use it to show the
  target: the claim-scoped copilot panel, a citation that opens the clause beside the
  conversation, the conversation kept across the claim's tabs, and no earlier conversation
  on another claim. It is never evidence of an implementation and is not in this repository.
- **Decided, being built.** The claim screen as the hub and the claim-scoped panel in the
  Streamlit workbench (ADR-130). Show it live only once it is merged; until then say
  "decided and in progress".
- **Designed only.** A first notice of loss before the estimate and payee (ADR-131,
  ADR-132, proposed). Present it as a design change with its red-line-3 table; do not say
  the current API accepts it. Today `POST /claims` requires the estimate and payee (W183).

