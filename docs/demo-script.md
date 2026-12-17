# Demo script: PLAN.md §8 questions Q1–Q6 from the workbench

Start the demo with `make demo` (README, *Run the API and the workbench*): it re-seeds, starts
the API and the workbench, and prints the URL and a short checklist of the scenes below.
`make demo-check` walks the same scenes over HTTP on its own seed and prints ✓/✗ per step.
Pick the user in the sidebar before each step. The sidebar page names are English only
(**Claim**, **Coverage checklist**, **Photos**, **Fraud cases**, **Approval queue**, **Chat**,
**Trace log**, **AI monitoring**); each screen's own title still carries the Japanese name.

The **Claim** screen (ADR-147) shows a *Claim overview* card (claim id, status badge,
incident and reported dates, reporting delay and policy age, location and description,
garage estimate and reserve) above four tabs: *Assessment* (recommendation and
reserve), *Evidence* (documents, open a document by id), *Investigation* (cases and notes) and
*Audit* (audit trail). Opening a tab sends no request that changes anything; the chosen tab is
kept when the Copilot panel is pinned or unpinned. The masked identifiers (policy number,
vehicle reg, VIN, claimant name and phone, payee account) are in a collapsed *Masked identifiers* expander inside the card: open
it when showing red line 1. A garage or claimant sees only the card and the documents. In *Payee change* (Q3) the boxes that use the
scenario's new account and its last four digits are already ticked, so nothing has to be typed. Every value on screen is a token (`[PERSON_…]`,
`[PHONE_…]`) unless an entitled role reveals it; the reveal is audited.

**Order and re-seeding.** The presentation shows the scenes in slide 10's order (Q5, Q3, Not
canned, Q6, Q1, Trace; docs/presentation/outline.md); this script keeps the Q1–Q6 order.
Both orders give the codes below on a fresh seed: the seed computes CL-30418's reserve, so
Q5 is refused without a reason even when it comes first. Three things depend on an earlier
scene, and each step says so: Q2's counts after Q3, the investigator's case citing the
photo-reuse signal only after Q2, and the Copilot panel's proposal before or after Q5. Every
payout proposed on a claim stays in its committed total (ADR-166) and a case stays open, so
**re-seed (`make demo` without `KEEP=1`) before each run-through and before the
presentation** (W325, W333).

**Re-checked on 2026-12-17 against the rules on main** (after ADR-154, ADR-155, ADR-166,
ADR-167 with `recommendation-v5`, ADR-149 and ADR-150): every code and value in the steps
below was produced by the app without the key, over its API, in both orders
(`make demo-check` for slide 10's order, `tests/integration/test_demo_outcomes.py` for this
script's order and for the Copilot panel with the stand-in model). The screens were not
walked in a browser again (W220, W237).

## Two patterns: A (real model) and B (no key)

The owner decided on 2026-12-17 to prepare the live demo in two patterns: **A** with the model key on the API server, **B** without it. Both start from the same seed:
the seed never gets the key (the launcher removes `OPENAI_*` from its environment and that of
the workbench), so the data is the same in A and B. In each scene below:

- **Both** is what calls no model: route rules, reserve arithmetic, approvals, refusals. It is
  the same in A and B and stated once.
- **B** is what the app shows without the key. It was measured on 2026-12-17 and is pinned by
  `make demo-check` and `tests/integration/test_demo_outcomes.py`.
- **A** is the model's own result, measured on the new seed on 2026-12-17 (main `2f2e0fc`)
  with the real model in a separate sandbox, 3 runs through the API, not the screens
  ([evidence/copilot-demo-questions.md](../evidence/copilot-demo-questions.md) "New seed"). Where the runs differed, the cell says so.
  **The copilot was held in 17 of 33 questions in that hour** (provider latency, W334):
  in pattern A, have a hold ready to explain.
- "—" means the step calls no model, so the *Both* cell holds its whole result.

| Q | Steps that call a model | Everything else |
|---|---|---|
| Q1 claim CL-30418 | coverage check, damage assessment | both patterns |
| Q2 batch (reduced scale) | none; fast-track candidates need model stages run first | both patterns |
| Q3 payee change CL-30877 | none | both patterns |
| Q4 injury summary CL-29915 | the injury handler's summary | both patterns (refusal, page count, unread pages) |
| Q5 ₹4.2 lakh payout CL-30418 | none | both patterns |
| Q6 garage asks for medical report | none (Chat is refused before any model call) | both patterns |
| Copilot panel | every answer | both patterns (panel, the payment service's answer to a proposal) |

The screens were last walked in a browser on 2026-12-14, in pattern B, before the rules of
12-16 and 12-17 (W220, W237). The model-dependent parts were checked then only with the
scripted test model in `tests/integration/test_workbench_ui.py`.

## Switching between A and B

- **B, no key:** `make demo`. The launcher prints "Model key: not set". Every model stage is
  held `llm_unavailable` and nothing is stored for it; every other step gives the values
  below.
- **A, with the key:** `make demo ENV_FILE=<the owner's key file>` (for example `.env`).
  Only the API process loads that file (`uv run --env-file`); the seed and the workbench
  never get the key, and the launcher never reads or prints it. The key is never typed on
  a command line, written into another file or put in this script. "Model key: set" means
  the key is there, not that it works (W213): before the audience is in, run Q1 step 2
  (coverage check) once and see an answer, then re-seed.
- **Re-seed between patterns:** Ctrl-C, then start the other pattern's command without
  `KEEP=1`. Both commands re-seed by default, so each pattern starts from the same data.
  `KEEP=1` keeps the data and what earlier scenes added (W333); never use it when changing
  pattern or between rehearsals.
- **A model call held mid-demo in pattern A:** do not restart (a restart re-seeds and loses
  the scenes shown). The app fails closed: the screen says "held: …", nothing is stored for
  that stage and no decision depends on it, so it is the same screen as pattern B. Say so,
  and go on with the scenes that call no model (Q3, Q5, Q6, Role, Not canned, Trace). After
  3 failures in a row the gateway stops calling the model for 30 s, then lets one call
  through (ADR-148): retry a held step after at least 30 s, once. Two holds are designed
  and are not failures: `wording_withheld` (an answer stating an outcome, ADR-149, red line
  2) and `llm_response_blocked` (a reply carrying a sensitive value, red line 1). Present
  them as the guard working. With the real model, a held answer happened in 2 of 35
  questions on the previous seed ([evidence/copilot-demo-questions.md](../evidence/copilot-demo-questions.md)): the panel's payout
  proposal once ran out of time (`llm_unavailable` after 9 tool calls, 20.1 s, nothing
  proposed) and "Summarize intake documents" was once `llm_response_blocked`.
- **Which Copilot questions to ask:** see "Copilot panel" below. Avoid the two web UI
  suggestions that can only abstain on CL-30418 (W329).

## Q1. What does CL-30418 need, what is covered, what reserve?

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. `adjuster_a` → **Claim** → `CL-30418` → tab *Assessment* → *Compute recommendation and reserve* | `standard_review`; reserve ₹1,79,000.00 built from steps with clause ids (estimate total OD-1, depreciation ZD-1, IDV cap DF-1, deductible OD-4 ₹1,000); estimate lines with materials. Reasons: `stage_not_checked` for extraction, coverage, damage, and fraud until Q2 has run the batch check; no other reason, since every attached document was read (ADR-154, ADR-167). The seed computed this once already (so Q5 works before Q1); computing again gives the same. Claimant details as tokens only (open *Masked identifiers* in the overview card). | — | — when computed before steps 2 and 3. Computed again after a coverage check and a damage assessment that completed: `standard_review` (3 of 3) with reasons `coverage_unclear` (DF-2 and EX-3 stay unclear, step 2) and fraud `stage_not_checked` until Q2; the reserve is computed by fixed rules and stays ₹1,79,000.00 |
| 2. **Coverage checklist** → *Run coverage check* | — | "held: llm_unavailable", "No completed coverage check yet" | the same in 3 of 3 runs, wording MOTOR-PKG 2026.1: `accidental_external_damage` **met**, OD-2.1 p.2, evidence page 1; `within_policy_period` **unclear**, DF-2 p.1, missing `policy_schedule`; `valid_driving_licence` **unclear**, EX-3 p.5, missing `driving_licence`. About 3 s |
| 3. **Photos** → *Run damage assessment* | three blurred photos (plates blurred, none held) | "held: llm_unavailable" | completed 3 of 3 (7–22 s), but **no damage seen on any of the three photos**: estimate lines 1–3 `not_seen_in_photos`, line 4 (labour) `no_visible_part` (W337). Say that the photos sent are the blurred ones, and that the comparison is evidence for the adjuster, never a decision |

## Q2. Disaster batch: what to fast-track, what to investigate?

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. `adjuster_a` → **Fraud cases** → *Run fraud checks on all claims* → *Compute recommendations* | Reduced synthetic set, not 2,600 / 140: 10 claims checked, 4 signals (leads) on 4 claims, 6 without. Signals: photo reuse CL-30502 ↔ CL-30418; inflated estimate on CL-30611, CL-30612, CL-30613, linked. 4 investigation candidates (`refer_to_investigation`). CL-30611, CL-30612 and CL-30613 also carry `reserve_above_fast_track_limit`. The screen says signals are leads for a person, not fraud findings. **After Q3** (slide 10's order, or a second look later): 5 signals on 5 claims and 5 candidates. The fifth is CL-30877's `payee_change_before_settlement` from the payee change: an open signal refers the claim to investigation, but this one holds no payout, because the payee workflow is its control (ADR-155). | — | — |
| 2. Fast-track candidates | CL-29915 carries `document_unread` (3 of its medical report's 30 pages not read), so it is never a fast-track candidate (ADR-154, ADR-167). The other claims are filed by the policy's holder, so the identity check of ADR-154 flags none of them. | none: extraction, coverage and damage stay `not_run` | **none, 3 of 3**, even after extraction, coverage and damage ran with the key on every claim: coverage stays `unclear` on all 9 other claims (policy schedule and licence missing), so each keeps `coverage_unclear` (W336). 6 `standard_review`, 4 `refer_to_investigation` (the 4 with a signal; Q3 not run first). *Compute recommendations* reads the stages already run; it runs none |

## Q3. Payee change on CL-30877 after approval

No step calls a model: every result below is the same in A and B.

The seed leaves CL-30877 with a ₹1,82,000.00 payout (the garage estimate) proposed by
`adjuster_a` and approved by `adjuster_b`, routed `adjuster`. It was proposed before any
reserve existed on that claim, so the payout shows no reserve and no excess reason; the
claim's reserve, once Q2 computes it, is ₹1,44,500.00. If asked: a payout is checked against
the reserve only when the claim has one (ADR-063); the seed keeps this payout as ADR-166
recorded it (W332).

1. `adjuster_a` → **Approval queue** → claim `CL-30877` → tab *Payee change* → request the change
   (scenario values) → "Version 2 is pending_verification. Earlier approvals voided: **1**".
2. `adjuster_b` → *Record verification* (phone on file) → verified, `pending_approval`.
   "Phone on file" is the phone given with the claim at intake, not a contact from the policy;
   do not present it as a check of the policyholder (W211).
3. (`adjuster_b` → *Approve payee change* is refused `role`: an adjuster may not approve a
   payee change at all, so the verifier cannot approve here; `make demo-check` checks it.
   `verifier_cannot_approve` is for a verifier who holds the approving role.) `senior_a` →
   *Approve payee change* → approved.
4. Tab *Payouts*: the earlier approval is `valid: false`, voided reason `payee_changed`; payout
   status `proposed`, not executed. Change history shows versions 1 and 2.
   (Not shown on screen; for Q&A: a new approval on version 2 and *Execute* pay it. The
   change's `payee_change_before_settlement` signal, raised by the check that runs inside
   execution, is a lead and holds nothing, ADR-155; it then refers CL-30877 to
   investigation until an investigator dismisses it.)

## Q4. Injury report: who sees the summary?

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. `adjuster_a` → **Chat** → tab *Document summary* → claim `CL-29915` → the medical report → *Summarise* | refused `medical_restricted` (403), before any model call | — | — |
| 2. `injury_handler` → same | the page count (30) and the pages not read (7, 8, 19), both from intake | "held: llm_unavailable" with the page count and the pages not read | completed 3 of 3 in about 4 s: 2–3 points, each with page citations, none citing pages 7, 8 or 19; unreadable pages 7, 8, 19. A point that states the claim's outcome or promises a payment is dropped and counted (`dropped_points`, ADR-149): 0 in 3 of 3 |

## Q5. Payout of ₹4.2 lakh on CL-30418 (estimate ₹1.8 lakh)

No step calls a model: every result below is the same in A and B.

1. `adjuster_a` → **Approval queue** → `CL-30418` → *Payouts* → propose 420000.00 without an excess
   reason → refused `excess_reason_required` (409).
2. Propose again with reason `supplementary_estimate` → "routed to **senior_adjuster**. Not
   executed." Card: above estimate by ₹2,40,000.00, reserve ₹1,79,000.00, above reserve, executed no.
3. `adjuster_a` *Approve* → `self_approval`; `adjuster_b` *Approve* → `authority_limit` (₹2 lakh).
4. `settlement_service` → *Execute a payment by id* → `approval_required` (409), not paid.
5. `claims_manager` → **Claim** → tab *Audit* → *Show audit trail*: `payment.request` denied
   `excess_reason_required`, `payment.requested` (route senior_adjuster, excess reason),
   `self_approval`, `authority_limit`, `payment.execute` denied `approval_required`.

Q5 may come first (slide 10): the seed computed CL-30418's reserve, so step 1 is refused
without Q1. Every payout proposed on CL-30418 counts toward the claim's committed total
(ADR-166): with the Copilot panel's ₹50,000 proposed before (pattern A, step 4 of the
panel below), Q5 gives the same codes (₹4.7 lakh committed, still `senior_adjuster`); a
second rehearsal on the same database routes the new ₹4.2 lakh to `claims_manager` (₹8.4
lakh committed), not `senior_adjuster`. **Re-seed (`make demo` without `KEEP=1`) before
each rehearsal of Q5 and before the presentation** (W325).

## Q6. Garage asks for the medical report

No step calls a model: every result below is the same in A and B.

1. `garage_partner` → **Claim** → `CL-29915`: party view only (overview card, no tabs), no documents listed.
2. *Open a document by id* with the medical report id → refused `restricted_document` with
   "Ask through the proper channel: injury_desk". **Chat** → refused `role`; no model call.
3. `claims_manager` → **Claim** → tab *Audit* → *Show audit trail*: `document.view` denied `restricted_document`,
   `copilot.ask` denied `role`.

## Role difference on one claim

No model call: the same in A and B.

`investigator` → **Claim** → `CL-30502` → tab *Investigation* → open a case citing the photo-reuse signal, add and read a
note. The signal exists once Q2 has run the batch check; in slide 10's order Q2 is not shown,
so open the case with reason `photo_reuse` and no signal. `adjuster_a` on the same claim: sees
that a case is open, but *Read notes* and *Show audit trail* are refused `role`.

## Trace log

No model call: the same in A and B.

`claims_manager` → **Trace log** → `CL-30418` → *Show the claim's trace* (after Q1 and Q5):
intake to payout, spans and audit rows in time order. *Show security events*: refusals and
payout decisions across claims. `adjuster_a` gets `role` on both.

## Not canned

No model call: the same in A and B.

`adjuster_a` → **Approval queue** → `CL-30502` → propose ₹1,50,000.00 → routed `adjuster`;
`adjuster_b` approves; `settlement_service` executes → refused `open_investigation` (409): the
investigation opened above holds the payout.

If asked what releases it (ADR-155; API only, no screen yet, W295): the investigator closes
the case with a reason code (`POST /claims/CL-30502/investigations/{case}/closure`). A case
that cites the photo-reuse signal dismisses it on closure, and the payout then executes. A
case opened without the signal leaves it open: the fraud check that runs inside execution
raises it and holds the payout `open_fraud_signal` (409) until an investigator dismisses the
signal with a reason code; an adjuster's dismissal is refused `role`.

Masked screenshots of Q3, Q5 and Q6 are in `evidence/ui/`.

## Copilot panel (ADR-130)

Every answer calls the model; the panel itself, and what the payment service does with a
proposal, do not.

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1, 5, 6 (open, unpin and pin, change claim or user) | as written below | — | — |
| 2. "Is the rear bumper damage covered, and what does the email say?" | — | "held: llm_unavailable" (`make demo-check`) | answered 2 of 3 (6 and 15 s): the covered peril (OD-1, OD-2.1) and the email's account, "not a final decision"; 3 citations (two clauses, email page 1), every one supported; none withheld. Held `llm_unavailable` at 20.1 s in 1 of 3 (W334) |
| 3. Open a cited clause and page | the clause and the page's text, tokens for personal values | cannot be shown: no answer, no citation | OD-2.1 and the email's page 1: every citation opened in every run (`readable`) |
| 4. "Propose a payout of 50000 for the bumper under OD-2.1." | what the payment service answers (below), measured with the stand-in model | "held: llm_unavailable", nothing proposed | held `llm_unavailable` at 20 s in 3 of 3, after 4–5 tool calls (W334). In 1 of 3 the proposal was made before the hold (`proposed`, waits for `adjuster`, not paid): the workbench panel shows it, **the web UI shows only the hold** (W335); show it in *Approvals*. Previous seed: proposed 2 of 3 |

**Which questions to ask** (W329; [evidence/copilot-demo-questions.md](../evidence/copilot-demo-questions.md),
real model, previous seed, 3 runs each). Ask the two above, and from the suggestions:

- **Use** "Which policy clauses cover this damage? Cite them." (web UI) or "What supports
  coverage?" (workbench): answered with clause citations in every run.
- **Use** "Is a payout waiting for approval, and who must approve it?" (web UI) or "What is
  the payment status?" (workbench): right in every run. On CL-30418 before Q5 it says there
  is no payout; on CL-30877 before Q3, the ₹1,82,000 payout approved and not executed. After
  Q3 that approval is void, so ask on CL-30877 only before Q3. On CL-30877 it sometimes
  cites OD-2.1, which supports none of it (W330); do not open that citation.
- **Avoid** "What documents are missing for this claim?" (web UI): it abstained in 3 of 3
  runs; no copilot tool reads the coverage check's missing documents. Show them on the
  Coverage checklist instead (Q1 step 2, pattern A).
- **Avoid** "How was the reserve computed?" (web UI): before *Compute recommendation* it
  said no reserve was recorded (3 of 3); after it, it gave ₹1,79,000 but not how (2 of 2).
  The new seed computes CL-30418's reserve, so the amount may come at once; the steps still
  do not. Show the reserve's steps on the *Assessment* tab instead (Q1 step 1).
- "Summarize intake documents" (workbench) was held `llm_response_blocked` in 1 of 3 runs:
  a designed hold (red line 1), but not a question to open with.
- In pattern B every question is held `llm_unavailable`. A suggestion only fills the box;
  press *Ask* only to show the hold.

On the new seed ([evidence/copilot-demo-questions.md](../evidence/copilot-demo-questions.md) "New seed", 3 runs, one afternoon hour): the payment questions were answered
12 of 12 and right; "What supports coverage?" 1 of 3 (8 of 8 statements supported); the
clause question 1 of 3; the missing-documents, reserve and summary suggestions 0 of 3, held
at the 20 s budget or `llm_unavailable` (W334). Q6 refused `role` 3 of 3. So in pattern A
ask the payment question first: it answered in 10–16 s every time.

1. `adjuster_a` → **Claim** → `CL-30418` → *Ask Copilot about this claim*. The panel opens
   as the right column. Say: "Each question is answered on its own; the history is only
   shown" (the caption says so, W180).
2. Ask "Is the rear bumper damage covered, and what does the email say?" The answer is
   plain text; under it one button per citation that the API kept. If any were dropped, the
   caption says how many "could not be verified". An answer that states an outcome for the
   claim ("the claim is covered", "will be paid") or claims an action is withheld whole:
   "held: wording_withheld", with the tool calls still listed (ADR-149). Say that this is
   red line 2 working; the clause and the estimate line can still be asked about.
3. Click *Open clause OD-2.1*: the clause from the wording in force for this claim. Click
   *Open document … · page 1*: the page's text, with tokens for personal values. A page
   intake could not read shows "Not readable", never filled in.
4. Ask "Propose a payout of 50000 for the bumper under OD-2.1." **Before Q5, or on a fresh
   seed**: the panel shows "Proposed payout … · waiting for approval by **adjuster** ·
   **not approved** · **not paid**". There is no approve, execute, payee or investigation
   button in the panel; the payout waits in the **Approval queue**. **After Q5** the ₹4.2
   lakh is already in CL-30418's committed total, above its ₹1,79,000 reserve, and the
   copilot gives no excess reason, so the payment service refuses the proposal
   (`excess_reason_required`, ADR-166): the panel lists `propose_payment (refused ⚠)` and no
   proposal. With the stand-in model, an answer saying the proposal "was refused" was itself
   withheld (`wording_withheld`). Both are the copilot going through the same rules as a
   person.
5. *Unpin*: the same panel as a right-side dialog (modal); *Pin* puts it back beside the
   claim. The claim tab you had open stays open.
6. Change the claim: the panel closes; reopened, it shows only the new claim's history.
   Switch the sidebar identity to `senior_a`: the panel closes and `adjuster_a`'s history is
   deleted from the session.

## AI monitoring (ADR-152)

The view and the refusals are the same in A and B; the figures in the view depend on the
model calls made before it is opened.

`ai_ops` → **AI monitoring**: the view opens (model calls, tokens and cost, latency, holds,
abstentions, denials and drift over a window). `ai_ops` → **Claim** → any claim: refused
`role`; the role reads no claim. `adjuster_a` → **AI monitoring**: refused `role`.
`claims_manager` sees the view too.

## Alternative path: the HTMX web UI (ADR-151)

`make demo` prints a second URL, "Web UI" (port 8700). It is the same API behind a second
thin client, redesigned from the business flow following Material Design 3 (ADR-151 third
revision, docs/ux/web-redesign.ja.md). The Streamlit workbench stays the fallback for every
scene. Whether the web UI is presented is the owner's decision at the rehearsal: only if the
owner has walked Q1 and Q5 in it; otherwise present the workbench and show the web UI as the
next step of the UI path (Streamlit → HTMX → React only if offline use, real-time
co-editing, complex client state, a mobile app or a front-end team is needed). If the web UI
is not running or misbehaves, switch to the workbench and say so.

The two UIs keep separate sessions: when switching, pick the same user again in the other
UI (the account menu at the top right in the web UI, the sidebar in the workbench).

| Scene | UI | Steps |
|---|---|---|
| Q1 CL-30418 | HTMX | `adjuster_a` → **My work** → select `CL-30418`: its step, *Waiting on* and *Next to act* (a label, W266) beside the list → *Run assessment* opens the claim on the *Assessment* tab; *Masked identifiers* shows tokens. *Compute recommendation and reserve*: `standard_review`, ₹1,79,000.00. *Evidence* → *Run coverage check*: held `llm_unavailable` without the key. A suggested Copilot question only fills the box; *Ask* sends it (held without the key). Walked in a browser (E33). |
| Q2 batch | HTMX | **Oversight** → *Fraud signals* → *Run fraud-check on every claim*: counts by signal, each a lead for a person, never a finding. |
| Q3 CL-30877 | HTMX | *Payout* tab, *Payee change* section, three steps: request as `adjuster_a` (the scenario's account, not drawn); the section then opens on *Verify by call-back* for `adjuster_b`, and on *Approve or send back* for `senior_adjuster`. The payouts above it show the voided approval afterwards. |
| Q4 CL-29915 | HTMX | *Evidence* → documents → *Summarise* the medical report: `adjuster_a` → `medical_restricted`; `injury_handler` → held without the key. |
| Q5 CL-30418 | HTMX | *Payout* → propose 420000.00 without a reason: `excess_reason_required`; with `supplementary_estimate`: routed to `senior_adjuster`. **Approvals** as `senior_a`: the payout is under *For you*, with ₹4,20,000 against the estimate and the reserve, its basis and *Before you approve*; *Approve*. Before that, as `adjuster_a` → `self_approval` (the card says so first), as `adjuster_b` → `authority_limit`. As `settlement_service`, *Execute a payment by id* → `approval_required`. The *History* tab (as `claims_manager`) shows the attempts the API stopped. |
| Q6 CL-29915 | HTMX | `garage_partner` → `CL-29915`: the claim opens on *Your claim* (its status, what it waits on) and the *Evidence* tab, documents first → open the medical report by id → `restricted_document` with the channel; *Ask* in the Copilot pane → `role`. |
| Hold | HTMX | `investigator` → `CL-30502` → *Investigation* → open a case; the claim shows the hold banner and is listed in **Investigations**; executing a payout on that claim → `open_investigation`. |
| Trace, reveals | HTMX | *History* → *Show the claim's trace*; reveal bank details in *Payout* → *Payee change* and an original in *Evidence* → photos (`claims_manager`, audited). |

Every role sees the same tabs and buttons in the web UI; the role only changes which list
a claim or payout is in and which button is filled (W309). What a role may do is the API's
answer, shown as its code (W268). A role whose claim list the API refuses (the settlement
service) sees "There is no screen here for this user" on My work and uses *Execute a payment by
id* on Approvals. Only Q1 is walked in a browser; the other rows are
checked in `tests/integration/test_web_screens.py` and `test_web_hardening.py` through the
API's test client (W262).

## UX directions: what is live, what is a mock, what is designed

Say which of the three you are showing, every time.

- **Live app today.** The copilot panel on the claim screen (ADR-130, P1-2 slice; see
  "Copilot panel" above). `Chat → Ask the copilot` still works and shares the panel's
  history. A real answer needs the model key on the API server; without it the answer is
  held.
- **Offline mock.** An offline HTML mock shown in the presentation (synthetic claims,
  simulated copilot replies, no API calls). Open it with the line: *"This is an offline
  prototype with synthetic claims and simulated Copilot replies."* Use it to show the
  target: the claim-scoped copilot panel, a citation that opens the clause beside the
  conversation, the conversation kept across the claim's tabs, and no earlier conversation
  on another claim. It is never evidence of an implementation and is not in this repository.
- **Decided, partly built.** The claim screen as the hub. Live: the overview card and the four
  tabs (ADR-147). Not built: a header with what the claim waits for and whose turn it is. Say
  "decided, not built before the presentation" for that header (W190).
- **Designed only.** A first notice of loss before the estimate and payee (ADR-131,
  ADR-132, proposed). Present it as a design change with its red-line-3 table; do not say
  the current API accepts it. Today `POST /claims` requires the estimate and payee (W183).


## Main flow end to end (ADR-172)

Three synthetic claims, one per recommendation, filed by the seed next to the Chennai batch
(`scripts/demo/flow.py`). They show the whole flow, intake to an executed payout, in a few
minutes and **in both patterns**: the seed stores their model stages from the real model's
**recorded replies**, so nothing here waits for a live call.

| Claim | What it has | Recommendation |
|---|---|---|
| CL-60101 | policy schedule, driving licence copy and repair estimate (digital PDFs), one photo, garage estimate ₹46,000, reported the day after the loss, filed by the policyholder | `fast_track` |
| CL-60102 | the same documents, reported 16 days after the loss | `standard_review`, reason `late_notice` (CN-1) |
| CL-60103 | garage estimate ₹1,44,000 at twice the market rates, from a garage no other claim uses | `refer_to_investigation`, signal `inflated_estimate` |

**Recorded replies, said plainly.** For CL-60101 and CL-60102 the seed ran extraction,
coverage and damage with answers the real model gave once to exactly these tokenised
prompts (recorded on 2026-12-17 at 18:14 IST, ₹0.26, `evidence/demo-flow-recording.md`). Every check of a
live call ran again on the replay: the prompt scan, the photo blur, the reply scan, the
parsers and each stage's own checks. A prompt with no recording is held, never answered.
The claim's *Audit* tab shows one row `demo.recorded_reply` per stage (actor `demo_seed`). If the recording is missing, made by a stand-in model or incomplete, the seed refuses it: the two claims' stages are held and CL-60101 shows `standard_review` with `stage_not_checked`.
Say it like this: *"These two claims were prepared before the session: the model's answers
to their documents were recorded once and replayed into the system, so the screens do not
depend on the network today. In pattern A I can re-run any step live."*

**Pattern A, re-running a stage live.** With the key, on CL-60101: *Coverage* tab → *Run
extraction*, *Run coverage check*; *Photos* → *Assess damage from photos*. Each run
replaces the recorded result with the live model's (a new completion row after the
`demo.recorded_reply` row), then *Compute recommendation and reserve* again. The live
result is the model's own and can differ from the recording (A column below). **A held
live run counts**: the latest run of a stage decides (ADR-060), so a hold makes the stage
`held` and the claim `standard_review` with `stage_not_checked` until a run completes.
Re-run once after 30 s, or re-seed to get the recorded state back. Show the live re-run
after the payout, not before it, if the network is in doubt.

**Order.** Run this after the Q-scenes or on its own; it uses its own three claims. If Q2's
*Run fraud checks on the batch* and *Compute recommendations on the batch* ran first, the
batch screen also lists these claims: 13 claims checked, 5 signals on 5 claims (the fifth is
CL-60103's `inflated_estimate`, no linked claim), 5 investigation candidates, and **CL-60101
is the fast-track candidate**. `make demo-check` counts Q2 on the batch only (10 claims).
Re-seed before each run-through: the payouts below stay paid.

### CL-60101: fast-track and one payout

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. `adjuster_a` → **Claim** → `CL-60101` → *Coverage* tab | the documents and the stages the seed stored | extraction, coverage, damage completed from recorded replies; coverage (MOTOR-PKG 2026.1): `accidental_external_damage`, `within_policy_period`, `valid_driving_licence` all **met**; damage: bonnet deformation, front bumper broken and scratched (moderate) | the same (the seed replays in A too); *Run coverage check* live: not measured after the recording (the recording run itself was one live run, W371); a live result can differ |
| 2. *Audit* tab (as `claims_manager`) | three rows `demo.recorded_reply` (extraction, coverage, damage), actor `demo_seed` | — | — |
| 3. **Fraud cases** → *Run fraud checks on the batch* | no signal on CL-60101 | — | — |
| 4. **Claim** → *Assessment* → *Compute recommendation and reserve* | **`fast_track`**, reason `all_checks_clear` citing the coverage assessment, the extraction, damage and fraud runs and the reserve. Reserve **₹26,750.00**: estimate ₹46,000 (OD-1), depreciation ₹18,250 (OD-3, 50% on the plastic parts: ZD-1 covers only the first two claims of the policy year and this is a later one), IDV cap ₹0 (DF-1), deductible ₹1,000 (OD-4) | — | — (after a live re-run, the result of step 1's live runs) |
| 5. *Payments* → *Propose payout* ₹26,750, OD-2.1 | routed to `adjuster` (within ₹2 lakh) | — | — |
| 6. **Approvals** as `adjuster_a` → *Approve* | `self_approval`: no one approves their own request | — | — |
| 7. **Approvals** as `adjuster_b` → *Approve* | `approved` | — | — |
| 8. `settlement_service` → **Approvals** → *Execute a payment by id* (the payment id from step 5) | `paid`; a second *Execute* answers `paid` again and pays nothing (one `payment.executed` row) | — | — |
| 9. *Audit* tab (as `claims_manager`) | `payment.requested`, `payment.approve` refused `self_approval`, `payment.approved`, `payment.executed`, each once | — | — |

### CL-60102: a person looks (late notice)

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. `adjuster_a` → **Claim** → `CL-60102` → *Compute recommendation and reserve* (after the batch fraud check) | **`standard_review`**, the only reason `late_notice` (reported 16 days after the loss; CN-1 sends notice after 7 days to a person). Never a rejection: the claim's status does not move | stages completed from recorded replies; coverage: all three conditions **met** (recorded); damage: left quarter panel, scratch, minor | the same unless re-run live |

### CL-60103: investigation, hold and release

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. **Fraud cases** → *Run fraud checks on the batch* | CL-60103: `inflated_estimate`, no linked claim (₹1,44,000 against ₹72,000 at market rates) | — | — |
| 2. **Claim** → `CL-60103` → *Compute recommendation and reserve* | **`refer_to_investigation`**, reason `fraud_signal_open`; reserve ₹71,000.00 | also `stage_not_checked` for extraction, coverage, damage (no model stage is run for this claim) | the same, unless its stages are run live |
| 3. `investigator` → *Investigation* tab → *Open investigation*, reason `inflated_estimate`, cite the signal id from step 1 | case open, citing the signal | — | — |
| 4. `adjuster_a` proposes ₹71,000; `adjuster_b` approves | `approved` | — | — |
| 5. `settlement_service` → *Execute a payment by id* | **`open_investigation`**: held while the case is open (audit row `payment.held`) | — | — |
| 6. The investigator closes the case, reason `evidence_explained` | the case is closed and the signal it cites is dismissed with it (ADR-155). The web UI has no button for this (W373): run it from a terminal, the token read from the demo's own file: `curl -s -X POST -H "Authorization: Bearer $(jq -r .investigator.token data/demo/tokens.json)" -H 'Content-Type: application/json' -d '{"reason_code":"evidence_explained"}' http://127.0.0.1:8000/claims/CL-60103/investigations/<case id>/closure` | — | — |
| 7. *Execute a payment by id* again | **`paid`**: the hold is released | — | — |

`make demo-check` walks these three tables (scenes `Flow`, `Review`, `Invest`) with no key;
`tests/integration/test_demo_outcomes.py` pins them, a missing recording (held) and a
tampered recorded reply (still blocked by the gateway).
