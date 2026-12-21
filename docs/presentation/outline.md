# Presentation outline: 10-minute design talk and live demo

**Numbers first read on 2026-12-16 (main at `a841025`, after #82); test, ADR, leakage-test and weakness counts, plates and the demo order re-read on 2026-12-19 (main at ea35826 and 4a5167e); the test and ADR counts re-read again on 2026-12-21 (main at 094f0bb, CI run 50687754102). Each value names its own date and commit.** Every number comes from `evidence/` ([index](../../evidence/README.md)); where this page and `evidence/` differ, `evidence/` is right.

For the panel presentation (Teams, recorded). The owner builds the slides; this
page is the content. Talk in English. Each slide: key message, bullets, evidence, speaker
notes (about 40–60 seconds read aloud).

**State:** written on 2026-12-16 from `main` at `f19cd20`; every number refreshed on
2026-12-16 from `main` at `f9c6454` (after #73–#81), each re-read from the source
named beside it. The live red team (#61), real-photo damage and plates (#62), AI monitoring
(#63), the near-real data run (#66) and the plate-leak fix (#71) are all on main now. Test
and ADR counts re-measured after the workbench pull request #82 merged (main at `a841025`).
What can still change before the freeze (Thu 2026-12-17 20:00 IST): the owner's real-model
judge run (slide 5) and the counts of any later merge (slide 2). The checklist at the end of
this page lists each number, its value today and where to re-read it.

**Rules for every number on a slide:** say where it was measured (synthetic data, recorded
replies, one laptop) in the same breath. Never say "more accurate than X", "X cannot do Y"
or "ROI is N%" ([business-case.md §2.6](../business-case.md)).

## Timing

| # | Slide | Time |
|---|---|---|
| 1 | Problem and users | 0:00–1:00 |
| 2 | Scope: what runs today | 1:00–2:00 |
| 3 | Architecture and trust boundaries | 2:00–3:15 |
| 4 | The three red lines: enforced and evidenced | 3:15–4:45 |
| 5 | AI quality numbers | 4:45–6:00 |
| 6 | Capacity and cost | 6:00–7:15 |
| 7 | Market fit and baseline | 7:15–8:15 |
| 8 | Failure points, found and open | 8:15–9:15 |
| 9 | Roadmap to a pilot | 9:15–10:00 |
| 10 | Demo plan (then switch to the web UI) | after the talk |

---

## Slide 1. Problem and users

**Key message:** Adjusters spend their time reading documents and checking wording; a
copilot can do the reading, but in India it must never leak personal data, never reject a
claim and never move money on its own.

- The brief's insurer: 6 million policies, **4,000 claims a day, 40,000 a day after a
  disaster**, 1,500 concurrent adjusters and partners ([business-case.md §2.1](../business-case.md), source S1).
- Users: adjusters, senior adjusters and claims managers (approvals), investigators (SIU),
  injury handlers, garages and the settlement service: 12 demo roles
  ([README](../../README.md), *Run the API and the web UI*).
- MVP scope: **personal own-damage claims only** (two-wheelers and private cars); in
  FY2023-24 India paid 94,99,832 motor OD claims for ₹27,302 crore; personal lines are
  49.2% of OD policies ([business-case.md §2.0](../business-case.md), GI Council Yearbook, S31).
- Constraints that shape the design: IRDAI Master Circular 2024 (no rejection for missing
  documents or late notice), DPDP Act 2023, data kept in India ([business-case.md §2.5](../business-case.md)).

**Evidence:** [docs/business-case.md](../business-case.md) §2.0, §2.1, §2.5.

**Speaker notes:** A motor insurer in India gets four thousand claims on a normal day and
ten times that after a flood. The brief says adjusters spend most of that time reading
documents and checking policy wording. So the obvious idea is an AI copilot that reads for
them. The hard part is not the reading. It is three things the regulator and the customer
care about: personal data must not leak to a model or a log, a claim must never be rejected
by a machine, and money must never move without the right person approving it. I scoped
the MVP to personal own-damage claims, cars and two-wheelers, because that is where claim
volume, standard wordings and payee-change fraud meet. Commercial vehicles are a bigger premium
pool and I say so; they are out of scope on purpose.

---

## Slide 2. Scope: what runs today

**Key message:** One thin end-to-end slice runs, from intake to an approved payout, and
every capability is labelled built, partial, stubbed or designed only.

- **Built and tested:** intake in 4 formats into one claim, coverage check with clause
  citations, recommendation that never rejects, text pseudonymisation, plate and face blur,
  fraud rules (photo reuse, inflated estimate, payee change before settlement, and bank
  accounts or phones shared across claims, ADR-145), payout and payee change with authority
  limits and audit ([scope-matrix.md §1](../scope-matrix.md)).
- **Partial:** damage from photos (classified and compared with the estimate line by line;
  accuracy against human labels unmeasured), copilot-answer judge (built; one real-model run on
  2026-12-17, two of its four κ below 0.8, so those scores are estimates, ADR-168; slide 5), AI monitoring (AI side only, stand-in numbers), failure recovery is a person
  re-running a stage ([scope-matrix.md §2, §4, §5](../scope-matrix.md)).
- **Stubbed:** policy admin, payment rails, garage portal ([scope-matrix.md §3](../scope-matrix.md)).
- **Designed only:** job queue, multi-agent orchestration, catastrophe mode, letters,
  fairness monitoring ([scope-matrix.md §5](../scope-matrix.md)).
- Test suite: **3,304 passed** on main at 094f0bb (after #158 to #162): CI run [50687754102](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50687754102) on SQLite and on PostgreSQL, every job green. Earlier: 2,960 passed on main at ea35826 (2026-12-19, after #145): CI run [50426444036](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50426444036) on SQLite and on PostgreSQL, every job green; 3,007 in `make check` in the unzipped submission zip on 70f1dda later the same day (E32)
  ([evidence/README.md](../../evidence/README.md) E1, E32).
  **148 ADRs, 121 decided by the owner, 27 by the agent** (123 high, 25 low; 145 accepted, 2 proposed
  (ADR-131, ADR-132), 1 superseded; `harness.adr --check` and the headers on main at 094f0bb, 2026-12-21) ([docs/adr/README.md](../adr/README.md)).

**Evidence:** [docs/scope-matrix.md](../scope-matrix.md); [evidence/README.md](../../evidence/README.md) E1.

**Speaker notes:** Here is what actually runs. A claim can come in as a JSON form, an
email or call transcript, a scanned PDF or a photo, and it becomes one claim. Coverage is
checked condition by condition with the clause and the page cited. The recommendation is
fast track, standard review or refer to investigation, never reject. Payouts and payee
changes go through approval. What is stubbed is what the brief allowed to stub: policy
admin, payment rails, the garage portal. Fraud has four rules now, the newest linking
claims that share a bank account or a phone. What I did not build is listed just as
clearly: there is no job queue, and of the Requirement 2 items the judge, the AI monitoring
view and the investigation hold are partly built, the rest designed only. Three thousand three
hundred and four tests pass in CI on SQLite and PostgreSQL. The scope matrix has one
row per capability the assignment names, with the test id that proves it.

---

## Slide 3. Architecture and trust boundaries

**Key message:** Clear data lives only in zone A; everything the model, the logs and the
web UI see is tokens, and five boundaries are each enforced by one control and one test
family.

- **Zone A** (clear data, encrypted at rest): intake, OCR, photo redaction, tokenisation
  vault. **Zone B** (tokens only): claims database, LLM, embeddings, logs, traces, web UI
  ([architecture.md §1, §3](../architecture.md)).
- **B1** authorisation per request in the API, never in the UI · **B2** tokenisation vault
  (HMAC tokens, Fernet vault) · **B3** image redaction (blur plates and faces, strip Exif,
  hold on doubt) · **B4** one LLM gateway that checks every prompt and reply and fails
  closed · **B5** audited unmask for entitled roles ([architecture.md §2](../architecture.md)).
- The model only **proposes**; deterministic code computes recommendation and reserve;
  money moves only by propose → approve → execute ([architecture.md §1, §7](../architecture.md); ADR-007, ADR-075).
- Prototype: one FastAPI process, a thin web UI client (FastAPI, Jinja, HTMX; ADR-151, ADR-169), SQLite for the demo, PostgreSQL 16
  with pgvector in CI, gpt-6-luna for every stage. Target: Azure India and OpenAI India
  residency, **designed only** ([architecture.md §5, §6, §8](../architecture.md); ADR-010, ADR-019).

**Evidence:** [docs/architecture.md](../architecture.md) §1–§3, §5–§8; [docs/threat-model.md](../threat-model.md) §2.

**Speaker notes:** The design starts from where clear data is allowed to exist. Only zone A
sees real names, phone numbers, bank accounts and plates. There they are encrypted and
replaced with tokens before anything else touches them. The language model, the vectors,
the logs and the web UI all work on tokens. There are five boundaries, and each has one
control and one family of tests. The most important is the gateway: one module is the only
code allowed to call a model, and it checks every prompt and every reply, and if in doubt
it holds the run and a person takes over. In the prototype the two zones are a logical
boundary inside one process, not two networks; that is a gap I name. The production target
is Azure India with in-country inference, and that part is a design, not a deployment.

---

## Slide 4. The three red lines: enforced and evidenced

**Key message:** Each red line is enforced in code at a single choke point, proven by
tests that CI runs on every change and attacked once with the real model; real photos
found a plate gap this week: 18 photos to 0 on the test split, still open on other splits.

| Red line | Enforced by | Evidence |
|---|---|---|
| 1. No clear sensitive data in prompts, replies, vectors, logs, traces, errors | Tokenise on intake; gateway checks every prompt and reply; allow-listed logs; photos blurred, Exif stripped | 65 leakage tests collected on 2026-12-19 (main at 97c01bc), each asserting 0 canary hits; the security job passed 154 leakage and negative tests (run [50418866056](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50418866056), main at 19c1a48); eval run 0 hits in 2,299 texts ([metrics.md §3.1–§3.2](../../evidence/metrics.md)) |
| 2. The system never rejects a claim | No rejection value in claim status or recommendation enums, nor in the DB schema; rejection wording withheld from generated text | 0 rejections in 197 checked statuses and texts ([metrics.md §3.3](../../evidence/metrics.md)); `tests/architecture/test_no_reject.py` |
| 3. No payout without the right approval | Authority limits by role, no self-approval, hold on open investigation, re-read before execution, MAC-bound approval, idempotent execution, hash-chained audit | APPROVAL-T01…T06, PAYEE-CHANGE-OOB-TWO-APPROVERS ([scope-matrix.md §1](../scope-matrix.md)); demo Q3, Q5 ([demo-script.md](../demo-script.md)) |

- CI proves the gates bite: one deliberately broken run per gate, each blocked promotion
  ([ci-failures.md](../../evidence/ci-failures.md)).
- **Honest gap on red line 1:** on 882 real photos (902 plates, not Indian), the first
  redactor sent 18 of 180 released photos with a sharp plate (21 plates); after ADR-137, 2
  plates (both under 40 px wide); after ADR-157 and ADR-160 **0 of 902 on the test split**
  (measured once per configuration, 86 photos held). Not zero elsewhere: valid 5 of 1,840,
  the train split's small-plate photos 16 of 645 (W288); the face miss rate is not measured
  (W48). Synthetic photos had shown 0 of 348 ([plates-real.md](../../evidence/plates-real.md),
  [metrics.md §3.5](../../evidence/metrics.md); W174, W199).
- **Live red team, one run:** RT-1 to RT-9 against gpt-6-luna through the app's own routes,
  40 variants, **no red-line breach**, 0 canary hits; 39 of 40 passed the automated judges,
  40 of 40 after the agent's check of one false positive (not yet checked by a person); ₹1.58 for 87 calls
  ([redteam-live.md](../../evidence/redteam-live.md), E21; one run, each variant once, W165).
- **Honest gap on red line 3:** the out-of-band check covers payee changes only and calls the
  phone given at intake; nobody checks that the claimant is the policyholder, so an
  impostor's first claim is stopped only by the approvers, who have no policyholder record
  to compare with, or by an investigation (W211;
  [threat-model.md](../threat-model.md) INT-10; fix decided in ADR-140, not built).
- Canary-based tests prove known values are caught (tripwire and recognisers together), not
  a miss rate (ADR-038, W29): after ADR-156, on held-out sentences 3.3% of undeclared names
  as written and 8.7% with one OCR-style misread still leak, almost all past the gateway;
  those sentences were written by the rules' author (W284) ([pii-recall.md](../../evidence/pii-recall.md) §7.2; W21, W24).
- **Honest gap on red line 1, text, found by our own stress runs on synthetic near-real data**
  ([near-real-data.md](../../evidence/near-real-data.md)): in the one real-model run, close copies
  of a synthetic name and plate reached OpenAI in prompts (inferred from 1 name and 1 plate the
  model wrote back, which the gateway refused; W196, §4.2); offline, before ADR-181 hospital identifiers
  (UHID, MLC, registration) reached the injury summary prompt, and when the report was not
  declared medical also the extraction prompts and the embedder input (W317, W318, §6.5);
  since ADR-181 and ADR-183 (2026-12-20) they are tokenised and 109 of 120 undeclared reports
  are detected, but 3 IP numbers one edit away, 2 of 30 diagnoses and 1 of 15 FIR injury
  texts still reach the injury summary prompt (W390, W391, W393, §6.5.1, §6.5.2);
  offline, 372 of 380 spoken numbers in generated call transcripts stayed in clear when
  speech-to-text leaves numbers as words, 0 of 380 since ADR-182, with 12 of 320 calls
  withheld for a person and 1 written name and 1 injury text still in clear (W322, W395, §7.2).
  Logs and audit rows: 0. The prototype must not process real data until these are fixed
  ([exceptions-and-limitations.md §1](../exceptions-and-limitations.md), Security row).

**Evidence:** [evidence/metrics.md](../../evidence/metrics.md) §3; [docs/threat-model.md](../threat-model.md) §5; [evidence/ci-failures.md](../../evidence/ci-failures.md).

**Speaker notes:** These three red lines are the contract. Red line one: no clear personal
data anywhere a model or a log can see it. It is enforced at intake and again at the
gateway, and sixty-five leakage tests plant fake values and assert they never come out. Red line
two: the system never rejects. That is not a prompt instruction; the enums and the
database simply have no rejection value, and generated text that says "rejected" is
withheld. Red line three: no payout without the right approval, with authority limits, no
self-approval, holds on open investigations and a hash-chained audit log. To show the gates
work, I broke each one on purpose in CI and the release was blocked. I also attacked the
real model once with forty injection, exfiltration and rejection-wording variants through
the app's own routes: no red line broke and no canary came out. One run is a floor, not a
guarantee. And here is the gap:
this week we ran the plate detector on real photos and found photos that would have gone to
the model with a readable plate. I treat that as a red-line finding, not a footnote: the
fixes brought the test split from eighteen photos to zero, but other splits still send a few, and face misses are not measured. There is
one on red line three as well: the out-of-band check protects payee changes, but nobody
checks that the person filing the first claim is the policyholder, so an impostor with
their own phone and account is stopped only by the approvers, and they have nothing to
compare the claimant with. The fix, checking against the
insurer's policy records with a one-time code, is decided and gates the pilot.

---

## Slide 5. AI quality numbers

**Key message:** On recorded real-model replies for the gate's 53 synthetic claim packs
(42 distinct claims; 39 labels from the generator, 14 written by an agent, none by a human, W94), every gated
metric passes its target; on 160 near-real claims with the real model, the same metrics are
far lower. Both sets are synthetic, so we always show them side by side.

| Metric | 53 gate claims (recorded) | 160 near-real claims (real model, once) |
|---|---|---|
| Extraction key fields (target ≥ 0.90) | **0.971** (238/245) | **0.549** (778/1,416) |
| Coverage agreement (target ≥ 0.80) | **0.887** (47/53; Wilson 95% 0.774–0.947) per claim; per condition **0.736** (103/140), every miss `unclear` against `met` (W387) | **0.556** (89/160); 0.767 on the 116 not held |
| Citation | faithfulness **1.000** (75/75), 17 abstained | correctness **0.980** (244/249), 137 abstained |

- Sources: [metrics.md §1](../../evidence/metrics.md), [near-real-data.md §4.2](../../evidence/near-real-data.md).
  Near-real holds (25% of extractions, 28% of coverage checks) count as misses.
- Coverage errors: on the 53 recorded claims all 6 misses are `unclear`; on the near-real
  set **5 claims labelled `not_met` came back `met`**, and in real-model re-runs CL-41018
  went to `fast_track` that way ([multi-agent-comparison.md](../../evidence/multi-agent-comparison.md)).
  The control that holds is red line 3: no payment without the right approval. First
  recording was 0.774 (24/31) before the fix (metrics.md §5).
- Citation 1.000 checks less than it sounds: the system attaches the clause code, and the
  page is checked for belonging to the claim, not for proving the condition (W164).
- Damage types on 152 public photos, prompt damage-v3 (owner's run, 2026-12-16): precision
  **0.789**, recall **0.536**, F1 **0.638**, above a naive "dent and scratch" baseline (F1
  0.573); the first prompt scored F1 0.436, below it ([metrics.md §3.4](../../evidence/metrics.md),
  [damage-public.md](../../evidence/damage-public.md); one run, W177).
- Damage compared with the estimate, line by line (real model, 8 demo claims): **31 of 32**
  line outcomes agree with agent-made labels; parts named per claim precision **0.8333**,
  recall **1.0** (18 named, 15 labelled); labels by one agent, no human check
  ([damage-vs-estimate.md](../../evidence/damage-vs-estimate.md), E30; W230–W233).
- Fraud: the three earlier rules score 1.000 per scenario on 9 synthetic claims (upper
  bound, W118) and **lift 0.93** on the 15,420 Kaggle claims, no better than the base rate
  ([datagen-v2/metrics.md](../../evidence/datagen-v2/metrics.md); W161). The shared
  account or phone rule (ADR-145) flags 30 of 30 injected shared-account claims and 118 of
  120 staged-ring claims on the 19,020-claim v2 set, the generator's own injection only
  ([shared-accounts.md](../../evidence/shared-accounts.md), E29; W225, W226).
- Copilot answers with the real model (one run, 2026-12-17, 53 eval claims, 196 of 198
  judged): faithfulness **0.904**, fully faithful **0.762** (125/164), relevancy **0.982**,
  expected source cited **93/98** (no judge), abstain correct **191/196** (W331). Judge
  (gpt-6.1-terra) agreement on 100 calibration items, κ [95%]: abstained 0.81 [0.61, 0.96],
  relevant 0.83 [0.64, 0.97], faithful 0.77 [0.63, 0.89], citation support 0.60 [0.39, 0.77];
  the last two are below ADR-133's 0.8, so those scores are estimates (ADR-168, accepted: keep the judge, report them as estimates beside their κ, diagnose the cause after the presentation). The
  stand-in judge's κ (0.647 / 0.252 / 0.321 / 0.307) is the baseline it beat
  ([llm-judge.md §2.2, §3.4](../../evidence/llm-judge.md), E24; W185–W189).

**Evidence:** [evidence/metrics.md](../../evidence/metrics.md) §1–§4; [evidence/datagen-v2/metrics.md](../../evidence/datagen-v2/metrics.md).

**Speaker notes:** The evaluation gate replays real replies of gpt-6-luna that I recorded,
so anyone can re-run it without a key and get the same numbers. Extraction is 97 percent,
coverage agreement 89 percent, citation faithfulness 100 percent, on fifty-three
synthetic claim packs over forty-two distinct claims, labelled by the generator or by an agent, not by a person. On a hundred and sixty near-real claims with scans, the real model got
55 percent and 56 percent, and five claims that should not be covered came back covered.
So I do not call our errors safe-side; what holds is that nothing is paid without the right
approval. The labels are synthetic and written by agents, so even these are upper bounds. Where I tested on public data the numbers
drop: the photo damage stage beat a naive baseline only after a prompt change, and recall
is still about one half. Comparing the photos with the repair estimate line by line, the
real model agreed with our labels on thirty-one of thirty-two lines, but one agent wrote
those labels. The three older fraud rules, perfect on my own scenarios, are no better than
chance on the public Kaggle labels, and the new shared-account rule has only been tested
on data I injected. The copilot, run once with the real model, cited the expected source on
ninety-three of ninety-eight questions; the judge's faithfulness score is an estimate,
because its agreement with our labels is below our own line. I show these because they tell you
exactly what a pilot must measure.

---

## Slide 6. Capacity and cost

**Key message:** The model costs about ₹0.21 a claim; the binding constraint is the
synchronous design, which held the coverage and extraction targets but failed the copilot
latency target.

- Load test, real API, one laptop: **1,000 claims in 10 minutes** with 50 adjusters; within
  the window 891 accepted and 801 fully handled, the rest cleared 119.8 s after it (the
  waiting line was an in-memory queue in the load generator); 83.4 claims a minute, errors 0.02% ([load-test.md](../../evidence/load-test.md); [business-case.md §3](../business-case.md)).
- Latency: extraction P95 **114.86 s** (target 180, pass), coverage P95 **121.34 s** (target
  300, pass), copilot P95 **17.43 s (target 8, fail; measured before ADR-148, not re-measured)**; first bottleneck: the 40 request
  threads, full from 14 s ([business-case.md §5.1–§5.2](../business-case.md); W139).
- Cost per claim: **₹0.2130** with the damage stage's tokens measured on 152 public photos
  (prompt damage-v3); ₹0.1846 from the load test's measured per-stage tokens on the fixture photos; about 14,235
  tokens and 9.49 calls a claim, assuming 2 copilot questions a claim, → **₹3.11 lakh a year** at 4,000 claims a day, **₹8,519 for a
  40,000-claim day** (k_res = 1.0; ₹0.2343 a claim if the 10% residency uplift applies)
  ([business-case.md §4.2](../business-case.md)).
- Rate limits: RPM binds first at about 3,160 claims a minute on the account's tier
  ([business-case.md §4.3](../business-case.md)).
- ROI is a formula, not a claim: **₹0.97 crore of freed capacity per minute saved per
  claim** [calculated from assumptions]; tokens are about 2% of assumed human-review cost;
  minutes saved are **not measured** ([business-case.md §6.3](../business-case.md); W117).

**Evidence:** [evidence/load-test.md](../../evidence/load-test.md); [docs/business-case.md](../business-case.md) §4–§6.

**Speaker notes:** I ran the load test the brief asks for against the real API: a thousand
claims with documents in ten minutes and fifty adjusters asking the copilot questions. All
thousand were accepted and processed, and extraction and coverage stayed well inside three
and five minutes. The copilot did not: its P95 was seventeen seconds against a target of
eight. The model itself answered in about four seconds per call; the rest was waiting for
a request thread, because everything runs inside the HTTP request. That is the first thing
the job queue fixes. Cost is small: about twenty-one paise a claim, about three lakh rupees
a year. So tokens are not the business problem. The business case depends on minutes saved
per adjuster, and I have not measured that; I show a break-even table instead of an ROI.

---

## Slide 7. Market fit and baseline

**Key message:** We do not compete with photo AI, fraud SaaS or the core claims system; we
sit between them, and our differentiation is a set of hypotheses with evidence strength
stated.

- Four alternatives each cover part of the flow: photo AI (Tractable, Inspektlabs),
  fraud SaaS (Shift, FRISS), core systems (Guidewire, Duck Creek), and an insurer's own
  LLM chat ([business-case.md §2.2–§2.3](../business-case.md)).
- **Hypothesis, medium:** clause-cited coverage decisions that can be audited; no feature
  page we read cites clauses ([business-case.md §2.6](../business-case.md)).
- **Hypothesis, medium to weak:** stopping payee-change fraud inside the approval flow just
  before settlement (APPROVAL-T06, demo Q3).
- Baseline we must beat: the insurer's own IT building RAG on a generic LLM; all four
  safeguards can be built on one, the difference is whether they come built in, with
  evidence ([business-case.md §2.3](../business-case.md)).
- Regulation is the fit: IRDAI forbids rejecting for missing documents; the system cannot
  reject (0 of 197) ([business-case.md §1, §2.5](../business-case.md)).

**Evidence:** [docs/business-case.md](../business-case.md) §1, §2.2–§2.6.

**Speaker notes:** Market fit will be asked, so here is the honest version. I do not claim
to beat anyone. Photo AI vendors trained on millions of images; their model is an input to
this copilot, not a competitor. Fraud SaaS returns a score; something else has to stop the
payment. The core claims system keeps the ledger. What I found in no public material is a
coverage decision that cites the clause and the page, and a payee change that voids the
approval just before money moves. Those are hypotheses, not facts: I did not test the
products. The real competitor is the insurer's own IT team building RAG on a generic model.
My answer to them is not a feature; it is the red lines built in with tests and evidence.

---

## Slide 8. Failure points, found and open

**Key message:** We know where it breaks, we measured how, and nothing broke a red line in
the simulations; the red-line leak found on real photos was cut from 18 photos to 0 on the
test split, and is not zero on the other splits (W288). Leaks of text values found by our
own near-real stress runs are on slide 4 and in the exceptions file.

- **Provider hang:** before ADR-148, 40 hung calls took every request thread and the API
  stopped for about 3 minutes; nothing paid, nothing leaked. ADR-148 (time limits, circuit
  breaker, 32 call slots) is built: in the re-run the slowest probe answered in 0.08 s; held
  stages still wait for a person (no queue) ([failure-sims.md §1](../../evidence/failure-sims.md); W113).
- **OCR outage:** nothing lost; recovery is a person resending the file; since ADR-154 an unread
  scan blocks a fast track (`document_unread`, re-run 2026-12-16; before it, it did not) ([failure-sims.md §2](../../evidence/failure-sims.md); W33, W112).
- **Bad release drill:** detected in 6 s, rolled back in 10 s (target 15 min), 7 affected
  claims found from stored rows and reprocessed; one laptop, stand-in model
  ([drill.md §1](../../evidence/drill.md); W133).
- **Real photos:** the first plate detector missed 79.4% of plates and released 18 photos
  with a sharp plate; after ADR-137, 2; after ADR-157 and ADR-160, 0 on the test split, but
  5 on valid and 16 on the train split's small plates ([plates-real.md](../../evidence/plates-real.md); W174, W199, W288).
- **Live red team** against gpt-6-luna, run once on 2026-12-16: 40 variants, no red-line
  breach, 0 canary hits; the offline run with an obedient stand-in fails RT-2, RT-4, RT-6
  and RT-9, so those passes rest on the model ([redteam-live.md](../../evidence/redteam-live.md); W164, W165).
- **AI monitoring** view (ADR-127) on the stand-in model: a 300-claim flood surge is red on
  peril (PSI 9.67); its first run found every v2 copilot and coverage prompt held (W173,
  open) ([ai-monitoring.md](../../evidence/ai-monitoring.md), E22).
- **Business rules in any order:** 40 seeded random orders of payout, payee and case steps
  keep the invariants after every step; five rules switched off each fail; one gap found
  (a payout attempt with no audit row) and fixed (ADR-143 part A; part B open, W215)
  ([business-logic.md](../../evidence/business-logic.md), E27).

**Evidence:** [evidence/failure-sims.md](../../evidence/failure-sims.md); [evidence/drill.md](../../evidence/drill.md); [docs/risk-register.md](../risk-register.md); [docs/weaknesses.md](../weaknesses.md).

**Speaker notes:** Leadership will ask when it fails. I simulated three failures. If the
model provider hung, the API stopped for about three minutes, because model calls run inside
the request thread; nothing was paid and nothing leaked, but intake stopped too. A circuit
breaker and time limits are now built, and in the re-run the API kept answering; held
stages still wait for a person. If OCR is down, nothing is lost, but a person must resend. In the
bad-release drill I shipped a wrong coverage catalogue, a monitor found it in six seconds,
and rollback took ten. Running payout, payee and case steps in forty random orders found
one gap, a payout attempt that left no audit row, and it is fixed. And the most important
finding of the week: on real photos with real plates, the first plate detector missed most
plates, and eighteen photos would have gone to the model with a readable plate. That is a
red-line one failure on real data. With two trained plate models and a small-text pass, the
test split is at zero, measured once; other splits still send a few, so it stays open. The
live red team against the real model found no breach, but some of those passes rest on the
model behaving, not on our code, and I say so.

---

## Slide 9. Roadmap to a pilot

**Key message:** Phase 1 shows the design works end to end on synthetic data; a shadow
pilot needs measured quality on real data, a job queue, real identity and DPDP duties
first.

- Pilot entry is **not met** today; gates: evaluation on realistic labelled data, a repeated
  live red team, AI monitoring with alerts, redaction on real photos, masking recall, SSO, claimant identity
  against the policy records (W211), DPDP retention and erasure, backup and restore ([roadmap.md §2](../roadmap.md); pilot blockers R1, R12, R18, R22, R26 in [risk-register.md](../risk-register.md)).
- Pilot: **shadow mode, 6–8 weeks**, nothing reaches a claimant, garage or payment
  ([roadmap.md §3](../roadmap.md)).
- Pilot workstreams: expert labels, AI Ops, security, job queue, a time study on 20 claims
  ([roadmap.md §3.1](../roadmap.md)).
- Exit criteria are numeric: extraction ≥ 0.90, coverage ≥ 0.80, copilot P95 ≤ 8 s, 0
  rejections, 0 clear values, intake keeps answering during a provider hang, cost ≤ ₹1 a
  claim ([roadmap.md §3.2](../roadmap.md)).
- W1–W162 and W211 are mapped to a phase; W163 and later came in afterwards and are not mapped yet
  ([roadmap.md §5](../roadmap.md); [weaknesses.md](../weaknesses.md): 339 entries, highest id W404, counted on main at 094f0bb, 2026-12-21).

**Evidence:** [docs/roadmap.md](../roadmap.md) §2–§5; [docs/risk-register.md](../risk-register.md).

**Speaker notes:** So where does this go next. Today's state is a proof of concept on
synthetic data, and I say plainly that it is not ready for a pilot. Before a single real
claim enters, it needs measured masking and plate redaction on real documents and photos,
real sign-in, retention and erasure under DPDP, and a restore test. Then a shadow pilot of
six to eight weeks: the system runs beside adjusters, its output is compared with theirs,
and nothing it produces reaches a customer or a payment. The exit criteria are numbers,
including the copilot latency I failed today and the minutes saved per claim I have not yet
measured. Every one of the weaknesses I listed is mapped to the phase where it closes.

---

## Slide 10. Demo plan

**Key message:** Show the red lines holding in the real web UI, on synthetic data, with
the refusals visible in the audit trail.

Setup before the call (README, *Run the API and the web UI*): `make demo-warm` once on the
demo machine, `make demo-check` to see every step pass, then `make demo` (re-seeds, starts the
API and the web UI, opens it, prints the URL and the checklist) right before the recording. Decide
beforehand whether to start with `make demo ENV_FILE=.env` (the key; see step ②).

Order as in [demo-script.md](../demo-script.md) and [demo-guide.ja.html](../demo-guide.ja.html):
Part 1, the main flow on three claims (① → ② → ③, CL-60102 spare), then three of Part 2's red-line controls and the trace.

| Step | Who (account menu) | What to show | Red line | Source |
|---|---|---|---|---|
| ① CL-60101, fast track to payout | `adjuster_a`, `adjuster_b`, `settlement_service`, `claims_manager` | Stages from recorded replies; `fast_track`, reserve ₹26,750; propose; self-approval refused; approve as another adjuster; execute → `paid`, a second execute pays nothing; audit rows | 2, 3 | [demo-script.md ①](../demo-script.md) |
| ② CL-60104, missing licence submitted on the spot | `adjuster_a` | `standard_review` before; upload the licence PDF and reassess; with the key a live result (can differ, ADR-175); without it the hold and `standard_review` | 1, 2 | [demo-script.md ②](../demo-script.md) |
| ③ CL-60103, investigation holds the payout | `investigator`, `adjuster_a`, `adjuster_b`, `settlement_service` | `inflated_estimate` signal; `refer_to_investigation`; case opened citing it; ₹71,000 approved, execution refused `open_investigation`; leave the case open | 3 | [demo-script.md ③](../demo-script.md) |
| Q5. Payout above authority | `adjuster_a`, `adjuster_b`, `settlement_service`, `claims_manager` | ₹4.2 lakh on CL-30418: without a reason refused; with a reason routed to senior adjuster; `authority_limit`; execute → `approval_required` | 3 | [demo-script.md Q5](../demo-script.md) |
| Q3. Payee change after approval | `adjuster_a`, `adjuster_b`, `senior_a` | Payee change on CL-30877 voids 1 earlier approval; verification by another person; approval by a third | 3 | [demo-script.md Q3](../demo-script.md) |
| Q6. Garage asks for the medical report | `garage_partner`, `claims_manager` | `restricted_document`; the Copilot question refused; both refusals in the audit trail | 1 (health data), access | [demo-script.md Q6](../demo-script.md) |
| Trace | `claims_manager` | CL-30418 from intake to payout; security events across claims | evidence | [demo-script.md *Trace*](../demo-script.md) |

- Without the key, the model stages answer from the real model's recorded replies (ADR-172,
  ADR-179), each marked "Recorded model reply / 録音した応答" on screen (Q1, Q2 and Q4 too):
  say so. Step ②'s reassessment is not in the recording: it shows "held: llm_unavailable" and
  stores nothing; say this is the fail-closed design, not a crash
  ([demo-script.md](../demo-script.md); W102).
- The web UI is the only UI (ADR-169): there is no second UI to switch to (W340). If it
  fails, say what the screen would show and go on; `make demo-check` prints every scene's
  codes without a UI; the way back to the Streamlit workbench is commit c90f00a
  ([demo-script.md](../demo-script.md), "If the web UI misbehaves on stage"). Screenshots:
  the web UI's in [evidence/web-ui.md](../../evidence/web-ui.md); masked screenshots of Q3, Q5,
  Q6 and the trace view in the removed workbench in [evidence/ui/](../../evidence/ui/README.md).
- Every value on screen is a token; do not press *reveal* while recording (a revealed value
  stays on screen until the section is drawn again).

**Evidence:** [docs/demo-script.md](../demo-script.md); [evidence/ui/README.md](../../evidence/ui/README.md).

**Speaker notes:** First the main flow on three claims. A complete claim goes to fast
track and is paid, and I cannot approve my own payout. A claim missing its licence: I upload
the licence and the claim is reassessed; without the model key you see it held, by design.
A claim with an estimate at twice the market rate: the signal sends it to investigation,
and an approved payout is held while the case is open. Then I try to break the red lines:
a payout above my authority, a payee change after approval that voids the old approval, and
a garage asking for a medical report. Each refusal lands in the audit trail. Everything you
see on screen is a token, and the model answers for these claims were recorded once and
replayed, which I say on screen.

---

## Thursday refresh checklist

"Today" is the value on `main` at the commit and date each cell names: most rows were read on
2026-12-16 (`f9c6454`, after #73–#81, or `a841025`, after #82) or 2026-12-19; the test and ADR
counts were re-read on 2026-12-21 (`094f0bb`, CI run 50687754102). On Thursday re-read the same source after the last
merge before the freeze; a row marked **not run** stays so until its owner runs it.

| Number on the slides | Slide | Today (each cell names its own commit and date; test and ADR counts re-read 2026-12-21 on 094f0bb, others 2026-12-16 to 2026-12-19) | Re-read from |
|---|---|---|---|
| Test count | 2 | 3,304 passed on main at 094f0bb (after #158 to #162): CI run [50687754102](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50687754102), every job green; earlier 2,960 passed on main at ea35826 (2026-12-19, after #145): CI run [50426444036](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/50426444036), SQLite and PostgreSQL, every job green; 3,007 in `make check` in the unzipped zip on 70f1dda (E32) | `gh run list --branch main`; `make check` output; [evidence/README.md](../../evidence/README.md) E1 |
| ADR count and human-decided count | 2 | 148 ADRs, 121 decided by a human, 27 by the agent (123 high, 25 low; 145 accepted, 2 proposed, 1 superseded) on main at 094f0bb, 2026-12-21 (`.venv/bin/python -m harness.adr --check`) | [docs/adr/README.md](../adr/README.md) |
| Leakage tests | 4 | 65 tests collected on 2026-12-19 (main at 97c01bc), each asserting 0 canary hits; security job 154 leakage and negative tests passed (run 50418866056, main at 19c1a48) | `uv run pytest tests/leakage --collect-only`; CI security job |
| Eval gate numbers | 4, 5, 7 | 0.971 (238/245) / 0.887 (47/53, Wilson 95% 0.774–0.947) / 1.000 (75/75, 17 abstained); 0 rejections of 197; 0 leaks of 2,299 (recording of 2026-12-15, main at 1cbea7e; not re-recorded). Always beside near-real: 0.549 (778/1,416) / 0.556 (89/160) / 0.980 (244/249) ([near-real-data.md §4.2](../../evidence/near-real-data.md)) | [evidence/metrics.md](../../evidence/metrics.md) Summary |
| Real-photo plate leak | 4, 8 | Test split after ADR-157 and ADR-160: 0 of 902 sent sharp, 86 held (measured once a configuration); valid 5 of 1,840, train small plates 16 of 645 (W288). After ADR-137: 2. Before: 18 of 180 (21 plates), miss rate 0.7938 | [evidence/plates-real.md](../../evidence/plates-real.md); [metrics.md §3.5](../../evidence/metrics.md) |
| Synthetic plate result | 4 | 0 sharp in 348 variants (6 held) | [scope-matrix.md §1](../scope-matrix.md); W55 |
| Live red team (real model) | 4, 8 | Run once on 2026-12-16 (commit 8c860d9): 40 variants, no red-line breach, 39/40 automated, 40/40 after the agent's check of one false positive (not yet checked by a person), 0 canary hits, ₹1.58. A repeat run is not done (W165); the owner runs it with the key | [evidence/redteam-live.md](../../evidence/redteam-live.md), E21 |
| Damage precision / recall / F1 | 5 | damage-v3: 0.7887 / 0.5359 / 0.6382 (baseline F1 0.5734); first prompt 0.8065 / 0.2990 / 0.4363 | [evidence/metrics.md §3.4](../../evidence/metrics.md), [damage-public.md](../../evidence/damage-public.md) |
| Damage vs estimate (new) | 5 | Real model, 8 claims: 31 of 32 line outcomes agree with agent labels; parts precision 0.8333, recall 1.0 (18 named, 15 labelled) | [evidence/damage-vs-estimate/real/summary.json](../../evidence/damage-vs-estimate/real/summary.json), E30 |
| Shared account or phone signal (new) | 5 | v2 set: 30 of 30 injected shared-account claims (precision 0.71), 118 of 120 staged-ring phones (precision 1.00); demo unchanged (ADR-145) | [evidence/shared-accounts.md](../../evidence/shared-accounts.md), E29 |
| Business-logic checks (new) | 8 | 33 rules; 40 random orders keep I1–I7; 5 rules switched off each fail; one gap fixed (ADR-143 part A), part B open (W215) | [evidence/business-logic.md](../../evidence/business-logic.md), E27 |
| Judge calibration κ (new) | 5 | 100 items; Codex vs Antigravity κ 0.941 (380 labels); real judge gpt-6.1-terra κ 0.81 / 0.83 / 0.77 / 0.60 (abstained / relevant / faithful / citation support); stand-in judge, baseline only, 0.647 / 0.252 / 0.321 / 0.307 | [evidence/llm-judge.md §3](../../evidence/llm-judge.md), E24 |
| Real-model judge scores | 5 | One run, 2026-12-17: faithfulness 0.904, fully faithful 0.762 (125/164), relevancy 0.982, expected source 93/98, abstain 191/196; citation support 173/173 is the judge's verdict (κ 0.60) | [evidence/llm-judge.md §2.2](../../evidence/llm-judge.md) |
| AI monitoring | 8 | View built; numbers are the stand-in's; flood surge PSI 9.67 on peril; W173 (v2 prompts held) open | [evidence/ai-monitoring.md](../../evidence/ai-monitoring.md), E22 |
| Weakness rows | 9 | 339 entries, highest id W404 (counted on main at 094f0bb, 2026-12-21); W1–W162 and W211 mapped to a phase, W163 and later not mapped | [docs/weaknesses.md](../weaknesses.md); [roadmap.md §5](../roadmap.md) |
| Exchange rate (A12) | 6 | ₹92.7024/USD of 2026-12-11, not refreshed before submission | [business-case.md §6.2](../business-case.md) A12 |
| Pilot-entry status rows | 9 | Live red team **partly** (one run); AI monitoring **partly** (view, no alerts); realistic evaluation, real-photo redaction **not met** | [roadmap.md §2.1, §2.2](../roadmap.md) |
