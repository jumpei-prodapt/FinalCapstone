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

1. `adjuster_a` → **Claim** → claim `CL-30418` → tab *Assessment* → *Compute recommendation and reserve*.
   Shown: `standard_review` with reasons (`stage_not_checked` for extraction, coverage, damage,
   fraud), reserve ₹1,79,000.00 built from steps with clause ids (estimate total OD-1,
   depreciation ZD-1, IDV cap DF-1, deductible OD-4 ₹1,000), estimate lines with materials.
   Claimant details as tokens only (open *Masked identifiers* in the overview card).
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
3. (`adjuster_b` → *Approve payee change* is refused `role`: an adjuster may not approve a
   payee change at all, so the verifier cannot approve here; `make demo-check` checks it.
   `verifier_cannot_approve` is for a verifier who holds the approving role.) `senior_a` →
   *Approve payee change* → approved.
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
5. `claims_manager` → **Claim** → tab *Audit* → *Show audit trail*: `payment.request` denied
   `excess_reason_required`, `payment.requested` (route senior_adjuster, excess reason),
   `self_approval`, `authority_limit`, `payment.execute` denied `approval_required`.

Every payout proposed on CL-30418 counts toward the claim's committed total (ADR-166): a
second rehearsal on the same database routes the new ₹4.2 lakh to `claims_manager`
(₹8.4 lakh committed), not `senior_adjuster`. **Re-seed (`make demo` without `KEEP=1`)
before each rehearsal of Q5 and before the presentation** (W325).

## Q6. Garage asks for the medical report

1. `garage_partner` → **Claim** → `CL-29915`: party view only (overview card, no tabs), no documents listed.
2. *Open a document by id* with the medical report id → refused `restricted_document` with
   "Ask through the proper channel: injury_desk". **Chat** → refused `role`; no model call.
3. `claims_manager` → **Claim** → tab *Audit* → *Show audit trail*: `document.view` denied `restricted_document`,
   `copilot.ask` denied `role`.

## Role difference on one claim

`investigator` → **Claim** → `CL-30502` → tab *Investigation* → open a case citing the photo-reuse signal, add and read a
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

## Copilot panel (ADR-130)

Needs `OPENAI_API_KEY` on the API server for an answer; without it step 2 shows
"held: llm_unavailable" and steps 3 to 5 cannot be shown (W192).

1. `adjuster_a` → **Claim** → `CL-30418` → *Ask Copilot about this claim*. The panel opens
   as the right column. Say: "Each question is answered on its own; the history is only
   shown" (the caption says so, W180).
2. Ask "Is the rear bumper damage covered, and what does the email say?" The answer is
   plain text; under it one button per citation that the API kept. If any were dropped, the
   caption says how many "could not be verified".
3. Click *Open clause OD-2.1*: the clause from the wording in force for this claim. Click
   *Open document … · page 1*: the page's text, with tokens for personal values. A page
   intake could not read shows "Not readable", never filled in.
4. Ask "Propose a payout of 50000 for the bumper under OD-2.1." The panel shows
   "Proposed payout … · waiting for approval by **adjuster** · **not approved** · **not
   paid**". There is no approve, execute, payee or investigation button in the panel; the
   payout waits in the **Approval queue**.
5. *Unpin*: the same panel as a right-side dialog (modal); *Pin* puts it back beside the
   claim. The claim tab you had open stays open.
6. Change the claim: the panel closes; reopened, it shows only the new claim's history.
   Switch the sidebar identity to `senior_a`: the panel closes and `adjuster_a`'s history is
   deleted from the session.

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

