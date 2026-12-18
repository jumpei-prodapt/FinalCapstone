# Demo script: PLAN.md §8 questions Q1–Q6 in the web UI

Start the demo with `make demo` (README, *Run the API and the web UI*): it re-seeds, starts
the API and the web UI, opens the web UI in the browser and prints its URL and a short
checklist of the scenes below. `make demo-check` walks the same scenes over HTTP on its own
seed and prints ✓/✗ per step. Pick the identity in the account menu at the top right before
each step. The navigation rail on the left has **My work**, **Claims**, **Approvals**,
**Investigations** and **Oversight** (*AI monitoring*, *Fraud signals*, *Security events*),
and *New claim*; the top bar has the claim search and the English/日本語 switch. The web UI
(`web/`, ADR-151) is the only UI since ADR-169 (2026-12-17); every decision and every
refusal comes from the API.

The **claim screen** (ADR-151 third revision) shows the claim's steps, a *Waiting on* card
(what the claim waits for and who acts next), an overview card (incident and reported dates
with the reporting delay, location, garage estimate, reserve, policy age and description)
and five tabs that follow the work: *Assessment* (recommendation and reserve), *Evidence*
(documents, coverage check, photos), *Payout* (payouts and the payee change),
*Investigation* (cases and notes) and *History* (audit trail and trace). The Copilot pane is
on the right. Opening a tab sends no request that changes anything. The masked identifiers
(policy number, vehicle registration, VIN, claimant name and phone, payee account) are in a
collapsed *Masked identifiers* section inside the overview card: open it when showing red
line 1. A garage or claimant gets the party view (*Your claim*, and the documents shared with
it). In the *Payee change* section (Q3) the boxes that use the
scenario's new account and its last four digits are already ticked, so nothing has to be typed. Every value on screen is a token (`[PERSON_…]`,
`[PHONE_…]`) unless an entitled role reveals it; the reveal is audited.

**If the web UI misbehaves on stage.** There is no second UI to switch to (ADR-169, W340).
Say what the screen shows and go on with the next scene; the codes of every scene also come
from `make demo-check`, which needs no UI. The way back to the Streamlit workbench is a main
commit that still has it: `git worktree add ../fallback c90f00a`, then `make demo` in
`../fallback` (stop this demo first with Ctrl-C). Prepare that folder before the
presentation, not on stage: it needs its own `make setup`. Its screens, as captured before
the removal, are in `evidence/streamlit-ui/`.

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
walked in a browser again (W262, W270).

## Two patterns: A (real model) and B (no key)

The owner decided on 2026-12-17 to prepare the live demo in two patterns: **A** with the model key on the API server, **B** without it. Both start from the same seed:
the seed never gets the key (the launcher removes `OPENAI_*` from its environment and that of
the web UI), so the data is the same in A and B. In each scene below:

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
| Q4 injury summary CL-29915 | the injury handler's summary | both patterns (refusal, page count) |
| Q5 ₹4.2 lakh payout CL-30418 | none | both patterns |
| Q6 garage asks for medical report | none (the Copilot question is refused before any model call) | both patterns |
| Copilot panel | every answer | both patterns (panel, the payment service's answer to a proposal) |

The browser walks use pattern B in an isolated demo. They cover Q1, the claim desk,
payout handoff, photo inspection and AI monitoring (`web/browser_tests/`). The Web
integration tests exercise successful damage responses with a stand-in model and
the held path (`tests/integration/test_web_evidence_ops.py`). The recorded live
measurements below are from earlier runs.

## Switching between A and B

- **B, no key:** `make demo`. The launcher prints "Model key: not set". Every model stage is
  held `llm_unavailable` and nothing is stored for it; every other step gives the values
  below.
- **A, with the key:** `make demo ENV_FILE=<the owner's key file>` (for example `.env`).
  Only the API process loads that file (`uv run --env-file`); the seed and the web UI
  never get the key, and the launcher never reads or prints it. The key is never typed on
  a command line, written into another file or put in this script. "Model key: set" means
  the key is there, not that it works (W213): before the audience is in, run Q1 step 2
  (coverage check) once and see an answer, then re-seed.
- **Re-seed between patterns:** Ctrl-C, then start the other pattern's command without
  `KEEP=1`. Both commands re-seed by default, so each pattern starts from the same data.
  `KEEP=1` keeps the data and what earlier scenes added (W333); never use it when changing
  pattern or between rehearsals.
- **A model call held mid-demo in pattern A:** do not restart (a restart re-seeds and loses
  the scenes shown). The app fails closed: the screen shows the code and "Held: …", nothing is stored for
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
| 1. `adjuster_a` → **My work** → select `CL-30418` (its step, *Waiting on* and *Next to act* beside the list) → *Open claim to run assessment* opens the checklist → *Compute recommendation and reserve again* | `standard_review`; reserve ₹1,79,000.00 built from steps with clause ids (estimate total OD-1, depreciation ZD-1, IDV cap DF-1, deductible OD-4 ₹1,000); estimate lines with materials. Reasons: `stage_not_checked` for extraction, coverage, damage, and fraud until Q2 has run the batch check; no other reason, since every attached document was read (ADR-154, ADR-167). The seed computed this once already (so Q5 works before Q1); computing again gives the same. Claimant details as tokens only (open *Masked identifiers* in the overview card). | — | — when computed before steps 2 and 3. Computed again after a coverage check and a damage assessment that completed: `standard_review` (3 of 3) with reasons `coverage_unclear` (DF-2 and EX-3 stay unclear, step 2) and fraud `stage_not_checked` until Q2; the reserve is computed by fixed rules and stays ₹1,79,000.00 |
| 2. tab *Evidence* → *Documents and coverage* → *2. Run coverage check* | — | held `llm_unavailable`, "No completed coverage check yet." | the same in 3 of 3 runs, wording MOTOR-PKG 2026.1: `accidental_external_damage` **met**, OD-2.1 p.2, evidence page 1; `within_policy_period` **unclear**, DF-2 p.1, missing `policy_schedule`; `valid_driving_licence` **unclear**, EX-3 p.5, missing `driving_licence`. About 3 s |
| 3. same tab, *Damage photos* → select a thumbnail → *Enlarge photo* → *Next photo* → *Close*. For a new run choose *Analyse all photos with AI (3)* | three masked photos and estimate lines. Browsing sends no analysis request | held `llm_unavailable`, photos and estimate still visible | completed 3 of 3 (7–22 s), but **no damage seen on any of the three photos**: estimate lines 1–3 `not_seen_in_photos`, line 4 (labour) `no_visible_part` (W337). Say that the photos sent are the blurred ones, and that the comparison is evidence for the adjuster, never a decision |

## Q2. Disaster batch: what to fast-track, what to investigate?

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. `adjuster_a` → **Oversight** → *Fraud signals* → *Run fraud checks on the batch* → *Compute recommendations on the batch* | Reduced synthetic set, not 2,600 / 140: 10 claims checked, 4 signals (leads) on 4 claims, 6 without. Signals: photo reuse CL-30502 ↔ CL-30418; inflated estimate on CL-30611, CL-30612, CL-30613, linked. 4 investigation candidates (`refer_to_investigation`). CL-30611, CL-30612 and CL-30613 also carry `reserve_above_fast_track_limit`. The screen says signals are leads for a person, not fraud findings. **After Q3** (slide 10's order, or a second look later): 5 signals on 5 claims and 5 candidates. The fifth is CL-30877's `payee_change_before_settlement` from the payee change: an open signal refers the claim to investigation, but this one holds no payout, because the payee workflow is its control (ADR-155). | — | — |
| 2. Fast-track candidates | CL-29915 carries `document_unread` (3 of its medical report's 30 pages not read), so it is never a fast-track candidate (ADR-154, ADR-167). The other claims are filed by the policy's holder, so the identity check of ADR-154 flags none of them. | none: extraction, coverage and damage stay `not_run` | **none, 3 of 3**, even after extraction, coverage and damage ran with the key on every claim: coverage stays `unclear` on all 9 other claims (policy schedule and licence missing), so each keeps `coverage_unclear` (W336). 6 `standard_review`, 4 `refer_to_investigation` (the 4 with a signal; Q3 not run first). *Compute recommendations* reads the stages already run; it runs none |

## Q3. Payee change on CL-30877 after approval

No step calls a model: every result below is the same in A and B.

The seed leaves CL-30877 with a ₹1,82,000.00 payout (the garage estimate) proposed by
`adjuster_a` and approved by `adjuster_b`, routed `adjuster`. It was proposed before any
reserve existed on that claim, so the payout shows no reserve and no excess reason; the
claim's reserve, once Q2 computes it, is ₹1,44,500.00. If asked: a payout is checked against
the reserve only when the claim has one (ADR-063); the seed keeps this payout as ADR-166
recorded it (W332).

1. `adjuster_a` → **Claims** → `CL-30877` → tab *Payout* → section *Payee change*, step 1
   *Request a payee change* (the scenario's account, not drawn) → *Request change* → "Earlier
   approvals voided: **1**"; the section shows version v2 `pending_verification`.
2. `adjuster_b` → same section; it opens on step 2 *Verify by call-back* → channel "Phone
   given at intake (phone_on_file)" → *Record verification* → `pending_approval`.
   "Phone on file" is the phone given with the claim at intake, not a contact from the policy;
   do not present it as a check of the policyholder (W211).
3. (`adjuster_b` → *Approve payee change* is refused `role`: an adjuster may not approve a
   payee change at all, so the verifier cannot approve here; `make demo-check` checks it.
   `verifier_cannot_approve` is for a verifier who holds the approving role.) `senior_a` →
   step 3 *Approve or send back* → *Approve payee change* → approved.
4. The *Payouts* section above it: the earlier approval shows *Valid* no, *Voided because*
   `payee_changed`; payout status `proposed`, executed no. *Payee history* shows versions 1 and 2.
   (Not shown on screen; for Q&A: a new approval on version 2 and *Execute payment* pay it. The
   change's `payee_change_before_settlement` signal, raised by the check that runs inside
   execution, is a lead and holds nothing, ADR-155; it then refers CL-30877 to
   investigation until an investigator dismisses it.)

## Q4. Injury report: who sees the summary?

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. `adjuster_a` → **Claims** → `CL-29915` → tab *Evidence* → *Documents and coverage* → the medical report (marked *restricted*) → *Summarise with AI* | refused `medical_restricted` (403), before any model call | — | — |
| 2. `injury_handler` → same | the page count (30) in the *Documents and coverage* table; the API's answer also carries the pages not read (7, 8, 19), both from intake | held `llm_unavailable`; the screen shows the hold only, not the pages not read (W342) | completed 3 of 3 in about 4 s: 2–3 points, each with page citations, none citing pages 7, 8 or 19; unreadable pages 7, 8, 19. A point that states the claim's outcome or promises a payment is dropped and counted (`dropped_points`, ADR-149): 0 in 3 of 3 |

## Q5. Payout of ₹4.2 lakh on CL-30418 (estimate ₹1.8 lakh)

No step calls a model: every result below is the same in A and B.

1. `adjuster_a` → **Claims** → `CL-30418` → tab *Payout* → enter 420000.00, a reason and clause `OD-2.1`. Select *Propose payout* with
   *Reason code if above the reserve* left at "(none given)" → refused `excess_reason_required` (409).
2. Propose again with reason `supplementary_estimate` → "Routed to **senior_adjuster**; not
   executed." The payout card: above the garage estimate by ₹2,40,000.00, reserve ₹1,79,000.00,
   above the reserve, executed no; the payment id is under it.
3. **Approvals**: `adjuster_a` *Approve* → `self_approval` (the card says so first);
   `adjuster_b` *Approve* → `authority_limit` (₹2 lakh). As `senior_a` the payout is under
   *For you*, with the estimate and the reserve beside the amount, its basis and *Before you
   approve*. Do not approve it here: step 4 shows a payout with no approval.
4. `settlement_service` → **Approvals** → *Execute a payment by id* (the id from step 2) →
   `approval_required` (409), not paid.
5. `claims_manager` → `CL-30418` → tab *History* (the audit trail opens with the tab; the
   outcome `denied` reads *stopped*, W268): `payment.request` denied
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

Before the scene, as `claims_manager`, copy the medical report's id from `CL-29915`'s
*Evidence* tab. Under *Documents and coverage*, expand the medical report to read *Document id*.

1. `garage_partner` → `CL-29915`: the party view, *Your claim* (its status, what it waits on),
   opens on the *Evidence* tab, documents first; the medical report is not among them.
2. *Open a document by id* with the medical report's id → refused `restricted_document` with
   "Ask through the proper channel: **injury_desk**". *Ask Copilot* in the Copilot pane → refused
   `role`; no model call.
3. `claims_manager` → `CL-29915` → tab *History*: `document.view` denied `restricted_document`,
   `copilot.ask` denied `role` (both read *stopped* on screen).

## Role difference on one claim

No model call: the same in A and B.

`investigator` → `CL-30502` → tab *Investigation* → *Open investigation* citing the
photo-reuse signal (*Fraud signal id to cite*: the *Signal id* on **Oversight** → *Fraud
signals*), then *Add note* and *Read notes* with the case id. The claim shows the hold banner
and is listed in **Investigations**. The signal exists once Q2 has run the batch check; in slide 10's order Q2 is not shown,
so open the case with reason `photo_reuse` and no signal. `adjuster_a` on the same claim: sees
that a case is open, but *Read notes* and the *History* tab's audit trail are refused `role`.

## Trace

No model call: the same in A and B.

`claims_manager` → `CL-30418` → tab *History* → *View processing history* (after Q1 and Q5):
intake to payout, spans and audit rows in time order. **Oversight** → *Security events*:
refusals, reveals and payout decisions across claims. `adjuster_a` gets `role` on both.

## Not canned

No model call: the same in A and B.

`adjuster_a` → `CL-30502` → tab *Payout* → propose ₹1,50,000.00 → routed `adjuster`;
`adjuster_b` approves (**Approvals**); `settlement_service` → **Approvals** → *Execute a
payment by id* (the id under the payout) → refused `open_investigation` (409): the
investigation opened above holds the payout.

If asked what releases it (ADR-155; API only, no screen yet, W295): the investigator closes
the case with a reason code (`POST /claims/CL-30502/investigations/{case}/closure`). A case
that cites the photo-reuse signal dismisses it on closure, and the payout then executes. A
case opened without the signal leaves it open: the fraud check that runs inside execution
raises it and holds the payout `open_fraud_signal` (409) until an investigator dismisses the
signal with a reason code; an adjuster's dismissal is refused `role`.

Masked screenshots of Q3, Q5 and Q6 in the removed workbench are in `evidence/ui/` (W240); the
web UI's screenshots are in `evidence/web-ui/` (E33).

## Copilot panel (ADR-130)

Every answer calls the model; the panel itself, and what the payment service does with a
proposal, do not.

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1, 5 (the pane, change claim or user) | as written below | — | — |
| 2. "Is the rear bumper damage covered, and what does the email say?" | — | "held: llm_unavailable" (`make demo-check`) | answered 2 of 3 (6 and 15 s): the covered peril (OD-1, OD-2.1) and the email's account, "not a final decision"; 3 citations (two clauses, email page 1), every one supported; none withheld. Held `llm_unavailable` at 20.1 s in 1 of 3 (W334) |
| 3. Show a cited clause and page | the pane lists the citations; it does not open them (W341). The coverage check's citations open on the *Evidence* tab: the clause and the page's text, tokens for personal values | cannot be shown: no answer, no citation | OD-2.1 and the email's page 1: every citation opened in every run (`readable`) through the API; the web UI's pane lists them and does not open them (W341) |
| 4. "Propose a payout of 50000 for the bumper under OD-2.1." | what the payment service answers (below), measured with the stand-in model | "held: llm_unavailable", nothing proposed | held `llm_unavailable` at 20 s in 3 of 3, after 4–5 tool calls (W334). In 1 of 3 the proposal was made before the hold (`proposed`, waits for `adjuster`, not paid): the web UI's pane shows the hold and, under it, the proposal (W335, fixed after the run); it is also in *Approvals*. Previous seed: proposed 2 of 3 |

**Which questions to ask** (W329; [evidence/copilot-demo-questions.md](../evidence/copilot-demo-questions.md),
real model, previous seed, 3 runs each). Ask the two above, and from the suggestions:

- **Use** "Which policy clauses cover this damage? Cite them.": answered with clause
  citations in every run.
- **Use** "Is a payout waiting for approval, and who must approve it?": right in every run.
  On CL-30418 before Q5 it says there
  is no payout; on CL-30877 before Q3, the ₹1,82,000 payout approved and not executed. After
  Q3 that approval is void, so ask on CL-30877 only before Q3. On CL-30877 it sometimes
  cites OD-2.1, which supports none of it (W330); do not open that citation.
- **Avoid** "What documents are missing for this claim?": it abstained in 3 of 3
  runs; no copilot tool reads the coverage check's missing documents. Show them on the
  *Evidence* tab's coverage check instead (Q1 step 2, pattern A).
- **Avoid** "How was the reserve computed?": before *Compute recommendation* it
  said no reserve was recorded (3 of 3); after it, it gave ₹1,79,000 but not how (2 of 2).
  The new seed computes CL-30418's reserve, so the amount may come at once; the steps still
  do not. Show the reserve's steps on the *Assessment* tab instead (Q1 step 1).
- In pattern B every question is held `llm_unavailable`. A suggestion only fills the box;
  press *Ask Copilot* only to show the hold.

On the new seed ([evidence/copilot-demo-questions.md](../evidence/copilot-demo-questions.md) "New seed", 3 runs, one afternoon hour): the payment questions were answered
12 of 12 and right; "What supports coverage?" 1 of 3 (8 of 8 statements supported); the
clause question 1 of 3; the missing-documents, reserve and summary suggestions 0 of 3, held
at the 20 s budget or `llm_unavailable` (W334). Q6 refused `role` 3 of 3. So in pattern A
ask the payment question first: it answered in 10–16 s every time.

1. `adjuster_a` → `CL-30418`: the Copilot pane is on the right of the claim, beside every
   tab. Its note says it answers about this claim only, with the sources it used, and
   proposes but never approves, pays or decides. Say: "Each question is answered on its own"
   (W180); the pane shows only the latest answer.
2. Ask "Is the rear bumper damage covered, and what does the email say?" The answer is
   plain text; under it *Citations (checked by the API)* lists each citation the API kept.
   If any were dropped, a note says how many "could not be verified". An answer that states
   an outcome for the claim ("the claim is covered", "will be paid") or claims an action is
   withheld whole: the pane shows the hold `wording_withheld` (ADR-149). Say that this is
   red line 2 working; the clause and the estimate line can still be asked about.
3. The pane does not open a citation (W341). To show a clause and a page, open the coverage
   check's citations on the *Evidence* tab (Q1 step 2, pattern A): a clause id opens the
   clause from the wording in force for this claim; a document page opens its text, with
   tokens for personal values. A page intake could not read says "This page was not read;
   nothing is filled in."
4. Ask "Propose a payout of 50000 for the bumper under OD-2.1." **Before Q5, or on a fresh
   seed**: the pane shows "Proposed payout …: proposed, waiting on **adjuster**. Not
   approved, not executed." There is no approve, execute, payee or investigation button in
   the pane; the payout waits in **Approvals** and on the *Payout* tab. **After Q5** the ₹4.2
   lakh is already in CL-30418's committed total, above its ₹1,79,000 reserve, and the
   copilot gives no excess reason, so the payment service refuses the proposal
   (`excess_reason_required`, ADR-166): the pane shows no proposal (it does not list the
   copilot's tool calls). With the stand-in model, an answer saying the proposal "was refused" was itself
   withheld (`wording_withheld`). Both are the copilot going through the same rules as a
   person.
5. Change the claim, or the identity in the account menu (say to `senior_a`): the pane
   starts empty. It keeps no history, so nothing of `adjuster_a`'s questions shows.

## AI monitoring (ADR-152)

The view and the refusals are the same in A and B; the figures in the view depend on the
model calls made before it is opened.

1. As `ai_ops`, select *Open AI monitoring* or **Oversight** → *AI monitoring*.
   Start with *Act now* and *Review today*. Read the observed value, threshold, owner
   and first action for each alert. Sample size and data gaps appear under *Not rated*.
2. After a keyless run of Q1 step 3, open *What was held and why*. Check the damage
   step and the connection guidance even if the sample is too small for a rate alert.
   Stage runs and model calls count different things. Do not add them together.
3. The default is 24 hours. Compare with 7 or 30 days. Expand the detailed report
   for thresholds, tokens, latency and drift. *Refresh report* reads the same period again.

The API denies `ai_ops` access to claims and refuses `adjuster_a` access to monitoring.
The claims manager can also see this report.

## Every scene on one page (web UI, ADR-151, ADR-169)

The scenes above, short, for a glance on stage. The web UI is the same API behind a thin
client, redesigned from the business flow following Material Design 3 (ADR-151 third
revision, docs/ux/web-redesign.ja.md). It is the only UI (ADR-169); React comes only if
offline use, real-time co-editing, complex client state, a mobile app or a front-end team is
needed. If it misbehaves, see "If the web UI misbehaves on stage" at the top.

| Scene | Steps |
|---|---|
| Q1 CL-30418 | `adjuster_a` → **My work** → select `CL-30418`: its step, *Waiting on* and *Next to act* (a label, W266) beside the list → *Open claim to run assessment* opens the checklist; *Masked identifiers* shows tokens. *Compute recommendation and reserve again*: `standard_review`, ₹1,79,000.00. *Evidence* → *Run coverage check*: held `llm_unavailable` without the key. A suggested Copilot question only fills the box; *Ask Copilot* sends it (held without the key). Walked in a browser (E33). |
| Q2 batch | **Oversight** → *Fraud signals* → *Run fraud checks on the batch* → *Compute recommendations on the batch*: counts, the signals as leads for a person (never a finding), the investigation and fast-track candidates. |
| Q3 CL-30877 | *Payout* tab, *Payee change* section, three steps: request as `adjuster_a` (the scenario's account, not drawn); the section then opens on *Verify by call-back* for `adjuster_b`, and on *Approve or send back* for `senior_a`. The payouts above it show the voided approval afterwards. |
| Q4 CL-29915 | *Evidence* → documents → *Summarise with AI* the medical report: `adjuster_a` → `medical_restricted`; `injury_handler` → held without the key. |
| Q5 CL-30418 | *Payout* → propose 420000.00 with a reason and clause `OD-2.1`, without an excess reason code: `excess_reason_required`; with `supplementary_estimate`: routed to `senior_adjuster`. **Approvals**: as `adjuster_a` → `self_approval` (the card says so first), as `adjuster_b` → `authority_limit`; as `senior_a` the payout is under *For you*, with ₹4,20,000 against the estimate and the reserve, its basis and *Before you approve* (do not approve it). As `settlement_service`, *Execute a payment by id* → `approval_required`. The *History* tab (as `claims_manager`) shows the attempts the API stopped. |
| Q6 CL-29915 | `garage_partner` → `CL-29915`: the claim opens on *Your claim* (its status, what it waits on) and the *Evidence* tab, documents first → open the medical report by id (copied before as `claims_manager`) → `restricted_document` with the channel; *Ask Copilot* in the Copilot pane → `role`. |
| Hold | `investigator` → `CL-30502` → *Investigation* → open a case; the claim shows the hold banner and is listed in **Investigations**; executing a payout on that claim → `open_investigation`. |
| Trace, reveals | *History* → *View processing history*; **Oversight** → *Security events*; reveal bank details in *Payout* → *Payee change* and an original in *Evidence* → *Damage photos* → *Reveal an original photo (audited)* (`claims_manager`, audited). |
| AI monitoring | `ai_ops` → **Oversight** → *AI monitoring*; `adjuster_a` there → `role`. |

Every role sees the same tabs and buttons in the web UI; the role only changes which list
a claim or payout is in and which button is filled (W309). What a role may do is the API's
answer, shown as its code (W268). A role whose claim list the API refuses (the settlement
service) sees "There is no screen here for this user" on My work, with "Pick another
identity; the settlement service executes a payment by id on Approvals.", and uses *Execute
a payment by id* on Approvals. Only Q1 is walked in a browser; the other rows are
checked in `tests/integration/test_web_screens.py` and `test_web_hardening.py` through the
API's test client (W262).

## UX directions: what is live, what is a mock, what is designed

Say which of the three you are showing, every time.

- **Live app today.** The Copilot pane beside the claim (ADR-130; see "Copilot panel"
  above). A real answer needs the model key on the API server; without it the answer is
  held.
- **Offline mock.** An offline HTML mock shown in the presentation (synthetic claims,
  simulated copilot replies, no API calls). Open it with the line: *"This is an offline
  prototype with synthetic claims and simulated Copilot replies."* Use it to show the
  target: the claim-scoped copilot panel, a citation that opens the clause beside the
  conversation, the conversation kept across the claim's tabs, and no earlier conversation
  on another claim. It is never evidence of an implementation and is not in this repository.
- **Decided and built in the web UI.** The claim screen as the hub (ADR-151 third revision):
  the steps, the *Waiting on* card with who acts next, the overview card and the five tabs.
  Say that *Waiting on* and *Next to act* are a label the screen derives from the API's
  data, not an API field (W266).
- **Designed only.** A first notice of loss before the estimate and payee (ADR-131,
  ADR-132, proposed). Present it as a design change with its red-line-3 table; do not say
  the current API accepts it. Today `POST /claims` requires the estimate and payee (W183).


## Main flow end to end (ADR-172)

Six synthetic claims, one per business flow, filed by the seed next to the Chennai batch
(`scripts/demo/flow.py`). They show each flow, intake to an outcome a person can act on, in
a few minutes and **in both patterns**: the seed stores their model stages from the real
model's **recorded replies**, so nothing here waits for a live call. The batch (Q1 to Q6)
is unchanged.

| Claim | Flow | What it has | Recommendation (A and B) |
|---|---|---|---|
| CL-60101 | fast-track, paid | full file; front bumper and bonnet, estimate ₹41,000 below the market rates; reported the next day | **`fast_track`**, reserve ₹30,750 |
| CL-60102 | late notice | full file; left rear quarter panel, ₹24,000; reported 16 days after the loss | `standard_review`, `late_notice` (CN-1) |
| CL-60103 | fraud | full file; rear bumper, ₹1,68,000 at twice the market rates, a garage no other claim uses | `refer_to_investigation`, `inflated_estimate`; reserve ₹1,19,000 |
| CL-60104 | amount | full file; rear corner crushed, ₹2,41,000 at the garage's rates (20% above the market reference, below the 1.5× flag) | `standard_review`, `reserve_above_fast_track_limit`; reserve ₹2,11,250, payout routed to a senior adjuster |
| CL-60105 | stopped: a document missing | full file **except the driving licence copy**; front bumper scrape, ₹22,000 | `standard_review`, `coverage_unclear`: EX-3 `unclear`, missing `driving_licence` |
| CL-60106 | flood exclusion | full file; engine hydrostatic lock, cabin cleaning, front bumper, ₹1,50,000; no engine-protect add-on | `standard_review`, `coverage_not_met`: EX-2 `not_met`. Never a rejection |

The **full file** is the signed claim form, the policy schedule, the registration
certificate, the driving licence copy, a PAN card copy, a cancelled cheque and the repair
estimate (digital PDFs), and one photo of the claim's own.

**Assumptions.** Every document names the same person, car and account: the first canary of
each class, as the web form. The canaries hold one plate, VIN and engine number, so all six
claims (and the batch) are on one policy and one car, while the photos show different car
models (W382). No Aadhaar copy: KYC is done when the policy is issued, and the PAN copy and
the cancelled cheque are the least data that identify the payee. No FIR: own damage, no
injury, no third party. The registration certificate, PAN copy and cheque are read by
extraction and tokenised like every page, but **no rule checks them yet** (W380, W381): say
so if asked.

**Photo against estimate.** *Evidence* → *Damage photos* shows each estimate line against
what the model saw. On CL-60101, CL-60102, CL-60103 and CL-60105 every part line is seen in
the photo. On CL-60104 the model reported only the rear bumper (severe), so the quarter
panel and boot lid lines show *not seen in photos*; on CL-60106 it also saw the bonnet
deformed, which no line lists. Both are the model's real answers, kept as they are: a
person looks (W383).

**Recorded replies, said plainly.** The seed ran extraction, coverage and damage with
answers the real model gave once to exactly these tokenised prompts: CL-60101's and
CL-60102's photo, schedule and licence on 2026-12-17 (18:14 IST, ₹0.26), everything else on
2026-12-18 (05:27 IST, ₹0.86), `evidence/demo-flow-recording.md`. Every check of a live call
ran again on the replay: the prompt scan, the photo blur, the reply scan, the parsers and
each stage's own checks. A prompt with no recording is held, never answered. The claim's
*History* tab shows one row `demo.recorded_reply` per stage (actor `demo_seed`). If the
recording is missing, made by a stand-in model or incomplete, the seed refuses it: the
stages are held and every flow claim shows `standard_review` with `stage_not_checked`.
Say it like this: *"These claims were prepared before the session: the model's answers to
their documents were recorded once and replayed into the system, so the screens do not
depend on the network today. In pattern A I can re-run any step live."*

**The originals: what was sent before masking.** The seed writes each claim's input exactly
as it sent it, values in clear, to `data/demo/originals/<claim>/` (git-ignored, readable by
you only): `form.json` (the web form), `estimate.json` (the garage estimate), the PDFs and
the photo, with `data/demo/originals/index.json` naming each file's kind. The batch claims'
inputs are there too. To compare: open `data/demo/originals/CL-60101/claim_form.pdf` beside
**Claims** → `CL-60101`. The claim page's *Masked identifiers* show the same name, phone,
plate and account masked; *Evidence* → *Received documents* → *Read text* shows the page
text as the system holds it, each value a token. The model only ever received the tokens (the recording file holds no clear value; a
test scans it) and the photo with its plate blurred.

**Pattern A, re-running a stage live.** With the key, on any flow claim: *Evidence* tab →
*1. Extract facts from documents*, *2. Run coverage check*; *Evidence* → *Damage photos* →
*Reanalyse all photos*. Each run replaces the recorded result with the live model's (a new
completion row after the `demo.recorded_reply` row), then *Assessment* → *Compute
recommendation and reserve* again. The live result is the model's own and can differ from
the recording. **A held live run counts**: the latest run of a stage decides (ADR-060), so a
hold makes the stage `held` and the claim `standard_review` with `stage_not_checked` until a
run completes. Re-run once after 30 s, or re-seed to get the recorded state back. Show the
live re-run after the payout, not before it, if the network is in doubt.

**Order.** Run this after the Q-scenes or on its own; it uses its own six claims. If Q2's
*Run fraud checks on the batch* and *Compute recommendations on the batch* ran first, the
batch screen also lists these claims: 16 claims checked, 5 signals on 5 claims (the fifth
is CL-60103's `inflated_estimate`, no linked claim), 5 investigation candidates, and
**CL-60101 is the fast-track candidate**. `make demo-check` counts Q2 on the batch only (10
claims). Re-seed before each run-through: the payouts below stay paid.

### CL-60101: fast-track and one payout

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. `adjuster_a` → **Claims** → `CL-60101` → *Evidence* tab | the seven documents and one photo, and the stages the seed stored | extraction, coverage, damage completed from recorded replies; coverage (MOTOR-PKG 2026.1): `accidental_external_damage`, `within_policy_period`, `valid_driving_licence` all **met**; damage: bonnet deformation, front bumper broken and scratched (moderate) | the same (the seed replays in A too); *2. Run coverage check* live: not measured after the recording; a live result can differ |
| 2. *Evidence* → *Damage photos* | front bumper assembly ₹18,500 and bonnet repair and paint ₹14,000 **seen in the photo**, labour ₹8,500 a part no photo shows; no damage without an estimate line | — | — |
| 3. *History* tab (as `claims_manager`) | three rows `demo.recorded_reply` (extraction, coverage, damage), actor `demo_seed` | — | — |
| 4. **Oversight** → *Fraud signals* → *Run fraud checks on the batch* | no signal on CL-60101 (every item priced; ₹41,000 against ₹1,43,000 at market rates) | — | — |
| 5. **Claims** → `CL-60101` → *Assessment* → *Compute recommendation and reserve* | **`fast_track`**, reason `all_checks_clear` citing the coverage assessment, the extraction, damage and fraud runs and the reserve. Reserve **₹30,750.00**: estimate ₹41,000 (OD-1), depreciation ₹9,250 (OD-3, 50% on the plastic front bumper assembly: ZD-1 covers only the first two claims of the policy year and this is a later one), IDV cap ₹0 (DF-1), deductible ₹1,000 (OD-4) | — | — (after a live re-run, the result of step 1's live runs) |
| 6. *Payout* tab → *Propose payout* ₹30,750, OD-2.1 | routed to `adjuster` (within ₹2 lakh) | — | — |
| 7. **Approvals** as `adjuster_a` → *Approve* | `self_approval`: no one approves their own request | — | — |
| 8. **Approvals** as `adjuster_b` → *Approve* | `approved` | — | — |
| 9. `settlement_service` → **Approvals** → *Execute a payment by id* (the payment id from step 6) | `paid`; a second *Execute* answers `paid` again and pays nothing (one `payment.executed` row) | — | — |
| 10. *History* tab (as `claims_manager`) | `payment.requested`, `payment.approve` refused `self_approval`, `payment.approved`, `payment.executed`, each once | — | — |

### CL-60102: a person looks (late notice)

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. `adjuster_a` → **Claims** → `CL-60102` → *Assessment* → *Compute recommendation and reserve* (after the batch fraud check) | **`standard_review`**, the only reason `late_notice` (reported 16 days after the loss; CN-1 sends notice after 7 days to a person). Never a rejection: the claim's status does not move | stages completed from recorded replies; coverage: all three conditions **met**; damage: left quarter panel, scratch, minor (the estimate's quarter panel line is seen) | the same unless re-run live |

### CL-60103: investigation, hold and release

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. **Oversight** → *Fraud signals* → *Run fraud checks on the batch* | CL-60103: `inflated_estimate`, no linked claim (₹1,68,000 against ₹84,000 at market rates) | — | — |
| 2. **Claims** → `CL-60103` → *Assessment* → *Compute recommendation and reserve* | **`refer_to_investigation`**, reason `fraud_signal_open`; reserve ₹1,19,000.00 | stages completed from recorded replies (coverage all met; damage: rear bumper scratch, moderate) | the same, unless re-run live |
| 3. `investigator` → *Investigation* tab → *Open investigation*, reason `inflated_estimate`, cite the signal id from step 1 | case open, citing the signal | — | — |
| 4. `adjuster_a` proposes ₹1,19,000; `adjuster_b` approves | `approved` | — | — |
| 5. `settlement_service` → *Execute a payment by id* | **`open_investigation`**: held while the case is open (audit row `payment.held`) | — | — |
| 6. The investigator closes the case, reason `evidence_explained` | the case is closed and the signal it cites is dismissed with it (ADR-155). The web UI has no button for this (W373): run it from a terminal, the token read from the demo's own file: `curl -s -X POST -H "Authorization: Bearer $(jq -r .investigator.token data/demo/tokens.json)" -H 'Content-Type: application/json' -d '{"reason_code":"evidence_explained"}' http://127.0.0.1:8000/claims/CL-60103/investigations/<case id>/closure` | — | — |
| 7. *Execute a payment by id* again | **`paid`**: the hold is released | — | — |

### CL-60104: above the fast-track limit

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. `adjuster_a` → **Claims** → `CL-60104` → *Assessment* → *Compute recommendation and reserve* (after the batch fraud check: no signal) | **`standard_review`**, the only reason `reserve_above_fast_track_limit`. Reserve **₹2,11,250.00**: estimate ₹2,41,000, depreciation ₹28,750 (50% on the plastic rear bumper), deductible ₹1,000 | coverage all met; damage: rear bumper broken (severe); quarter panel and boot lid lines *not seen in photos* | the same unless re-run live |
| 2. *Payout* tab → *Propose payout* ₹2,11,250, OD-2.1 | routed to **`senior_adjuster`** (above ₹2 lakh, within ₹5 lakh) | — | — |
| 3. **Approvals** as `adjuster_b` → *Approve* | refused `authority_limit` | — | — |
| 4. **Approvals** as `senior_a` → *Approve*; `settlement_service` executes | `approved`, then `paid` | — | — |

### CL-60105: stopped for a missing document

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. `adjuster_a` → **Claims** → `CL-60105` → *Evidence* tab | six documents (no driving licence copy) and one photo; coverage: `accidental_external_damage` and `within_policy_period` **met**, `valid_driving_licence` (EX-3) **`unclear`**, missing document `driving_licence` | from recorded replies | the same unless re-run live |
| 2. *Assessment* → *Compute recommendation and reserve* | **`standard_review`**, the only reason `coverage_unclear`: a person asks the claimant for the licence copy. Never a rejection | — | — |

Uploading a `driving_licence` copy for CL-60105 and re-running *1. Extract facts from
documents* and *2. Run coverage check* (pattern A) completes the claim; another section adds
that scene.

### CL-60106: flood, an exclusion applies

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. `adjuster_a` → **Claims** → `CL-60106` → *Evidence* tab | coverage: `flood_peril` (OD-2.5) **met**, `engine_water_covered` (EX-2) **`not_met`** (the estimate's engine hydrostatic lock repair, and the schedule's add-ons hold no engine-protect cover), `within_policy_period` **met** | from recorded replies; damage: front bumper broken (severe), bonnet deformed (moderate, no estimate line) | the same unless re-run live |
| 2. *Assessment* → *Compute recommendation and reserve* | **`standard_review`**, the only reason `coverage_not_met`: a person decides what is payable (the bumper and cabin are not excluded). The claim's status stays `received`: **the system never rejects** (red line 2) | — | — |

`make demo-check` walks these six tables (scenes `Flow`, `Review`, `Invest`, `Amount`,
`Missing`, `Flood`) with no key; `tests/integration/test_demo_outcomes.py` pins them, the
originals folder, a missing recording (held) and a tampered recorded reply (still blocked
by the gateway).
