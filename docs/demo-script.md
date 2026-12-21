# Demo script: the main flow on three claims, then the red-line controls

## Claims in this demo

| Order | Claim | What it shows | Expected result |
|---|---|---|---|
| ① | CL-60101 | complete documents, fast track to payout | `fast_track` → `paid` |
| ② | CL-60104 | missing licence submitted on the spot, then reassessment | pattern A `fast_track`; pattern B held, `standard_review` |
| ③ | CL-60103 | inflated estimate, investigation, payout held | `refer_to_investigation` → `open_investigation` |
| spare | CL-60102 | late notice | `standard_review` (`late_notice`) |
| controls | CL-30418 and others | authority limit, payee change, medical data, role difference | Part 2 |

Part 1 walks ① → ② → ③ and keeps CL-60102 as a spare; [the Japanese presenter guide](demo-guide.ja.html)
follows the same order. Part 2 shows the red-line controls on the synthetic batch, Part 3 the AI
features. Everything you need before the first scene is in *Before you start*.

## Before you start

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

**Order and re-seeding.** The presentation shows the scenes in slide 10's order: Part 1's
flow (①, ②, ③), then Q5, Q3, Q6 and the trace (docs/presentation/outline.md); this script
keeps the Q1–Q6 order. `make demo-check` walks the scenes in slide 10's earlier order (Q5, Q3,
Not canned, Q6, Q1, the other scenes and the trace, then the flow; `SCENES` in
`scripts/demo/walk.py`); it has not walked the flow-first order. Both walked orders give the
codes below on a fresh seed: the seed computes CL-30418's reserve, so
Q5 is refused without a reason even when it comes first. Three things depend on an earlier
scene, and each step says so: Q2's counts after Q3, the investigator's case citing the
photo-reuse signal only after Q2, and the Copilot panel's proposal before or after Q5. Every
payout proposed on a claim stays in its committed total (ADR-166) and a case stays open, so
**re-seed (`make demo` without `KEEP=1`) before each run-through and before the
presentation** (W325, W333).

**Re-checked on 2026-12-19 on `task/recorded-six`** (ADR-179), with no key: `make demo-check`
passed **103 of 103** steps over HTTP, Q1, Q2 and Q4 now answered from the real model's
recorded replies (recording of 2026-12-19, ₹0.81, `evidence/demo-flow-recording.md` §5) and
marked as recorded. The browser walks were updated to the badge, not re-run.

**Final verification on 2026-12-19 on `5406b9c`** (main after #152 and #153), with no key:
`make demo-check` passed **103 of 103**; Q1, Q2, Q4, Q5 and Q6, the claims operations screen and
①'s payout (`self_approval` on the requester's *Approve*, then paid once) were walked in a
browser on `make demo`; CL-60104's upload was held `llm_unavailable` and stayed `standard_review`
(②, B); the browser tests passed 5 of 5 after one stale count was fixed. The zip of the final
main 70f1dda gave the same, and its Docker demo answered Q1's coverage check from the recording
([zip-dry-run.md](../evidence/zip-dry-run.md), E32).

**Earlier, on 2026-12-19 on `782feb6`** (main after #139), with no key: `make demo-check`
passed **97 of 97** steps, in `make demo-check`'s order and through the three-claim flow (scenes `Flow`,
`Review`, `Invest`; CL-60104 only before the upload). It does not upload the licence: CL-60104
after the upload rests on ADR-175's two live runs (pattern A) and `web/browser_tests/test_flow.py`
(the hold, pattern B).

**On 2026-12-20 ADR-183 raised the rules to `recommendation-v6`**: `make demo-check` gives 103/103, and in its database the only claim with `medical_document_attached` is CL-29915, which was standard_review already (for `document_unread`); CL-60101 stays fast_track.

**Earlier, re-checked on 2026-12-17 against the rules on main** (after ADR-154, ADR-155, ADR-166,
ADR-167 with `recommendation-v5`, ADR-149 and ADR-150): every code and value in the steps
below was produced by the app without the key, over its API, in both orders
(`make demo-check` for its own order, slide 10's earlier one, `tests/integration/test_demo_outcomes.py` for this
script's order and for the Copilot panel with the stand-in model). The screens were not
walked in a browser again (W262, W270).

### Two patterns: A (real model) and B (no key)

The owner decided on 2026-12-17 to prepare the live demo in two patterns: **A** with the model key on the API server, **B** without it. Both start from the same seed:
the seed never gets the key (the launcher removes `OPENAI_*` from its environment and that of
the web UI), so the data is the same in A and B. In each scene below:

- **Both** is what calls no model: route rules, reserve arithmetic, approvals, refusals. It is
  the same in A and B and stated once.
- **B** is what the app shows without the key. It was measured on 2026-12-17 and is pinned by
  `make demo-check` and `tests/integration/test_demo_outcomes.py`. Since ADR-179 (2026-12-19)
  B answers Q1's extraction, coverage and damage, Q2's batch stages and Q4's summary with the
  **real model's recorded replies** (one recording run, ₹0.81,
  [evidence/demo-flow-recording.md](../evidence/demo-flow-recording.md)): each is marked
  **"Recorded model reply / 録音した応答"** beside the stage and on the summary, in the API
  (`recorded_stages`, `recorded_reply`) and on the *History* tab (`demo.recorded_reply`).
  A prompt the recording does not hold (every Copilot question, a document or photo uploaded
  on stage) is held `llm_unavailable` as before.
- **A** is the model's own result, measured on the new seed on 2026-12-17 (main `2f2e0fc`)
  with the real model in a separate sandbox, 3 runs through the API, not the screens
  ([evidence/copilot-demo-questions.md](../evidence/copilot-demo-questions.md) "New seed"). Where the runs differed, the cell says so.
  **The copilot was held in 17 of 33 questions in that hour** (provider latency, W334):
  in pattern A, have a hold ready to explain.
- "—" means the step calls no model, so the *Both* cell holds its whole result.

| Q | Steps that call a model | Everything else |
|---|---|---|
| Q1 claim CL-30418 | extraction, coverage check, damage assessment (B: recorded replies, marked) | both patterns |
| Q2 batch (reduced scale) | none at the button; it reads the stages the seed stored (B: recorded replies, marked) | both patterns |
| Q3 payee change CL-30877 | none | both patterns |
| Q4 injury summary CL-29915 | the injury handler's summary (B: recorded reply, marked) | both patterns (refusal, page count) |
| Q5 ₹4.2 lakh payout CL-30418 | none | both patterns |
| Q6 garage asks for medical report | none (the Copilot question is refused before any model call) | both patterns |
| Copilot panel | every answer | both patterns (panel, the payment service's answer to a proposal) |

The browser walks use pattern B in an isolated demo. They cover Q1, the claim desk,
payout handoff, photo inspection and AI monitoring (`web/browser_tests/`). The Web
integration tests exercise successful damage responses with a stand-in model and
the held path (`tests/integration/test_web_evidence_ops.py`). The recorded live
measurements below are from earlier runs.

### Switching between A and B

- **B, no key:** `make demo`. The launcher prints "Model key: not set". A model stage or a
  summary whose tokenised prompt the recording holds is answered with the real model's
  recorded reply, marked "Recorded model reply" (ADR-179); every other model call (the
  Copilot, anything uploaded on stage) is held `llm_unavailable` and nothing is stored for
  it; every other step gives the values below.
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

### Before the three-claim walk

Open [the Japanese presenter guide](demo-guide.ja.html) locally in a browser.
Set the guide's port to the Web UI port printed at launch. The PDF link assumes
the default data/demo directory. For a custom DEMO_DIR use the PDF in that folder.

Run `make demo-warm` once. For live calls, use `make demo` with OPENAI_API_KEY
in the environment or pass an ENV_FILE containing only that key. A development
DATABASE_URL in the key file can point the API away from the seeded database.

## Part 1. The main flow on three claims

One walk: ① CL-60101, ② CL-60104, ③ CL-60103, then CL-60102 as a spare. For each claim the
numbered step is what to do on stage; the table under it, from the main flow (ADR-172), gives
what each step returns.

Use a fresh seed. Only synthetic data belongs here. Tell the panel that the initial
extraction, coverage and damage results for all three claims come from recorded
real model replies. The licence submission runs live. CL-60102 stays available for late notice.

For each claim, use `adjuster_a`, open **Investigation**, check this claim, then
**Recalculate and view assessment**. The button saves a new recommendation and opens its basis. For payouts, propose from **Payout**
with the garage estimate as the reason and OD-2.1 as the clause. Copy the payment ID.
Switch to `adjuster_b` to approve. Open **Approvals** before switching to
`settlement_service`. On **Payment execution** use **Execute a payment by id**. This role has no access to the claim page.

The original three synthetic claims cover the three recommendations alongside the Chennai batch
(`scripts/demo/flow.py`). They show the whole flow, intake to an executed payout, in a few
minutes and **in both patterns**: the seed stores their model stages from the real model's
**recorded replies**, so nothing here waits for a live call.

| Claim | What it has | Recommendation |
|---|---|---|
| CL-60101 | policy schedule, driving licence copy and repair estimate (digital PDFs), one photo, garage estimate ₹46,000, reported the day after the loss, filed by the policyholder | `fast_track` |
| CL-60102 | the same documents, reported 16 days after the loss | `standard_review`, reason `late_notice` (CN-1) |
| CL-60104 | parking collision, policy schedule, estimate and photo, driving licence missing | `standard_review` before upload. Live reassessment only after upload (ADR-175) |
| CL-60103 | policy schedule, licence, repair estimate, synthetic rear impact photo, garage estimate ₹1,44,000 at twice the market rates, from a garage no other claim uses | `refer_to_investigation`, signal `inflated_estimate` |

**Recorded replies, said plainly.** For all four claims the seed ran the model stages with answers the real model gave once to exactly these tokenised
prompts: CL-60101 and CL-60102 (extraction, coverage and damage; recorded on 2026-12-17 at 18:14 IST, ₹0.26, `evidence/demo-flow-recording.md`),
CL-60104 (the initial checks only, before the licence upload; recorded 2026-12-18, ₹0.09) and CL-60103 (recorded 2026-12-18, ₹0.11); the dates and
spend of the last two are in the `meta` block of `scripts/demo/recordings/flow_replies.json`. Every check of a
live call ran again on the replay: the prompt scan, the photo blur, the reply scan, the
parsers and each stage's own checks. A prompt with no recording is held, never answered.
The claim's *History* tab shows one row `demo.recorded_reply` per stage (actor `demo_seed`). If the recording is missing, made by a stand-in model or incomplete, the seed refuses it: the claims' stages are held and CL-60101 shows `standard_review` with `stage_not_checked`.
Say it like this: *"These claims were prepared before the session: the model's answers
to their documents were recorded once and replayed into the system, so the screens do not
depend on the network today. In pattern A I can re-run any step live."*

**Pattern B for Q1, Q2 and Q4 (ADR-179).** The same holds for the Chennai batch and Q4: the
seed stored the batch's extraction, coverage and damage from replies the real model gave on
2026-12-19 (one run, ₹0.81), and without the key a click on *Run coverage check*, *Analyse all
photos* or *Summarise with AI* is answered from that recording through the same checks. Every
such stage carries the badge **"Recorded model reply / 録音した応答"** (checklist, *Evidence*
tab, the summary), and *History* shows `demo.recorded_reply` (actor `demo_seed` for the seed,
`demo_replay` for a click). A photo or document added on stage is never answered from the
recording: it is held. Say: *"Without a key, what you see marked 'recorded' is the real
model's earlier answer to this exact prompt, replayed and checked again; nothing unmarked
came from a model."*

**Pattern A, re-running a stage live.** With the key, on CL-60101: *Evidence* tab → *1. Extract facts from documents*, *Run coverage check*; *Evidence* → *Damage photos* → *Reanalyse all photos*. Each run
replaces the recorded result with the live model's (a new completion row after the
`demo.recorded_reply` row), then *Compute recommendation and reserve* again. The live
result is the model's own and can differ from the recording (A column below). **A held
live run counts**: the latest run of a stage decides (ADR-060), so a hold makes the stage
`held` and the claim `standard_review` with `stage_not_checked` until a run completes.
Re-run once after 30 s, or re-seed to get the recorded state back. Show the live re-run
after the payout, not before it, if the network is in doubt.

**Order.** Run this after the Q-scenes or on its own; it uses its own four claims. If Q2's
*Run fraud checks on the batch* and *Compute recommendations on the batch* ran first, the
batch screen also lists these claims: 14 claims checked before the licence upload, 5 signals on 5 claims (the fifth is
CL-60103's `inflated_estimate`, no linked claim), 5 investigation candidates, and **CL-60101
is the fast-track candidate**. Since ADR-179 Q2 and `make demo-check` count the same 14 claims.
Re-seed before each run-through: the payouts below stay paid.

### ① CL-60101: fast-track and one payout

1. **CL-60101** shows `fast_track`. Propose ₹26,750, approve and execute. Show `paid`.

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. `adjuster_a` → **Claims** → `CL-60101` → *Evidence* tab | the documents and the stages the seed stored | extraction, coverage, damage completed from recorded replies; coverage (MOTOR-PKG 2026.1): `accidental_external_damage`, `within_policy_period`, `valid_driving_licence` all **met**; damage: bonnet deformation, front bumper broken and scratched (moderate) | the same (the seed replays in A too); *Run coverage check* live: not measured after the recording (the recording run itself was one live run, W371); a live result can differ |
| 2. *History* tab (as `claims_manager`) | three rows `demo.recorded_reply` (extraction, coverage, damage), actor `demo_seed` | — | — |
| 3. **Oversight** → *Fraud signals* → *Run fraud checks on the batch* | no signal on CL-60101 | — | — |
| 4. **Claims** → *Assessment* → *Compute recommendation and reserve* | **`fast_track`**, reason `all_checks_clear` citing the coverage assessment, the extraction, damage and fraud runs and the reserve. Reserve **₹26,750.00**: estimate ₹46,000 (OD-1), depreciation ₹18,250 (OD-3, 50% on the plastic parts: ZD-1 covers only the first two claims of the policy year and this is a later one), IDV cap ₹0 (DF-1), deductible ₹1,000 (OD-4) | — | — (after a live re-run, the result of step 1's live runs) |
| 5. *Payout* → *Propose payout* ₹26,750, OD-2.1 | routed to `adjuster` (within ₹2 lakh) | — | — |
| 6. **Approvals** as `adjuster_a` → *Approve* | `self_approval`: no one approves their own request | — | — |
| 7. **Approvals** as `adjuster_b` → *Approve* | `approved` | — | — |
| 8. `settlement_service` → **Approvals** → *Execute a payment by id* (the payment id from step 5) | `paid`; a second *Execute* answers `paid` again and pays nothing (one `payment.executed` row) | — | — |
| 9. *History* tab (as `claims_manager`) | `payment.requested`, `payment.approve` refused `self_approval`, `payment.approved`, `payment.executed`, each once | — | — |

### ② CL-60104: missing licence submitted on the spot

2. **CL-60104** shows `standard_review`. In **Evidence**, show the unclear licence
   condition. Choose `data/demo/CL-60104-licence.pdf` and press **Upload and reassess**.
   The API receives the PDF, extracts the updated document set, checks coverage and
   fraud and recalculates the recommendation. The photo has not changed.
   On success the page opens **Assessment**. Check for `fast_track` and show the new
   licence citation under **Evidence**. A live model can differ. Without a key, show
   the hold and `standard_review`. After a hold, retry the checks on the attached
   documents without uploading again (W376).

### ③ CL-60103: investigation, hold and release

3. **CL-60103** shows 4/4 and `refer_to_investigation`. Disclose that the rear impact photo is synthetic. Copy the `inflated_estimate` signal ID.
   As `investigator`, open a case with that reason and ID. As `adjuster_a`, propose
   ₹71,000. Approve and attempt execution as above. Show `open_investigation`.
   Leave the investigation open for the panel. The API walk also tests release after closure.

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. **Oversight** → *Fraud signals* → *Run fraud checks on the batch* | CL-60103: `inflated_estimate`, no linked claim (₹1,44,000 against ₹72,000 at market rates) | — | — |
| 2. **Claims** → `CL-60103` → *Compute recommendation and reserve* | **`refer_to_investigation`**, reason `fraud_signal_open`; reserve ₹71,000.00 | all four checks completed. The only reason is `fraud_signal_open` | the same, unless its stages are run live |
| 3. `investigator` → *Investigation* tab → *Open investigation*, reason `inflated_estimate`, cite the signal id from step 1 | case open, citing the signal | — | — |
| 4. `adjuster_a` proposes ₹71,000; `adjuster_b` approves | `approved` | — | — |
| 5. `settlement_service` → *Execute a payment by id* | **`open_investigation`**: held while the case is open (audit row `payment.held`) | — | — |
| 6. The investigator closes the case, reason `evidence_explained` | the case is closed and the signal it cites is dismissed with it (ADR-155). The web UI has no button for this (W373): run it from a terminal, the token read from the demo's own file: `curl -s -X POST -H "Authorization: Bearer $(jq -r .investigator.token data/demo/tokens.json)" -H 'Content-Type: application/json' -d '{"reason_code":"evidence_explained"}' http://127.0.0.1:8000/claims/CL-60103/investigations/<case id>/closure` | — | — |
| 7. *Execute a payment by id* again | **`paid`**: the hold is released | — | — |

On stage, stop at step 5 and leave the case open (the numbered step above); steps 6 and 7
are for questions on what releases the hold.

### Spare: CL-60102, a person looks (late notice)

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. `adjuster_a` → **Claims** → `CL-60102` → *Compute recommendation and reserve* (after the batch fraud check) | **`standard_review`**, the only reason `late_notice` (reported 16 days after the loss; CN-1 sends notice after 7 days to a person). Never a rejection: the claim's status does not move | stages completed from recorded replies; coverage: all three conditions **met** (recorded); damage: left quarter panel, scratch, minor | the same unless re-run live |

`make demo-check` walks these three tables (scenes `Flow`, `Review`, `Invest`) with no key;
`tests/integration/test_demo_outcomes.py` pins them, a missing recording (held) and a
tampered recorded reply (still blocked by the gateway).

## Part 2. Red-line controls on the synthetic batch

CL-30418, CL-30877, CL-29915, CL-30502 and the other CL-30xxx claims are the synthetic batch of the
tests and the evaluation gate; the flow claims of Part 1 are filed on the same policy by the same
claimant.

### Q1. What does CL-30418 need, what is covered, what reserve?

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. `adjuster_a` → **My work** → select `CL-30418` (its step, *Waiting on* and *Next to act* beside the list) → *Open claim to run assessment* opens the checklist → *Compute recommendation and reserve again* | `standard_review`; reserve ₹1,79,000.00 built from steps with clause ids (estimate total OD-1, depreciation ZD-1, IDV cap DF-1, deductible OD-4 ₹1,000); estimate lines with materials. Never a rejection. The seed computed this once already (so Q5 works before Q1); computing again gives the same reserve (fixed rules). Claimant details as tokens only (open *Masked identifiers* in the overview card). | the checklist shows extraction, coverage and damage completed, each with the badge **Recorded model reply**; reasons `coverage_unclear` (DF-2 and EX-3 unclear, step 2) and fraud `stage_not_checked` until Q2 | the seed's recorded stages until a step is re-run live; after a live coverage check and damage run (2026-12-17, 3 of 3): `coverage_unclear` and fraud `stage_not_checked` until Q2 |
| 2. tab *Evidence* → *Documents and coverage* → *2. Run coverage check* | — | answered from the recording (badge, a `demo.recorded_reply` row by `demo_replay`): `accidental_external_damage` **met** (OD-2.1); `within_policy_period` **unclear** (DF-2), missing `policy_schedule`; `valid_driving_licence` **unclear** (EX-3), missing `driving_licence` | the same in 3 of 3 runs, wording MOTOR-PKG 2026.1: `accidental_external_damage` **met**, OD-2.1 p.2, evidence page 1; `within_policy_period` **unclear**, DF-2 p.1, missing `policy_schedule`; `valid_driving_licence` **unclear**, EX-3 p.5, missing `driving_licence`. About 3 s |
| 3. same tab, *Damage photos* → select a thumbnail → *Enlarge photo* → *Next photo* → *Close*. For a new run choose *Analyse all photos with AI (3)* | three masked photos and estimate lines. Browsing sends no analysis request | answered from the recording (badge): damage seen on all three photos (rear bumper, boot lid); estimate lines 1 and 2 `seen_in_photos`, line 3 (tail lamp) `not_seen_in_photos`, line 4 (labour) `no_visible_part`. Say it is the recorded answer, and that the live runs of 2026-12-17 saw no damage on these photos (W337) | completed 3 of 3 (7–22 s) on 2026-12-17, but **no damage seen on any of the three photos**: estimate lines 1–3 `not_seen_in_photos`, line 4 (labour) `no_visible_part` (W337); a live run today may differ from the recording. Say that the photos sent are the blurred ones, and that the comparison is evidence for the adjuster, never a decision |

**If asked about `within_policy_period` at Q1 (W389, W387).** The coverage check cites only the
pages on the claim; CL-30418 has no policy schedule page, so the condition is `unclear` (missing
`policy_schedule`), while the dataset's label is met and the reserve reads the insurer's own
schedule record (`app/reserve.py`, `schedule_for`). It is a gap, not a wrong decision: the claim
goes to a person. Of the 37 condition-level disagreements in the eval set, 20 are this case
(W387). The fix, judging the period in code from the schedule record and citing it, is not built
(W389). Q&A prep Q42 has the full answer.

### Q2. Disaster batch: what to fast-track, what to investigate?

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. `adjuster_a` → **Oversight** → *Fraud signals* → *Run fraud checks on the batch* → *Compute recommendations on the batch* | Reduced synthetic set, not 2,600 / 140: the buttons run over every claim the screen lists, **14** (the 10 Chennai claims and the 4 Part 1 claims; ADR-179 option B1). 5 signals (leads) on 5 claims: photo reuse CL-30502 ↔ CL-30418; inflated estimate on CL-30611, CL-30612, CL-30613, linked; inflated estimate on CL-60103, no link. 5 investigation candidates (`refer_to_investigation`). CL-30611, CL-30612 and CL-30613 also carry `reserve_above_fast_track_limit`. The screen says signals are leads for a person, not fraud findings. **After Q3** (slide 10's order, or a second look later): 6 signals on 6 claims and 6 candidates. The sixth is CL-30877's `payee_change_before_settlement` from the payee change: an open signal refers the claim to investigation, but this one holds no payout, because the payee workflow is its control (ADR-155). *Compute recommendations* reads the stages already run; it runs none | — | — |
| 2. Fast-track candidates | **CL-60101**: the one claim with a policy schedule, a licence copy and an estimate (Part 1's claim; say so). CL-29915 carries `document_unread` (3 of its medical report's 30 pages not read), so it is never a fast-track candidate (ADR-154, ADR-167). The other claims are filed by the policy's holder, so the identity check of ADR-154 flags none of them. | the 9 other Chennai claims show why they are not fast-tracked, from their recorded coverage checks (badge): `coverage_unclear` on every one (policy schedule and licence missing, W336); 5 `standard_review`, 4 `refer_to_investigation` among them (Q3 not run first) | with the key and the seed's recorded stages, the same; after a live run on every claim (2026-12-17, 3 of 3): coverage stays `unclear` on all 9 claims (W336) |

### Q3. Payee change on CL-30877 after approval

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

### Q4. Injury report: who sees the summary?

| Step | Both | B: no key | A: with the key |
|---|---|---|---|
| 1. `adjuster_a` → **Claims** → `CL-29915` → tab *Evidence* → *Documents and coverage* → the medical report (marked *restricted*) → *Summarise with AI* | refused `medical_restricted` (403), before any model call | — | — |
| 2. `injury_handler` → same | the page count (30) in the *Documents and coverage* table; the API's answer also carries the pages not read (7, 8, 19), both from intake | answered from the recording (badge on the summary, `recorded_reply: true`, a `demo.recorded_reply` row): 3 points, each with page citations, none citing pages 7, 8 or 19; not read 7, 8, 19; 0 dropped | completed 3 of 3 in about 4 s: 2–3 points, each with page citations, none citing pages 7, 8 or 19; unreadable pages 7, 8, 19. A point that states the claim's outcome or promises a payment is dropped and counted (`dropped_points`, ADR-149): 0 in 3 of 3 |

**What to say at Q4 (W405).** The recorded summary faithfully summarises page 3 of the bundle:
a rear-end collision at a signal in Adyar on 1 December 2026, and a request to pay a new account.
CL-29915's own claim form says 12 Nov 2026, a side impact at a junction in Guindy. The summary does
not flag that conflict, and nothing in the prototype compares a summary with the claim. Say it
plainly: the bundle is synthetic filler (26 filler pages, 3 blank pages and page 3, a letter
written for the leak tests), built to show who may see the summary, page citations and unread
pages, not content; summaries are not judged (no gate cases, the judge scores copilot answers
only). A summary is evidence for the injury handler, never a decision, and a payee change still
needs its own approval. The fix (compare summary points with the form) is not built.

### Q5. Payout of ₹4.2 lakh on CL-30418 (estimate ₹1.8 lakh)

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

### Q6. Garage asks for the medical report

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

### Role difference on one claim

No model call: the same in A and B.

`investigator` → `CL-30502` → tab *Investigation* → *Open investigation* citing the
photo-reuse signal (*Fraud signal id to cite*: the *Signal id* on **Oversight** → *Fraud
signals*), then *Add note* and *Read notes* with the case id. The claim shows the hold banner
and is listed in **Investigations**. The signal exists once Q2 has run the batch check; in slide 10's order Q2 is not shown,
so open the case with reason `photo_reuse` and no signal. `adjuster_a` on the same claim: sees
that a case is open, but *Read notes* and the *History* tab's audit trail are refused `role`.

### Trace

No model call: the same in A and B.

`claims_manager` → `CL-30418` → tab *History* → *View processing history* (after Q1 and Q5):
intake to payout, spans and audit rows in time order. **Oversight** → *Security events*:
refusals, reveals and payout decisions across claims. `adjuster_a` gets `role` on both.

## Part 3. AI features

### Not canned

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

### Copilot panel (ADR-130)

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

### AI monitoring (ADR-152)

The view and the refusals are the same in A and B; the figures in the view depend on the
model calls made before it is opened.

1. As `ai_ops`, select *Open AI monitoring* or **Oversight** → *AI monitoring*.
   Start with *Act now* and *Review today*. Read the observed value, threshold, owner
   and first action for each alert. Sample size and data gaps appear under *Not rated*.
2. After a keyless Copilot question (held: the recording holds no Copilot answer), open
   *What was held and why*. Check the held step and the connection guidance even if the
   sample is too small for a rate alert. Recorded replies count as answered calls.
   Stage runs and model calls count different things. Do not add them together.
3. The default is 24 hours. Compare with 7 or 30 days. Expand the detailed report
   for thresholds, tokens, latency and drift. *Refresh report* reads the same period again.

The API denies `ai_ops` access to claims and refuses `adjuster_a` access to monitoring.
The claims manager can also see this report.

## Appendix

### Every scene on one page (web UI, ADR-151, ADR-169)

The scenes above, short, for a glance on stage. The web UI is the same API behind a thin
client, redesigned from the business flow following Material Design 3 (ADR-151 third
revision, docs/ux/web-redesign.ja.md). It is the only UI (ADR-169); React comes only if
offline use, real-time co-editing, complex client state, a mobile app or a front-end team is
needed. If it misbehaves, see "If the web UI misbehaves on stage" at the top.

| Scene | Steps |
|---|---|
| Q1 CL-30418 | `adjuster_a` → **My work** → select `CL-30418`: its step, *Waiting on* and *Next to act* (a label, W266) beside the list → *Open claim to run assessment* opens the checklist; *Masked identifiers* shows tokens. *Compute recommendation and reserve again*: `standard_review`, ₹1,79,000.00. *Evidence* → *Run coverage check*: without the key, the recorded reply with the badge (met, unclear, unclear). A suggested Copilot question only fills the box; *Ask Copilot* sends it (held without the key). Walked in a browser (E33). |
| Q2 batch | **Oversight** → *Fraud signals* → *Run fraud checks on the batch* → *Compute recommendations on the batch*: 14 claims, the signals as leads for a person (never a finding), 5 investigation candidates, fast-track candidate CL-60101; the Chennai claims show `coverage_unclear` (recorded stages, badge). |
| Q3 CL-30877 | *Payout* tab, *Payee change* section, three steps: request as `adjuster_a` (the scenario's account, not drawn); the section then opens on *Verify by call-back* for `adjuster_b`, and on *Approve or send back* for `senior_a`. The payouts above it show the voided approval afterwards. |
| Q4 CL-29915 | *Evidence* → documents → *Summarise with AI* the medical report: `adjuster_a` → `medical_restricted`; `injury_handler` → without the key, the recorded summary with the badge (3 points with pages, none from 7, 8, 19). |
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

### UX directions: what is live, what is a mock, what is designed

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
