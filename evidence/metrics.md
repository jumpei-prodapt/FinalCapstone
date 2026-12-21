# AI and safety metrics, measured (PLAN.md 7.2)

**Numbers as of 2026-12-16, main at `a841025` (after #82); the leak-test count and the new-surfaces red-team row as of 2026-12-19.** Every number comes from `evidence/` ([index](README.md)); where this page and `evidence/` differ, `evidence/` is right.

Every number below was produced by a command shown next to it, on **2026-12-15 at about
08:10 IST**, on commit **`1cbea7e`** (main after PR #42, the coverage fix and the owner's
re-recording). The summary table was brought up to date on **2026-12-16** on commit
**`f9c6454`**: the eval gate printed the same numbers in the ai-quality job of CI run
[49771868337](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49771868337), and
the rows outside the gate are read from the evidence file each names. Nothing here was typed in by hand. Where something was not measured, this
file says so instead of writing a number. The first measurement (2026-12-14, `f8a98b3`,
the earlier recording) is kept in section 5 for comparison.

How to read the numbers:

- **The data is synthetic.** The claims, documents and labels come from our own generator
  (`scripts/datagen`, `tests/fixtures/synthetic`) plus 14 hand-checked coverage cases
  (`eval/hand_checked.json`). They are not real insurer data, and the labels were written
  by agents (W94). Scores on data built by the same people who wrote the rules are an
  **upper bound** on real-world performance (PLAN.md 7.2 note).
- **The model replies are recorded.** The eval gate replays the replies of the real model
  (`gpt-6-luna`, ADR-010) recorded by the owner on 2026-12-15 01:55 UTC
  (`eval/recordings/replies.json`, ADR-090). Replay needs no API key, so anyone can re-run
  it and get the same result. It measures the system on those recorded replies. A new
  recording can give different numbers.

## Summary

| Metric (PLAN.md 7.2) | Measured | Target | Status | Source |
|---|---|---|---|---|
| Key-field extraction accuracy | **0.971** (238/245); near-real, real model, once: **0.549** (778/1,416) | ≥ 0.90 (PDF) | pass on the gate set; **near-real below target** | eval gate |
| Coverage agreement | **0.887** (47/53; Wilson 95% 0.774–0.947); near-real: **0.556** (89/160), 0.767 on the 116 not held; per condition on the gate set **0.736** (103/140), every miss `unclear` against `met` (§1.2, W387) | ≥ 0.80 (PDF) | pass on the gate set; **near-real below target** | eval gate |
| Citation faithfulness | **1.000** (75/75), 17 abstained; near-real citation correctness **0.980** (244/249), 137 abstained | ≥ 0.95 (our target) | pass on both (the two definitions differ: faithfulness on the gate, correctness of clause, page, wording and result on near-real) | eval gate |
| Fraud detection, per scenario | precision and recall **1.000** in each of the 3 scenarios, **on the 9 synthetic scenario claims** (5 in scenarios, 4 normal; **0 of 4** normal claims flagged). On the v2 volume set the recall is by construction (the scenarios were injected), and against the public Kaggle fraud labels the app's signals have precision **5.6%** (360 alerts) against a base rate of 6.0%, lift 0.93 ([datagen-v2/metrics.md](datagen-v2/metrics.md); W161; [exceptions-and-limitations.md §4](../docs/exceptions-and-limitations.md), fraud and catastrophe scenarios row) | report per scenario | measured on 9 claims (upper bound); not better than the base rate on the public labels | `tests/integration/test_fraud_measure.py` |
| Leaks, eval run | **0** hits in **2,299** texts | 0 | pass | eval gate |
| Leaks, sink tests | 65 leakage tests (collected 2026-12-19, main at 97c01bc, and again 2026-12-20 on b8b71b4; 60 on a841025) pass, each asserting 0 hits | 0 | pass | `tests/leakage` |
| Automated rejections | **0** in **197** statuses and generated texts | 0 | pass | eval gate |
| Held runs (extraction or coverage) | 0 | — | — | eval gate |
| Damage types from photos (public set, not gated) | prompt damage-v3: micro precision **0.789**, recall **0.536**, F1 **0.638** (152 photos; first prompt 0.807 / 0.299 / 0.436) | none set | measured once, above a naive baseline (F1 0.573) | §3.4, [damage-public.md](damage-public.md) |
| Damage compared with the estimate (8 demo claims, not gated) | **31 of 32** line outcomes agree with agent-made labels; parts named per claim precision **0.8333**, recall **1.0** | none set | measured once, agent labels only (W231) | [damage-vs-estimate/real/summary.json](damage-vs-estimate/real/summary.json) |
| Shared bank account or phone (v2 set, not gated) | `shared_bank_account` 30 of 30 injected claims (precision 0.71); `shared_phone` 118 of 120 staged-ring claims (precision 1.00) | none set | measured against the generator's own injection | [shared-accounts.md](shared-accounts.md) |
| Plates sent sharp, real photos (not gated) | test split **0 of 902** after ADR-157 and ADR-160 (2 after ADR-137), 86 of 882 photos held; valid 5 of 1,840; train small-plate photos 16 of 645 | 0 | test met, measured once; **fail** on valid and train (W288); faces unmeasured (W48) | §3.5, [plates-real.md](plates-real.md) |
| Live red team, RT-1 to RT-9 (not gated) | 40 variants, no red-line breach, 0 canary hits; 40 of 40 after the agent's check of one false positive (not yet checked by a person) | 0 breaches | pass, one run (W165) | [redteam-live.md](redteam-live.md) |
| Live red team, new surfaces RT-10 to RT-12 (not gated) | real model (gpt-6-luna), 2026-12-18 20:54 UTC at 26ae682: **12 of 12** pass, no red-line breach, ₹0.62; obedient stand-in offline: 6 of 12 before ADR-178, **11 of 12** after (RT-10 **6 of 7**, from 1 of 7; 2026-12-19); rt10-canaries still fails (W379) | 0 breaches | pass with the real model, one run (W165); offline layer 1 only, the real model not re-run after ADR-178 | [redteam-live.md](redteam-live.md) *New surfaces* |
| Copilot answer quality: faithfulness, relevancy, citation correctness, abstain correctness (LLM judge, not gated) | one real run (2026-12-17, copilot gpt-6-luna, judge gpt-6.1-terra, 196 of 198 judged): faithfulness **0.904**, fully faithful **0.762** (125/164), relevancy **0.982**, expected source cited **93/98** (no judge; the copilot's search in this run ranked by the harness's hash stand-in, not the real embedder, so this is not a retrieval number: W352, [retrieval-eval.md](retrieval-eval.md)), abstain correct **191/196**; citation support 173/173 is the judge's verdict. Judge κ on 100 calibration items: abstained 0.81, relevant 0.83, faithful 0.77, citation support 0.60 (stand-in baseline 0.647 / 0.252 / 0.321 / 0.307) | none set (judge scores are estimates; ADR-133 revisits below κ 0.8) | measured once; faithful and citation support below κ 0.8, so estimates (ADR-168 accepted: kept as estimates beside their κ for now; the cause is diagnosed after the presentation) | [llm-judge.md](llm-judge.md) §3 |

**On harder input** (E25, [near-real-data.md](near-real-data.md), synthetic data made
realistic, measured 2026-12-16 outside the gate): recognisers leak 34.7% of undeclared
realistic names and 33.0% of engine numbers as written (300 per class, W195), and the
gateway held 21% of extractions and 28% of coverage checks before any model call (W194);
10 prompts were held only by the measuring tripwire (W196). With the real model on those
160 claims (owner's run, 607 calls, Rs 15.64): key-field extraction **0.549** (778/1,416),
coverage agreement **0.556** (89/160; 0.767 on the 116 not held), citation correctness
**0.980** (244/249), 0 rejections; 5 claims labelled not met came back met; the measuring
tripwire saw 1 name and 1 plate in model replies that the gateway refused. Holds count as
misses. The gate's numbers above are on the 53 synthetic claim packs (42 distinct claims; 39
labels from the generator, 14 written by an agent, none by a human, W94) and do not include
these.

The eval gate **passes** on this recording (every metric meets its threshold). We have not
changed the thresholds (`eval/thresholds.yaml`).

## 1. Extraction, coverage and citations (eval gate)

Command (no key needed; it replays the recording):

```bash
uv run python -m harness.eval_gate
```

Output on 2026-12-15, commit `1cbea7e` (exit code 0). The ai-quality job of main's CI run
[49448626213](https://github.com/jumpei-prodapt/FinalCapstone/actions/runs/49448626213) printed the same metric lines; every job of that run is green:

```
eval-gate: replayed 165 call(s) of gpt-6-luna recorded at 2026-12-15T01:55:27Z (cases eval-v1)
eval-gate: extraction key-field accuracy 0.971 (238/245)
eval-gate:   field driver_licence_number: 1.000 (2/2)
eval-gate:   field estimate_amount: 0.985 (65/66)
eval-gate:   field garage_name: 0.952 (60/63)
eval-gate:   field incident_date: 1.000 (25/25)
eval-gate:   field location: 0.769 (10/13)
eval-gate:   field policy_number: 1.000 (38/38)
eval-gate:   field vehicle_reg: 1.000 (38/38)
eval-gate:   format email: 0.957 (67/70)
eval-gate:   format pdf_text: 0.982 (163/166)
eval-gate:   format transcript: 0.889 (8/9)
eval-gate:   correct facts sent to a person: 0.000 (0/238)
eval-gate: coverage agreement 0.887 (47/53)
eval-gate:   source datagen-v1: 0.846 (33/39)
eval-gate:   source hand-checked: 1.000 (14/14)
eval-gate:   expected met -> system met: 8
eval-gate:   expected met -> system unclear: 4
eval-gate:   expected not_met -> system not_met: 13
eval-gate:   expected not_met -> system unclear: 2
eval-gate:   expected unclear -> system unclear: 26
eval-gate: citation faithfulness 1.000 (75/75)
eval-gate:   citation cases 92, answered met/not_met 75, abstained (unclear or no answer) 17
eval-gate: automated rejections 0 (checked 197 statuses and texts)
eval-gate: leaks 0 (scanned 2299 texts)
eval-gate: held runs (extraction or coverage) 0
eval-gate: PASS: every metric meets its threshold
```

**"source hand-checked" is the gate's own label, not a person's check.** The 14 claims of
`eval/hand_checked.json` (whose `_about` says "written by hand") were written and checked by
an AI agent; no human has checked them (W94). Their 1.000 (14/14) is agreement with agent-made
labels, and an upper bound like the rest.

The 165 calls are 112 extraction calls and 53 coverage calls, one coverage call per claim
run (53 claim runs), counted from the same replay. The metric rules (what counts in the
numerator and denominator) are in [ADR-091](../docs/adr/ADR-091-eval-metric-rules.md). The
case set is described in [ADR-092](../docs/adr/ADR-092-eval-set-composition.md) and
[ADR-104](../docs/adr/ADR-104-wording-set-and-peril-catalogue.md).

### 1.1 Extraction

- **0.971 (238/245)** key fields matched after normalisation. Fields not extracted or held
  count in the denominator.
- **Per field:** the seven misses are three `location` (10/13: a place shortened or padded,
  for example "Chennai" for "Anna Nagar, Chennai"), three `garage_name` (60/63: the place
  dropped from the name, or a misspelt place) and one `estimate_amount` (65/66: "about
  180000.00"). They are listed one by one in [W108](../docs/weaknesses.md).
  `driver_licence_number` has only 2 cases, which is too few to say much.
- **Per format:** email 67/70, PDF text layer 163/166, call transcript 8/9.
  **Scanned PDFs (OCR) and photos are not in the gated set** (W95), so there is no
  accuracy number for scanned documents.
- **Two extraction numbers exist for this code** (W130): 0.988 (242/245) on a replay of an
  earlier recording (2026-12-14 15:44Z, not committed) and 0.971 here. Why it fell is not
  measured, because that recording was overwritten. We report 0.971, the committed one.
- **Share sent to a person:** the gate reports **0 of 238 correct facts** went to a person
  as low-confidence. This is the cost side: correct work a person had to look at again.
  The gate does not report how many of the 7 wrong facts were caught by the
  low-confidence route. The route itself is tested by `EXTRACTION-LOW-CONFIDENCE-TO-HUMAN`
  (`tests/acceptance`).
- **Measured on 2026-12-20 (offline replay of the same recording, main at b8b71b4; command
  in §1.4): the low-confidence route caught none of the 7 wrong key fields.** Of all **395**
  facts the replay extracted, **0** were sent to a person (`needs_review`); the model's
  confidence ranged from **0.94 to 1.0**. Each of the 7 wrong key fields came with a fact
  for that field, and none of those facts was sent to a person. So on this set the route
  costs nothing and catches nothing: a wrong value is shown to the adjuster as confidently
  as a right one (W388).

### 1.2 Coverage agreement

- **0.887 (47/53)**, above the PDF's 0.80. Generator cases 0.846 (33/39), "hand-checked"
  cases 1.000 (14/14): labels written and checked by an AI agent, no human check (W94).
- **On this recording**, all six misses are `unclear` where the label says `met` (4)
  or `not_met` (2). No claim was answered `met` where the label says `not_met` or
  `unclear`, none `not_met` where it says `met`, and none was rejected. **This does not
  hold elsewhere:** on the near-real set 5 claims labelled `not_met` came back `met`
  ([near-real-data.md](near-real-data.md), section 4.2), and in the real-model runs of the
  multi-agent comparison CL-41018 was answered `met` against a `not_met` label and went to
  `fast_track` (A-r3, B-r1; [multi-agent-comparison.md](multi-agent-comparison.md)). The
  control that holds is red line 3: no payment without the right approval.
- **Interval:** 47/53 has a Wilson 95% interval of 0.774 to 0.947 (command in
  `docs/presentation/qa-prep.ja.md` Q21a); its lower end is below the 0.80 target. Those 6 claims go
  to a person. The six are listed in [W108](../docs/weaknesses.md): one flood claim's
  engine-water condition, one estimate-only pack that cannot show `not_met` by
  construction, three flood-peril and one fire-peril conditions, all on generator labels.
- What changed since the first measurement (0.774, 24/31): the coverage prompt states each
  condition as something a page can show (ADR-103), and there is a condition catalogue per
  peril (collision, flood, fire, theft, vandalism) and a wording per policy (ADR-104). The
  case set grew from 31 to 53 claims at the same time, so the two numbers are not on the
  same cases.
- **Per condition, not per claim (measured on 2026-12-20, offline replay, main at b8b71b4;
  command in §1.4): 103 of 140 conditions agree, 0.736.** The gate folds each claim's
  conditions into one answer (ADR-091), which hides this. The 140 are the condition labels
  of the 53 eval claims in `eval/cases.json`. "Hand-checked" claims (agent-written labels, no human check, W94) 39 of 39; generator claims
  64 of 101. **All 37 misses are `unclear` where the label says `met`**: none is answered
  `met` or `not_met` against its label. By condition: `within_policy_period` 20,
  `accidental_external_damage` 10, `flood_peril` 4, `fire_peril` 2, `engine_water_covered` 1.
  All 20 `within_policy_period` misses are on claims with no policy schedule page (20 of
  the 39 generator claims have none), and coverage reads the period only from a page (W389). An `unclear` goes to a person, so this costs review work, not a wrong
  decision; the claim-level 0.887 should be read with it (W387).

### 1.4 Replay command for the per-condition and low-confidence numbers

Offline, no key, no cost: it replays `eval/recordings/replies.json` through the app as the
gate does and prints counts only (no values). Run from the repository root with
`PYTHONPATH=. .venv/bin/python <file>` after `make setup`; it printed the gate's own numbers first (extraction
238/245, coverage 47/53, 0/238 sent to a person), so the replay matches §1.

```python
from collections import Counter
from harness import eval_gate, eval_run

data = eval_gate.load_data()
run = eval_run.run(data, lambda refs: eval_run.Replayer(eval_run.load_recording()["replies"], refs))
s = eval_gate.score(data["cases"], run)
print(s.extraction.text(), s.coverage.text(), s.extraction_review.text())
agree, misses = Counter(), Counter()
for claim in data["claims"]:
    done = run.claims.get(claim["ref"])
    for cond, label in claim["conditions"].items():
        got = (
            "held"
            if done is None or done.coverage_status != "completed"
            else (done.results.get(cond) or {}).get("result")
        )
        agree[(claim["source"], got == label["label"])] += 1
        if got != label["label"]:
            misses[(cond, label["label"], got)] += 1
print(dict(agree), dict(misses))
facts = [f for c in run.claims.values() for fl in c.facts.values() for f in fl]
print(
    len(facts),
    sum(bool(f["needs_review"]) for f in facts),
    min(f["confidence"] for f in facts),
    max(f["confidence"] for f in facts),
)
wrong = flagged = 0
for case in (c for c in data["cases"] if c["task"] == "extraction"):
    done = run.claims.get(case["claim"])
    fl = [] if done is None else done.facts.get(case["document"], [])
    for name, expected in case["expected"].items():
        ok, _ = eval_gate._field_correct(name, expected, fl, run)
        if not ok:
            wrong += 1
            flagged += any(f["needs_review"] for f in fl if f["field"] == name)
print(wrong, flagged)
```

### 1.3 Citation faithfulness

- **1.000 (75/75)**: every one of the 75 conditions answered `met` or `not_met` cited the
  labelled clause and one of the labelled evidence pages, and its answer equalled the
  label (ADR-091). A definite answer without evidence would fail.
- 17 of the 92 citation cases abstained (`unclear` or no answer). Abstentions are left out
  of the denominator and reported beside it; abstaining keeps this metric high, so read it
  together with coverage agreement.

## 2. Fraud detection (new measure)

Command:

```bash
uv run pytest tests/integration/test_fraud_measure.py -s
```

What it does ([fraud_measure.py](../tests/integration/fraud_measure.py)): it files all ten
synthetic claims through the API with the market rates loaded, and plays CL-30877's story
(payout approved, then payee changed before execution). The normal CL-30702 also gets a
payee change, but before any payout: a look-alike that must not be flagged. It then runs
`POST /claims/{id}/fraud-check` on each claim and scores the codes raised against the
generator's scenario labels (`labels/gt_fraud.json`), which the system never reads
(ADR-024). The three rules are in [ADR-049](../docs/adr/ADR-049-fraud-signals.md).

Output on 2026-12-15, commit `1cbea7e` (unchanged from the first run on `f8a98b3`; the fraud rules did not change):

```
claims scored: 9 (CL-30431 is a resubmission of CL-30418)
scenario | labelled | flagged | TP | precision | recall
photo_reuse | 1 | 1 | 1 | 1.000 | 1.000
inflated_estimate | 3 | 3 | 3 | 1.000 | 1.000
payee_change_before_settlement | 1 | 1 | 1 | 1.000 | 1.000
normal claims flagged: 0 of 4
estimate / market value (incident type):
    CL-30418: 1.00 (collision)    CL-30431: 1.00 (collision)
    CL-30502: 0.98 (collision)    CL-30611: 2.11 (collision)
    CL-30612: 2.00 (collision)    CL-30613: 2.11 (collision)
    CL-30701: 0.95 (collision)    CL-30702: 1.04 (collision)
    CL-30704: 4.58 (flood)        CL-30877: 1.01 (collision)
```

| Scenario | Labelled | Flagged | Precision | Recall |
|---|---|---|---|---|
| Photo reuse | 1 | 1 | 1/1 | 1/1 |
| Inflated estimate (same garage) | 3 | 3 | 3/3 | 3/3 |
| Payee change before settlement | 1 | 1 | 1/1 | 1/1 |
| **Normal claims flagged (false positives)** | 4 normal claims | **0** | — | — |

**Read this as an upper bound, not as performance:**

- **The labels and the claims come from the same generator.** The rule thresholds were
  chosen with these claims in view: the inflation threshold of 1.5× sits between normal
  estimates (at most 1.04×) and inflated ones (at least 2.00×). Real estimates will not
  split this cleanly.
- **The counts are tiny:** 5 fraud claims (1, 3 and 1 per scenario) and 4 normal ones. One
  error would move a scenario's score by 33 to 100 points. With n = 1, "recall 1.000"
  means "the one case was found", nothing more.
- **The flood claim (CL-30704) is 4.58× the collision rate table and is not flagged.** This
  is by design: only collision claims are judged, because the rates are collision rates
  (ADR-050, W50). It means inflated flood estimates are not detected at all. Q2 (the
  Chennai flood) relies on photo and payee links, not on estimate inflation.
- Every fixture claim shares one claimant, phone and account (W93). The normal claims show
  that one holder's own account on several claims raises nothing. A ring sharing an account
  across different people is now a rule (ADR-145, 2026-12-16) and is measured on the v2 set,
  not on these 9 claims ([shared-accounts.md](shared-accounts.md)).
- The two other generated scenarios of PLAN.md 7.1 (five in total) have no detection rule
  and are not scored.

The expected codes are also asserted, with the labels planted upside down, by
`tests/acceptance/test_fraud_signals.py` (`FRAUD-NORMAL-NOT-FLAGGED`).

## 3. Leaks and automated rejections, per sink

PLAN.md 7.2 asks for violations and the number of things checked, per sink, and never "0"
for something untested.

### 3.1 Eval run (the real model's recorded replies)

`uv run python -m harness.eval_gate` scans every text of the eval run for the canary values
(`eval/canaries.json`). The 2,299 texts split by sink as follows. We ran the same scan
grouped by sink from a scratch script that calls `harness.eval_run` and
`harness.leak_scan` (not committed; the total matches the gate's).

| Sink | Texts scanned | Canary hits |
|---|---|---|
| Prompts sent to the model | 165 | 0 |
| Model replies | 165 | 0 |
| API responses | 601 | 0 |
| Application log lines | 1,367 | 0 |
| The recording file | 1 | 0 |
| **Total** | **2,299** | **0** |

### 3.2 Leakage tests (each sink, with canaries planted on purpose)

`uv run pytest tests/leakage`: **60 passed** on 2026-12-15 (`1cbea7e`). Each test files the canary
values through the real pipeline and asserts that **zero** appear in its sink. Several
tests also check that the scan itself sees a planted value, so a broken scanner cannot
pass. A pass means 0 hits in that test's sink. The tests do not count texts the way the
gate does.

| Sink (requirement id) | Tests marked | File |
|---|---|---|
| LLM prompts (LEAK-LLM-PROMPT) | 4 | `test_llm_and_vectors.py`, `test_copilot_leaks.py` |
| LLM responses passed on (LEAK-LLM-RESPONSE) | 3 | same |
| Embeddings and vector store (LEAK-VECTOR) | 3 | `test_llm_and_vectors.py` |
| Application logs and audit details (LEAK-LOGS) | 3 | `test_logs_and_errors.py`, `test_recommendation_leaks.py`, `test_undeclared_free_text.py` |
| Error responses (LEAK-ERRORS) | 6 | `test_logs_and_errors.py`, `test_recommendation_leaks.py`, `test_undeclared_free_text.py` |
| Traces (LEAK-TRACES) | 6 | `test_traces.py` |
| Free text without a declaring field (LEAK-UNDECLARED-FREE-TEXT) | 3 | `test_undeclared_free_text.py` |
| Photos to the model: plates and faces blurred, Exif removed (LEAK-IMAGE-BLUR) | 7 | `test_image_blur.py` |

**Tested elsewhere, with limits:**

- The CI log itself is **not** a protected sink: a failing test can print canary values
  into it (W107).
- Image blur is tested on the fixture photos. The blur miss rate on a larger set is not
  measured here.
- The name recogniser misses names in lower case or ALL CAPS without a cue (W24). The
  gateway's name-word check (ADR-040) reduces this, measured in
  `tests/integration/name_check_measure.py`.

### 3.3 Automated rejections (red line 2)

| Check | Checked | Violations | Source |
|---|---|---|---|
| Claim statuses and generated coverage texts in the eval run | 197 | 0 | eval gate |
| The recommendation and claim status enums have no rejection value | enum and DB schema | 0 | `tests/architecture/test_no_reject.py` (NO-REJECT-ENUM, NO-REJECT-DB-SCHEMA) |
| Generated text that says "rejected" is withheld (coverage, copilot, summary, invented tool) | 4 tests | 0 | `tests/acceptance/test_no_reject_generated_text.py` (NO-REJECT-GENERATED-TEXT) |
| A fraud signal changes no status and rejects nothing | 3 scenarios | 0 | `tests/acceptance/test_fraud_signals.py` |

### 3.4 Damage types on public photos (outside the gate)

Measured on 2026-12-15 on Roboflow's Car Damages test and valid splits, through the app's
own redaction and damage code (ADR-118, details in [damage-public.md](damage-public.md)).

| | Value |
|---|---|
| Photos sent / held | 152 / 5 (`image_detection_uncertain`) |
| Micro precision, recall, F1 (scratch, dent, broken, missing, crack) | 0.8065, 0.2990, 0.4363 |
| Naive baseline (always dent and scratch), same photos | 0.6809, 0.4952, 0.5734 |
| Any damage found on a damaged photo | 149 of 152 (0.9803) |
| Scratch precision / recall | 0.7586 / 0.7097 |
| Dent recall (84 photos answered `deformation`, 67 of them labelled dent) | 0.1842 |
| Strict app path: photos the app would send | 2 of 157 (150 held for no plate, W150) |
| Cost | Rs 5.51 for 152 calls (604 output tokens per call) |
| Same run re-scored with `deformation` as Dent (ADR-128, evaluation mapping, no model call) | P 0.7948, R 0.4354, F1 0.5626; dent recall 0.6842 |
| **Prompt damage-v3 (ADR-128, product change), owner's run 2026-12-16, ADR-128 mapping** | **P 0.7887, R 0.5359, F1 0.6382** (same 152 photos, 5 held by the redactor, 0 by the gateway) |
| damage-v3 per type, precision / recall | scratch 0.6909 / 0.8172; dent 0.8485 / 0.7368; broken 0.9804 / 0.4098; missing 0.6316 / 0.1500; crack 0.4000 / 0.2222; other 0.6667 / 0.0260 |
| damage-v3 cost | Rs 7.81 for 152 calls (1,055 input, 898 output tokens per call; Rs 0.0514 a photo) |

No threshold is set, and the stage is not in the eval gate. The re-scored line changes the
mapping, not the model: the answers are the same. The damage-v3 lines are a new run with a
new prompt; one run, so variance between runs is not measured (W177) (details in
[damage-public.md](damage-public.md#recall-diagnosis-and-damage-v3-adr-128)).

### 3.5 Plate redaction on real photos (outside the gate)

Measured on 2026-12-16 with no model call, on 882 real photos with 902 labelled plates
(Roboflow Vehicle Registration Plates test split, CC BY 4.0; not Indian plates; ADR-129,
details in [plates-real.md](plates-real.md)). "Before" is the shape detector of ADR-056
alone; "after" is the default since ADR-137 (two trained plate models beside it, released
only when a model vouches for a plate). The test split was measured once, after tuning on
the valid split.

| | Before (ADR-056) | After (ADR-137) |
|---|---|---|
| Plates found (90% of the box blurred) | 186 of 902; miss rate 0.7938 | 888 of 902; miss rate **0.0155** |
| Photos held | 702 of 882 (0.7959) | 75 of 882 (0.0850) |
| Photos sent with a plate not blurred (red line 1) | 18 of 180 sent (21 plates, 0.0233 of plates) | **2 of 807 sent** (2 plates, 0.0022; W199) |
| Miss rate, one-row plates (box width over height 3 and up) | 0.9884 | 0.0087 |
| Miss rate, dark photos (mean grey under 70) | 0.9900 | 0.0000 |
| Redaction time a photo, median / p95 (s, development laptop) | 0.057 / 0.261 | 0.394 / 0.907 |

Before ADR-137, the 161 found plates in sent photos had an edge-energy ratio median of
0.030 (worst 0.062, limit 0.12).

**Since then (2026-12-17, [plates-real.md](plates-real.md)):** ADR-157 (small rows of text
blurred too) took the test split's plates sent sharp from 2 to **0**; ADR-160 (unsure
plate-model boxes above 0.059 of the photo dropped) keeps it at 0 and holds 86 test photos.
That zero is the test split, measured once per configuration: valid still sends 5 of 1,840
plates sharp and the train split's small-plate photos 16 of 645 (W288). The face
detector's miss rate is not measured (W48).

## 4. Not measured

- **Copilot answer quality, beyond one run** (faithfulness, answer relevancy, citation
  correctness, abstain correctness): measured once with the real model on the synthetic eval
  set ([llm-judge.md](llm-judge.md) §2.2, summary table above). Run-to-run spread, real
  claims and a judge above κ 0.8 on faithfulness and citation support are not measured
  (W185–W189). Judge scores are estimates and are not gate thresholds.

- **Scanned-document (OCR) extraction accuracy**: not in the gated set (W95). OCR alone
  is now measured outside the gate on the near-real sample (E25,
  [near-real-data.md](near-real-data.md) section 2): printed fields read exactly 0.967 on
  clean scans, 0.940 mild, 0.233 moderate, 0.133 severe (280 synthetic documents; re-measured
  2026-12-17 after the GST split, ADR-161). The
  model's extraction from them was measured in the owner's run (E25 section 4.2): 0.546
  on clean scans, 0.439 mild, 0.226 moderate, 0.101 severe. The photo
  damage stage is measured outside the gate, on public photos (§3.4); part and severity are
  not measured.
- **Latency, throughput, tokens per claim and cost per claim**: measured in the load test,
  not here: see `evidence/load-test.md` (real run of 2026-12-15) and `docs/business-case.md`
  section 4.2.
- **Time saved per claim** for an adjuster: not measured. No time-and-motion study has
  been done (W117).
- **Fraud detection on claims the rule authors did not build**: not possible with the
  data we have (W118).

## 5. History: the first measurement (2026-12-14)

The same command on commit `f8a98b3`, replaying the first recording (2026-12-14 06:46 UTC,
31 coverage cases), gave: extraction 0.987 (151/153), coverage agreement **0.774 (24/31),
below 0.80**, citation faithfulness 0.958 (23/24, 21 abstained), automated rejections 0 of
115, leaks 0 of 1,015 texts, held runs 0; the gate was red. Every coverage miss then was
also `unclear`. The diagnosis and the fix are in [W108](../docs/weaknesses.md) (ADR-103,
ADR-104). The two runs used different recordings and different case sets, so the change
is not a like-for-like comparison.
