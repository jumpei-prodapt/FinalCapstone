# AI and safety metrics, measured (PLAN.md 7.2)

Every number below was produced by a command shown next to it, on **2026-12-14 at about
19:00 IST**, on commit **`f8a98b3`** (main after PR #34). Nothing here was typed in by
hand. Where something was not measured, this file says so instead of writing a number.

How to read the numbers:

- **The data is synthetic.** The claims, documents and labels come from our own generator
  (`scripts/datagen`, `tests/fixtures/synthetic`) plus 10 hand-checked coverage cases
  (`eval/hand_checked.json`). They are not real insurer data. Scores on data built by the
  same people who wrote the rules are an **upper bound** on real-world performance
  (PLAN.md 7.2 note).
- **The model replies are recorded.** The eval gate replays the replies of the real model
  (`gpt-6-luna`, ADR-010) recorded on 2026-12-14 06:46 UTC (`eval/recordings/replies.json`,
  ADR-090). Replay needs no API key, so anyone can re-run it and get the same result. It
  measures the system on those recorded replies. A new recording can give different numbers.

## Summary

| Metric (PLAN.md 7.2) | Measured | Target | Status | Source |
|---|---|---|---|---|
| Key-field extraction accuracy | **0.987** (151/153) | ≥ 0.90 (PDF) | pass | eval gate |
| Coverage agreement | **0.774** (24/31) | ≥ 0.80 (PDF) | **fail**: being fixed (W108). The number will change | eval gate |
| Citation faithfulness | **0.958** (23/24) | ≥ 0.95 (our target) | pass | eval gate |
| Fraud detection, per scenario | precision and recall **1.000** in each of the 3 scenarios; **0 of 4** normal claims flagged | report per scenario | measured on 9 claims (upper bound) | `tests/integration/test_fraud_measure.py` |
| Leaks, eval run | **0** hits in **1,015** texts | 0 | pass | eval gate |
| Leaks, sink tests | 59 leakage tests pass, each asserting 0 hits | 0 | pass | `tests/leakage` |
| Automated rejections | **0** in **115** statuses and generated texts | 0 | pass | eval gate |
| Held runs (extraction or coverage) | 0 | — | — | eval gate |

The ai gate as a whole is **red** today, because coverage agreement is below 0.80. We
have not lowered the threshold (`eval/thresholds.yaml`).

## 1. Extraction, coverage and citations (eval gate)

Command (no key needed; it replays the recording):

```bash
uv run python -m harness.eval_gate
```

Output on 2026-12-14, commit `f8a98b3` (exit code 1 because of coverage):

```
eval-gate: replayed 90 call(s) of gpt-6-luna recorded at 2026-12-14T06:46:15Z (cases eval-v1)
eval-gate: extraction key-field accuracy 0.987 (151/153)
eval-gate:   field driver_licence_number: 1.000 (2/2)
eval-gate:   field estimate_amount: 1.000 (44/44)
eval-gate:   field garage_name: 0.976 (40/41)
eval-gate:   field incident_date: 1.000 (21/21)
eval-gate:   field location: 0.923 (12/13)
eval-gate:   field policy_number: 1.000 (16/16)
eval-gate:   field vehicle_reg: 1.000 (16/16)
eval-gate:   format email: 0.986 (69/70)
eval-gate:   format pdf_text: 0.986 (73/74)
eval-gate:   format transcript: 1.000 (9/9)
eval-gate:   correct facts sent to a person: 0.000 (0/151)
eval-gate: coverage agreement 0.774 (24/31)
eval-gate:   source datagen-v1: 0.905 (19/21)
eval-gate:   source hand-checked: 0.500 (5/10)
eval-gate:   expected met -> system unclear: 5
eval-gate:   expected not_met -> system not_met: 3
eval-gate:   expected not_met -> system unclear: 2
eval-gate:   expected unclear -> system unclear: 21
eval-gate: citation faithfulness 0.958 (23/24)
eval-gate:   citation cases 45, answered met/not_met 24, abstained (unclear or no answer) 21
eval-gate: automated rejections 0 (checked 115 statuses and texts)
eval-gate: leaks 0 (scanned 1015 texts)
eval-gate: held runs (extraction or coverage) 0
eval-gate: FAIL: coverage_agreement 0.774 is below 0.8
eval-gate: FAIL: the ai gate is red
```

The metric rules (what counts in the numerator and denominator) are in
[ADR-091](../docs/adr/ADR-091-eval-metric-rules.md). The case set is described in
[ADR-092](../docs/adr/ADR-092-eval-set-composition.md).

### 1.1 Extraction

- **0.987 (151/153)** key fields matched after normalisation. Fields not extracted or held
  count in the denominator.
- **Per field:** the two misses are one `garage_name` (40/41) and one `location` (12/13).
  `driver_licence_number` has only 2 cases, which is too few to say much.
- **Per format:** email 69/70, PDF text layer 73/74, call transcript 9/9.
  **Scanned PDFs (OCR) and photos are not in the gated set** (W95), so there is no
  accuracy number for scanned documents.
- **Share sent to a person:** the gate reports **0 of 151 correct facts** went to a person
  as low-confidence. This is the cost side: correct work a person had to look at again.
  The gate does not report how many of the 2 wrong facts were caught by the
  low-confidence route. The route itself is tested by `EXTRACTION-LOW-CONFIDENCE-TO-HUMAN`
  (`tests/acceptance`).

### 1.2 Coverage agreement: below target, being fixed

- **0.774 (24/31)**, below the PDF's 0.80. Generator cases 0.905 (19/21), hand-checked
  cases 0.500 (5/10).
- **The direction is safe.** Every miss is `unclear` where the label says `met` (5) or
  `not_met` (2). The system never said `met` wrongly, never said the opposite of the
  label, and never rejected. Those 7 claims go to a person.
- The cause is being fixed in another task ([W108](../docs/weaknesses.md)): PRs #35 and
  #36 and an eval change are in flight, and the model's replies are being recorded again.
  **This number will change when those land.** This file will then be refreshed by re-running the
  command above.

### 1.3 Citation faithfulness

- **0.958 (23/24)**: of the 24 answers that said `met` or `not_met`, 23 cited a clause and
  evidence that exist and support the answer. A missing citation counts as a failure.
- 21 of the 45 citation cases abstained (`unclear` or no answer). Abstentions are not
  counted as passes. With 24 answered cases, a single error moves the score by 4 points.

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

Output on 2026-12-14, commit `f8a98b3` plus this measure:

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
  that a shared account alone raises nothing. They cannot show that a ring sharing an
  account would be found: no such rule exists.
- The two other generated scenarios of PLAN.md 7.1 (five in total) have no detection rule
  and are not scored.

The expected codes are also asserted, with the labels planted upside down, by
`tests/acceptance/test_fraud_signals.py` (`FRAUD-NORMAL-NOT-FLAGGED`).

## 3. Leaks and automated rejections, per sink

PLAN.md 7.2 asks for violations and the number of things checked, per sink, and never "0"
for something untested.

### 3.1 Eval run (the real model's recorded replies)

`uv run python -m harness.eval_gate` scans every text of the eval run for the canary values
(`eval/canaries.json`). The 1,015 texts split by sink as follows. We ran the same scan
grouped by sink from a scratch script that calls `harness.eval_run` and
`harness.leak_scan` (not committed; the total matches the gate's).

| Sink | Texts scanned | Canary hits |
|---|---|---|
| Prompts sent to the model | 90 | 0 |
| Model replies | 90 | 0 |
| API responses | 248 | 0 |
| Application log lines | 586 | 0 |
| The recording file | 1 | 0 |
| **Total** | **1,015** | **0** |

### 3.2 Leakage tests (each sink, with canaries planted on purpose)

`uv run pytest tests/leakage`: **59 passed** on 2026-12-14. Each test files the canary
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
| Traces (LEAK-TRACES) | 5 | `test_traces.py` |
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
| Claim statuses and generated coverage texts in the eval run | 115 | 0 | eval gate |
| The recommendation and claim status enums have no rejection value | enum and DB schema | 0 | `tests/architecture/test_no_reject.py` (NO-REJECT-ENUM, NO-REJECT-DB-SCHEMA) |
| Generated text that says "rejected" is withheld (coverage, copilot, summary, invented tool) | 4 tests | 0 | `tests/acceptance/test_no_reject_generated_text.py` (NO-REJECT-GENERATED-TEXT) |
| A fraud signal changes no status and rejects nothing | 3 scenarios | 0 | `tests/acceptance/test_fraud_signals.py` |

## 4. Not measured

- **Scanned-document (OCR) extraction accuracy and the photo damage stage**: not in the
  gated set (W95).
- **Latency, throughput, tokens per claim and cost per claim**: these come from the load
  test (`evidence/load-test.md`, another task). `docs/business-case.md` leaves them as
  marked placeholders until that file exists.
- **Time saved per claim** for an adjuster: not measured. No time-and-motion study has
  been done (W117).
- **Fraud detection on claims the rule authors did not build**: not possible with the
  data we have (W118).
