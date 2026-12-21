# Business case: market fit, ROI, capacity and cost

Status: **submitted version, 2026-12-19 (first written for the M3 panel, 2026-12-14); AI numbers refreshed 2026-12-15 (main at 1cbea7e); load-test figures from the real run of 2026-12-15 (main at 14357e9, before ADR-148); quality and limitation lines checked on 2026-12-17 (main at 8138e9e).** It is built from the owner's own research
(sources checked on 2026-12-12 unless a row says otherwise; S31 on 2026-12-14) and from what this repository
measured. Numbers that depend on the load test come from [evidence/load-test.md](../evidence/load-test.md), the real run against the OpenAI API on
2026-12-15. Where that run did not measure something (the account's usage tier, regional
processing) this file says so and puts no guess in its place.

## 0. How to read the numbers

Every number carries one label:

| Label | Meaning |
|---|---|
| **[primary]** | We opened and read the regulation, the official page or the official price list ourselves. |
| **[secondary]** | A news report, a law firm's summary, a vendor's own claim, or a search-result summary we did not read in full. Weak evidence. |
| **[calculated]** | Computed from the numbers above it. The formula is shown. |
| **[assumption]** | No source. We say why we chose the value and what would replace it. |
| **[hypothesis]** | A claim about differentiation that our sources do not yet establish. In Q&A we call it a hypothesis. |
| **[unconfirmed]** | We looked and could not confirm it. Section 9 lists these. |
| **[measured]** | Measured in this repository. The evidence file or test is linked. |

**Vendor figures** (accuracy, % faster, % cheaper) are the vendors' own claims. We did not
test any product. Source ids S1–S28 are listed in section 10.

## 1. What we say first

1. **We do not claim to beat existing products.** There are four kinds of alternative.
   Photo AI does the damage assessment, fraud SaaS does the scoring, core claims systems
   keep the ledger and the workflow, and in-house LLM chat answers questions about
   documents. Each covers part of the flow. The copilot sits **between them**: intake →
   a coverage check that cites clauses → fraud correlation across claims → payouts that
   move only with approval, as one flow that can be audited.
2. In the public material we read, we found **no product that cites policy clauses in its
   coverage decision**, and **none that puts "stop the payee change just before
   settlement" at the front**. Not finding something does not prove it does not exist.
   **Our differentiation is a set of hypotheses** (section 2.6).
3. **We do not compete on photo damage accuracy.** Specialist vendors say they trained on
   millions of images. Our damage stage is a replaceable boundary.
4. **The design fits the regulation.** IRDAI's Master Circular (2024) says a claim must
   not be rejected or closed because documents are missing or the claim was notified late
   [primary, S3]. The system never rejects a claim (red line 2). Measured: 0 automated
   rejections in 197 checked statuses and texts ([evidence/metrics.md](../evidence/metrics.md) §3.3).
5. **ROI is shown as a formula plus an assumption table, not as a result.** Under our
   assumptions, one minute saved per claim is worth about ₹0.97 crore a year of freed
   capacity [calculated]. That is capacity, not cash. What we can say with confidence
   is how many minutes must be saved to break even (section 6.3 ②). Human review and
   operations probably cost more than LLM tokens [hypothesis].

## 2. Market fit

### 2.0 Scope of the MVP: personal own damage (owner-approved, 2026-12-14)

The MVP covers **personal own-damage (OD) claims only: two-wheelers and private cars.**
Commercial vehicles are excluded.

| Item | Value | Label |
|---|---|---|
| Motor OD, India, FY2023-24 (all vehicle types) | 10,65,32,858 policies; premium ₹37,324 crore; 1,04,23,286 claims notified; **94,99,832 claims paid, ₹27,302 crore** | [primary] GI Council Yearbook 2023-24, Table 4.3.1, p.79 (S31) |
| Share of Motor OD **policies**: two-wheeler 28.0%, private car 21.2% → **personal 49.2%**; commercial 50.7% | | [primary] S31, Charts 4.3.4–4.3.5, p.82 |
| Share of Motor OD **premium**: commercial **78.3%** | | [primary] S31, p.82 |
| Claims and amounts paid **by vehicle type** | **Not in the source**: p.79 gives totals only | [unconfirmed] |
| Personal OD claims paid, if split by policy share | 94,99,832 × 49.2% ≈ **46.7 lakh claims** | [assumption] (claims assumed proportional to policies) + [calculated] |
| Personal OD amount paid, if split by policy share | ₹27,302 crore × 49.2% ≈ **₹13,430 crore** | [assumption] (amounts assumed proportional to policies; commercial claims are probably larger, so this likely overstates the personal share) + [calculated] |

- **The market base is personal OD only.** We never use the whole Motor OD total
  (94,99,832 claims, ₹27,302 crore) as our base. The split above is an assumption until
  a source gives claims by vehicle type.
- The ROI in section 6 uses the brief's single insurer (4,000 claims a day, S1), not the
  market total.
- **In Q&A:** "We know commercial vehicles are the larger premium pool; we chose personal
  lines first because claim volume, wording standardisation, personal-data protection and
  payee-change fraud prevention are where our differentiation works first."

**Expansion plan (not built):**

1. Find sources for claims and amounts paid by vehicle type: the IRDAI annual report,
   other GI Council tables, IIB statistics.
2. Work out how commercial claims differ: the surveyor threshold under IRDAI rules (to be
   verified), the share of third-party and MACT claims, fleet policies, permit and load
   checks, and the fields on the claim form.

### 2.1 The problem and its scale (from the brief)

| Item | Value | Label |
|---|---|---|
| Policies | 6 million | [primary] S1 |
| Claims | 4,000 a day normally; 40,000 a day in a disaster (10×) | [primary] S1 |
| Concurrent users | 1,500 adjusters and partners | [primary] S1 |
| Claims a year (normal days only) | 4,000 × 365 = **1,460,000** | [calculated] |
| Annual claim rate | 1,460,000 ÷ 6,000,000 ≈ 24.3% | [calculated]. Not compared with industry data [unconfirmed]. Treated as the brief's scenario value |
| Disaster average | 40,000 ÷ 86,400 s = 0.463 claims/s (27.8 a minute) | [calculated] |
| Load-test level | 1,000 claims in 10 minutes = 1.67/s, 3.6× the disaster average | [calculated] |
| Quality targets | extraction 3 min, coverage 5 min, copilot answer 8 s (P95); extraction accuracy ≥ 90%, coverage agreement ≥ 80% | [primary] S1 |
| Motor share of Indian general insurance | about ₹1.08 lakh crore in FY26, about 31–32% of gross direct premium; combined ratio about 123% | [secondary]. BCG round-up FY26. We read the slide unit as "₹ thousand crore", which is our reading [unconfirmed] |

The brief says adjusters spend most of their time reading documents and checking policy
wording (S1). **The time benefit comes from there.** We found no source for how many
minutes per claim that is (assumption A4 in section 6.2; W117).

### 2.2 Who the alternatives are (four categories)

**Positioning map.** The title's claim is a **[hypothesis]**.

```mermaid
quadrantChart
    title "Few products handle payout correctness with processing in India"
    x-axis "Speed and labour (photo estimates, repair routing)" --> "Payout correctness (coverage, fraud)"
    y-axis "Processing abroad assumed" --> "Processing in India"
    quadrant-1 "India-focused, payout control"
    quadrant-2 "India-focused, speed products"
    quadrant-3 "Global, photo estimates"
    quadrant-4 "Global, fraud detection"
    "Insurers' in-house (ICICI Lombard, Digit)": [0.26, 0.89]
    "Roadzen": [0.11, 0.80]
    "CamCom": [0.23, 0.65]
    "Tractable": [0.16, 0.29]
    "CCC": [0.08, 0.15]
    "Shift (closest competitor)": [0.81, 0.26]
    "This copilot, target design (not the prototype)": [0.82, 0.78] radius: 12, color: #2b7de9
```

- **The positions are inferred from public information, not measured** (the owner's
  business research, 2026-12-13). Nobody scored these products against each other.
- **Shift is the closest competitor.** Its India processing set-up is [unconfirmed], so
  its vertical position is unconfirmed.
- "This copilot" is plotted at its **target design, not the prototype**. It sits high
  because the target design keeps originals, the vault and logs in India and uses
  India-resident inference (ADR-010). That is not built: the prototype runs on one laptop
  and calls the standard OpenAI API, with no India residency
  ([architecture.md §6](architecture.md), LLM endpoint row). The legal question
  in section 2.5 is still open.

Legend: ◎ = the official material describes it; △ = partly, or adjacent; – = **not found
in the official material** (this does not mean "cannot"); ? = not researched.

| Capability | Photo AI | Fraud SaaS | Core claims system | In-house LLM rollout | This copilot |
|---|---|---|---|---|---|
| Intake of several formats, one claim | △ photos and video | △ document extraction (Shift) | ◎ intake to close (Guidewire) | △ build it yourself | ◎ built: JSON, email, transcript, scan, photo ([tests/acceptance](../tests/acceptance), INTAKE-4-FORMATS-ONE-CLAIM) |
| **Coverage decision citing clauses** | – | – | – (ProNavigator gives guidance, S20) | △ Q&A yes; verifying citations is up to you | built and measured: agreement 0.887, citation faithfulness 1.000 on the synthetic eval set ([metrics](../evidence/metrics.md) §1); on 160 near-real claims with the real model, coverage agreement **0.556** (89/160), below the 0.80 target ([near-real-data](../evidence/near-real-data.md) §4.2) |
| Photo damage assessment | ◎ | – | – | △ image input exists (S6) | △ an LLM baseline, unscored (W95) |
| Fraud correlation | △ image fraud (Inspektlabs, S15) | ◎ scores, document tampering, networks (S18, S19) | – (connects to partners, S19) | – | △ four rules (ADR-049, ADR-145: photo reuse, inflated estimate, payee change before settlement, accounts or phones shared across claims), measured on 9 synthetic claims, the v2 set and the Kaggle labels ([metrics](../evidence/metrics.md) §2, [shared-accounts](../evidence/shared-accounts.md)) |
| **Approved payouts, payee-change control** | – | – (returns a score; something else stops the payment) | △ has workflow; payee-change control not described | – | △ built: authority limits, no self-approval, hold on investigation, payee change voids approval (APPROVAL-T01…T06, PAYEE-CHANGE-OOB-TWO-APPROVERS). Not built: a check that the claimant is the policyholder; the account given at intake is paid as filed (W211) |
| Pseudonymisation and image blur by design | ? | ? | ? | ? build it yourself | △ built and tested on canaries (65 leakage tests, 0 hits, [metrics](../evidence/metrics.md) §3); our own near-real stress runs found leaks it does not stop yet: undeclared and misread names (W284), small plates on real photos (W288), hospital identifiers (W317) and spoken numbers in call transcripts (W322), both partly fixed on 2026-12-20 by ADR-181 and ADR-182 (residuals: 3 IP numbers one edit away, 2 diagnoses, 1 FIR injury text; W393, W395) ([exceptions-and-limitations](exceptions-and-limitations.md) §1, Security row) |

The "–" and "?" cells mean **the vendor's feature pages did not describe it.** We did not
try the products. A product may have the feature under contract.

### 2.3 Category by category

**Photo AI damage assessment.**
Tractable assesses damage from photos and attaches a confidence score to each estimate
[primary, S14]; we could not confirm a deployment in India. Inspektlabs offers damage
detection, image fraud screening and estimates. Liberty General announced its use in
2021-03, and Universal Sompo's CTO is quoted on its site [primary, S15, S16]. Its volume
figures are self-reported [secondary]. Claim Genius claims "over 90% accuracy" and "30%
faster assessment" [secondary, S17, self-reported]. Indian insurers also build their own:
HDFC ERGO "IDEAS" (2020) [primary press, S22], Universal Sompo "i Assess" (2024)
[primary press, S23], and ICICI Lombard's inspection app [secondary, S26].

- Motor losses under ₹50,000 do not need a licensed surveyor [primary, S3, S4]. A
  parliamentary answer (2025-12-16) says insurers already run app-based AI assessment
  [primary, S4]. **Small-claim photo assessment is already standard.**
- **Position:** an **input** to the copilot, not a competitor. A specialist model will
  likely be more accurate than our LLM baseline [hypothesis]. The damage stage is a
  replaceable boundary.

**Fraud detection SaaS.**
Shift Technology scores claims with predictive and generative AI, detects document and
image tampering, manages investigation cases, and runs a cross-insurer data network
(described mainly for the US) [primary, S18]. FRISS scores claims in seconds with
reasons and detects reused, tampered or AI-generated attachments. Its "75% fewer false
alerts" and "300+ deployments" are self-reported [primary feature, secondary figures,
S19]. We could not confirm a deployment of either in India. In India, IRDAI's Fraud
Monitoring Framework Guidelines 2025 reportedly require insurers to join the Insurance
Information Bureau's platform [secondary, S26; original not read].

- **Gap we aim at [hypothesis]:** the official pages describe scores, tampering and
  networks. They do not describe stopping a payment inside the approval flow. A signal in
  the copilot becomes an investigation an investigator opens, and the open case holds
  the payout at execution (FRAUD-SIGNAL-TO-HOLD, APPROVAL-T03).
- **Honest weakness:** four rules (the fourth, accounts or phones shared across claims, ADR-145, measured only against our own generator's injection), no trained model and no cross-insurer network. These
  products probably detect more [hypothesis]. Our strengths: each signal is explained by
  its code and the claims it links, it keeps working when the LLM is down, and it can be
  measured against labels.

**Core claims systems.**
Guidewire ClaimCenter manages the whole claim lifecycle and is used by "270+ insurers in
30+ countries" (self-reported) [primary, S20]. Its Concierge agents (announced
2026-12-07) take first notice by voice and chat [primary press release,
S30]. Duck Creek signed HDFC ERGO for a full suite; personal motor was to follow the first
line of business (release of 2024-07-12) [primary, S21]. Its current motor status is
[unconfirmed]. Roadzen sells claims management to Indian insurers [secondary].

- **Position:** a **layer on top of** the core system, not a replacement. The brief allows
  policy admin and payment systems to be mocked (S1). The core keeps the ledger and the
  workflow. The copilot drafts decisions from emails and OCR'd documents with clause
  citations, and keeps the audit of why [hypothesis].

**In-house LLM rollout** (ChatGPT Enterprise, an Azure OpenAI chat, Microsoft Copilot).
Summaries and Q&A work. What a generic rollout does not do by default [hypothesis]:
(1) pseudonymise before the model and blur images, (2) verify citations to clauses and
pages, (3) enforce authority limits, no self-approval, holds, idempotent payment and an
audit trail, and (4) measure itself continuously on labelled data. **All four can be
built on a generic LLM.** The difference is whether they come built in, with evidence.
**The real competitor is the insurer's own IT building RAG in house.** We have not
estimated what that costs [unconfirmed].

### 2.4 Products confirmed in India

| Kind | Product | Strength of evidence |
|---|---|---|
| Photo AI | Inspektlabs (Liberty General, Universal Sompo) | [primary] announcement and site; accuracy self-reported |
| Photo AI, in house | HDFC ERGO IDEAS, Universal Sompo i Assess | [primary] press |
| Photo AI, in house | ICICI Lombard | [secondary] |
| Core | Duck Creek (HDFC ERGO) | [primary] release |
| Fraud | IIB platform, ICICI Lombard's own model, Artivatic | [secondary] |
| Fraud SaaS (global) | Shift, FRISS | India deployment **not confirmed** (not proof of absence) |

### 2.5 Regulation that shapes the design

| Rule | What it says | Label | Effect on the design |
|---|---|---|---|
| IRDAI Master Circular 2024: surveyor | Motor losses of ₹50,000 or more need a licensed surveyor, appointed within 24 h; report within 15 days (₹500 a day to the claimant if late); decision within 7 days of the report | [primary] S3 (a reprint; not checked against IRDAI's original or later amendments [unconfirmed]) | Deadlines are candidate KPIs (section 7) |
| Same: late payment | Interest at bank rate + 2% from notice to payment | [primary] S3 | A possible benefit, B_pen (kept out of the base case) |
| Same: no rejection for missing documents | Claims must not be rejected or closed because documents are missing or notice was late | [primary] S3 | The system returns `unclear` and the missing documents, and never rejects (red line 2) |
| DPDP Rules 2025 | Notified 2025-11; phased commencement over 18 months; purpose-wise consent notices | [primary] S24. The exact core-obligation date (about 2027-05) is [secondary] | Tokenise on intake; clear values only in the vault; unmasking audited |
| IRDAI records rules (R9, R12) | Policy and claim records kept in data centres in India | [secondary] S25 (law-firm summary) | Production keeps originals, the vault and logs in India. **Whether a pseudonymised prompt is a "record" needs a legal opinion [unconfirmed].** Choosing a region does not by itself make us compliant |
| OpenAI data residency | In-country inference in India: `gpt-6-luna` only, Standard only; image input needs extra approval | [primary] S8 | ADR-010: every LLM stage uses gpt-6-luna |

### 2.6 Differentiation hypotheses, ranked by evidence

| Claim | Why we think so | Strength | What backs it in this repository |
|---|---|---|---|
| Clause-cited coverage decisions that can be audited | No feature page we read mentions clause citations (ProNavigator is guidance). We did not try the products | **Medium** [hypothesis] | Citation faithfulness 1.000 (75/75, 17 abstained); agreement 0.887 (47/53), misses all `unclear` (W108). [metrics §1](../evidence/metrics.md) |
| Stopping payee-change fraud just before settlement through the approval flow | Shift and FRISS pages describe scores, tampering and networks, not approval control (S18, S19). The core system's payment side may do it [unconfirmed] | **Medium to weak** [hypothesis] | APPROVAL-T06 (a payee change voids the approval), PAYEE-CHANGE-OOB-TWO-APPROVERS, FRAUD-PAYEE-CHANGE-BEFORE-SETTLEMENT; demo Q3 ([evidence/ui](../evidence/ui/README.md)) |
| DPDP-ready masking from the start | Obligations phase in over 18 months (S24). **We did not research other vendors' masking** | Regulation [primary]/[secondary]; the difference is [hypothesis] | 65 leakage tests, 0 hits in 2,299 eval texts ([metrics §3](../evidence/metrics.md)) |
| One flow (intake → coverage → fraud → approved payout) | The four categories each own part of the flow. **But core systems own intake to close**, so "one flow" alone is not a difference | **Weak** [hypothesis] | The demo script ([docs/demo-script.md](demo-script.md)) |

**Do not say:** "more accurate than X", "X cannot do Y", "ROI is N%". **Do say:** what we
compared, what we could not confirm, and which measurement will fill which number.

If a competitor ships the same features, the features alone will not keep an edge. What
stays is the evaluation data and the way it is measured, the paired allow and deny tests,
the auditable approval flow, and fitting into the insurer's own work [hypothesis; no
market study done].

## 3. What the system demonstrably does (evidence index)

| Claim | Evidence |
|---|---|
| Key-field extraction 0.971 (238/245) on text documents | [evidence/metrics.md §1.1](../evidence/metrics.md) (scans and photos not scored, W95) |
| Coverage agreement 0.887 (47/53) per claim, above the 0.80 target on the gate's synthetic labels; per condition 0.736 (103/140), every miss `unclear` against `met` (W387); the six claim-level misses on that recording are all `unclear` (first measurement 0.774 on 31 cases, before the fix). On 160 near-real claims, real model, once: 0.556 | [evidence/metrics.md §1.2](../evidence/metrics.md), [near-real-data.md](../evidence/near-real-data.md) §4, W108 |
| Citation faithfulness 1.000 (75/75; 17 abstained) | [evidence/metrics.md §1.3](../evidence/metrics.md) |
| Fraud rules: each scenario found, no normal claim flagged, on 9 synthetic claims (upper bound) | [evidence/metrics.md §2](../evidence/metrics.md), `tests/integration/test_fraud_measure.py` |
| No seeded canary value in prompts, replies, responses, logs, vectors, traces (0 hits); recall on values the recognisers have not seen is not proven (W21, W39, W132) | [evidence/metrics.md §3](../evidence/metrics.md), `tests/leakage` |
| Never rejects a claim | [evidence/metrics.md §3.3](../evidence/metrics.md), `tests/architecture/test_no_reject.py` |
| No payout without the right approval | APPROVAL-T01…T06 in `tests/acceptance`, demo screenshots in [evidence/ui](../evidence/ui/README.md) |
| CI stops a release on a failing gate | [evidence/ci-failures.md](../evidence/ci-failures.md) |
| Behaviour under LLM outage, OCR outage, intake burst | [evidence/failure-sims.md](../evidence/failure-sims.md) |
| Throughput, latency, tokens and cost at 1,000 claims / 10 min, 50 adjusters, real API: all 1,000 accepted and handled, 998 with every stage done and the extraction of 2 held for a person (801 handled inside the window), 83.4 claims a minute, errors 0.02%, backlog cleared 120 s after the window; intake and extraction P95 114.9 s and coverage P95 121.3 s (pass); copilot P95 17.4 s against 8 s (**fail**); first bottleneck the 40 request threads; cost ₹0.1846 a claim | [evidence/load-test.md](../evidence/load-test.md), W115, W139, W140 |

## 4. Cost per claim

### 4.1 Prices (OpenAI official page, checked 2026-12-12)

USD per 1 million tokens, Standard, short context [primary, S5]. Converted at the RBI
reference rate ₹92.7024/USD of 2026-12-11 [primary, S10]. Conversion [calculated].

| Model | Input | Cached input | Output | Input (₹) | Cached (₹) | Output (₹) |
|---|---|---|---|---|---|---|
| **`gpt-6-luna` (used, ADR-010)** | $0.10 | $0.01 | $0.50 | ₹9.27 | ₹0.93 | ₹46.35 |
| `gpt-6.1-terra` | $1.00 | $0.05 | $5.00 | ₹92.70 | ₹4.63 | ₹463.51 |
| `gpt-6.2-sol` | $2.00 | $0.10 | $10.00 | ₹185.40 | ₹9.27 | ₹927.02 |
| `gpt-6.3-astra` | $8.00 | $0.40 | $40.00 | ₹741.62 | ₹37.08 | ₹3,708.10 |

- Regional processing (data residency) adds 10% for models released after 2026-03-05
  [primary, S5, S8]. Whether this applies to our India-region use of gpt-6-luna is
  [unconfirmed]. The formula below carries it as `k_res` (1.0 or 1.1).
- Batch is half the Standard price. Long-context prices were not visible on the page
  [unconfirmed].
- Scale: **₹1 of LLM cost per claim = about ₹14.6 lakh a year** (1,460,000 claims × ₹1)
  [calculated].

### 4.2 Formula (tokens are measured, never assumed)

```
cost per claim  L = k_res × Σ over stages s [ t_in,s × p_in + t_cache,s × p_cache + t_out,s × p_out ] × (1 + ε_retry)
annual LLM cost C_llm = V × L
disaster-day LLM cost = 40,000 × L
```

| Symbol | Meaning | Value |
|---|---|---|
| V | Claims a year | 1,460,000 [calculated]. Add 36,000 × D for D disaster days a year; D is an [assumption] (base case: D = 0) |
| t_in,s, t_cache,s, t_out,s | Tokens per claim for each stage: extraction, coverage, damage, summary, copilot | Table below [measured: the provider's usage field, ADR-108] |
| ε_retry | Share of calls retried | **0.00%** [measured: no call needed a retry in 1,000 claims; six replies were held, which is not a retry] |
| p_in, p_cache, p_out | Prices | Table 4.1, gpt-6-luna |
| **L** | Cost per claim | **₹0.2130** with k_res = 1.0 [calculated from measured tokens; damage output [measured on 152 public photos with prompt damage-v3, 2026-12-16: 898 output tokens, ₹0.0514; damage-v2 on the same photos gave 604 and ₹0.0363, the load test's fixture photos 319 and ₹0.0231; public close-ups may differ from claim photos]]; ₹0.2343 with k_res = 1.1 |
| C_llm | Annual LLM cost | **₹3,10,960 (₹3.11 lakh, ₹0.031 crore)** at k_res = 1.0; ₹3,42,056 at 1.1 [calculated: 1,460,000 × L] |
| Disaster-day LLM cost | | **₹8,519** at k_res = 1.0; ₹9,371 at 1.1 [calculated: 40,000 × L] |

Tokens per run of a stage, from the real run ([load-test.md](../evidence/load-test.md),
"Tokens, calls and cost") [measured]. Input includes the cached tokens. One claim = extraction
+ coverage + damage + 2 copilot questions + 5% of an injury summary; the two questions and
the 5% are [assumption]:

| Stage | Calls per run | Input | of which cached | Output | ₹ per run |
|---|---|---|---|---|---|
| Extraction | 2.00 | 1,212 | 0 | 781 | 0.0474 |
| Coverage | 1.00 | 2,129 | 0 | 250 | 0.0313 |
| Damage | 1.00 | 1,055 | 0 | 898 | 0.0514 |
| Copilot question | 2.72 | 3,526 | 1,028 | 348 | 0.0402 |
| Injury summary | 1.00 | 2,757 | 0 | 476 | 0.0476 |
| **One claim** | **9.49** | **about 11,586** | **about 2,056** | **about 2,649** | **0.2130** |

About 14,235 tokens and 9.49 model calls a claim (13,491 in the load test; the damage row now uses the public-photo measurement [measured on 152 public photos with prompt damage-v3, 2026-12-16: 898 output tokens, ₹0.0514; damage-v2 on the same photos gave 604 and ₹0.0363, the load test's fixture photos 319 and ₹0.0231; public close-ups may differ from claim photos]). The cost uses the Table 4.1 prices for
gpt-6-luna and covers the model only: the local embedder, OCR and the database are in C_ops.
The run's own bill, estimated from the same tokens, was ₹152.81. The copilot is 38% of
the cost because of the assumed two questions a claim; a different usage changes it in
proportion.

What we know today [measured]: replaying the evaluation made **165 model calls for 53
claim runs** (112 extraction calls, one per document; 53 coverage calls, one per claim). The recording keeps no token
counts, so it gives no cost ([evidence/metrics.md §1](../evidence/metrics.md)).

Also to add: image tokens (counted as input), the cost of evaluation runs, and OCR and
embedding compute (local, so infrastructure cost rather than API cost; part of C_ops).

### 4.3 Rate limits (may bind before cost does in a disaster)

```
required TPM = peak claims per minute × tokens per claim × (1 + ε_retry)
required RPM = peak claims per minute × model calls per claim
```

- Peak: 100 claims a minute (the load-test level, 3.6× the disaster average) [calculated].
- gpt-6-luna limits by usage tier [primary, S7]: Build 5,000 RPM and 2,000,000 TPM;
  Launch 10,000 RPM and 10,000,000 TPM; Grow 30,000 RPM and 180,000,000 TPM.
- At 100 claims a minute, TPM binds on Luna when a claim uses more than **20,000 tokens
  (Build), 100,000 (Launch) or 1,800,000 (Grow)** [calculated: TPM ÷ 100].
- Estimated from the load test's measured per-stage tokens: **13,491 tokens and 9.49 calls a
  claim**, assuming 2 copilot questions and 5% of a summary a claim (section 4.2; the per-stage
  tokens were measured on the fixture photos; with the damage tokens measured on public
  photos (prompt damage-v3) a claim uses about 14,235 tokens and costs ₹0.2130,
  [evidence/damage-public.md](../evidence/damage-public.md)), so at 100 claims a
  minute and ε_retry = 0: **949 requests and 1,349,107 tokens a minute** [calculated].
  Against the published tiers above that is 19% of the Build RPM limit and 67% of its TPM
  limit, and 13% of Launch TPM. The 13,491 is below the 20,000 tokens a claim at which Build
  TPM would bind. This includes the assumed two copilot questions a claim; the 1,500
  adjusters' real chats come on top.
- In the real run no call needed a retry (0.00%), so the account's limits did not bind at
  the rate it reached: 83.4 claims a minute, about 1.1 million tokens a minute [calculated:
  83.4 × 13,491]. The account's limits, read by the owner on 2026-12-15, are **30,000 RPM,
  180,000,000 TPM and 50,000 images a minute** (the Grow row above) [primary: dashboard];
  the run's busiest minute used 770 calls (2.6%) and about 1.09 million tokens (0.6%)
  [measured, [evidence/load-test-provider.md](../evidence/load-test-provider.md)]. RPM
  would bind first, at about 3,160 claims a minute [calculated: 30,000 ÷ 9.49]. The key is
  shared with other users, so are the limits (W141). Whether limits are shared across
  models, and whether regional processing applies, are [unconfirmed].

## 5. Capacity (PLAN.md section 9)

### 5.1 Formula

```
OCR workers needed = ceil( peak claims/s × OCR pages per claim × seconds per page ÷ target utilisation )
```

| Input | Normal | Disaster | Label |
|---|---|---|---|
| Average claims/s | 0.046 | 0.463 | [calculated] from S1 |
| Peak factor | ⟨set⟩ | ⟨set⟩ | [assumption]; the load test runs at 3.6× the disaster average |
| Peak claims/s | 0.046 (the average; no peak factor set) | 1.67 at the load-test level (0.463 at the 40,000-a-day average) | [calculated] |
| OCR pages per claim | **2.00** | same | [measured] (two-page synthetic scan, 2,000 pages, 0 failed) |
| Seconds per page per worker | **1.00** (P50 under load; 0.29 alone) | same | [measured] |
| Target utilisation | 0.7 | 0.7 | [assumption] |
| **OCR workers** | **1** | **5** at 1.67 claims/s; **2** at 0.463 claims/s | [calculated] |

Indication only, not a capacity input: in the intake surge simulation, the generator's
2-page scan took **about 0.7 s** for the real Tesseract with nothing else running, on one
8-CPU MacBook [measured, [evidence/failure-sims.md §3](../evidence/failure-sims.md)].

Capacity is proven only when the backlog clears. If intake succeeds but the OCR queue
keeps growing, the system has not shown the capacity. The load test must record, for each
claim, separate times for intake answered, queued, OCR done, extraction done, coverage
done and answer done, and say from which of these the 3-minute and 5-minute targets start.
Measured ([load-test.md](../evidence/load-test.md), real API, 1,000 claims in 10 minutes), seconds from the
claim's due arrival:

| Step | P50 | P95 |
|---|---|---|
| Intake answered | 4.87 | 75.71 |
| Scan read (OCR done) | 25.52 | 96.94 |
| Extraction done (target 180) | 46.47 | 114.86 |
| Coverage done (target 300) | 53.20 | 121.34 |
| All stages done | 64.81 | 131.37 |
| First copilot answer | 86.39 | 152.26 |

A copilot request answered at P50 10.86 s and P95 17.43 s (target 8 s: **fail**; measured before ADR-148, not re-measured), while its
model calls took P95 4.04 s each (2.72 calls a question): the rest is waiting for a request
thread. The backlog grew to 199 open claims at 600 s and cleared **119.8 s after the window**:
801 of 1,000 were processed inside it. Seconds a page rose from 0.29 alone to P50 1.00 under
load because OCR, the API and the load generator share one machine with its CPU at 100%, so
5 workers is an upper estimate for dedicated workers.

### 5.2 What breaks first (measured so far)

- **A hanging LLM provider stopped the whole API for about 3 minutes** when 40 extraction
  requests waited at once: model calls run inside the request thread (W113, measured in
  [failure-sims §1](../evidence/failure-sims.md)). Nothing leaked. Since ADR-148 each attempt
  is cut after 20 s with one retry, so a hung call is held after 40.5 s (measured,
  [failure-sims](../evidence/failure-sims.md)), at most 32 run at once and a circuit breaker stops calls after 3
  failures; in the re-run the API kept answering. The job queue that would re-run held
  stages on its own is designed, not built.
- **OCR runs inside the upload request** (W33). At 20 parallel clients, scan p50 was 2.7 s
  and p95 3.3 s; JSON claims stayed at p50 93 ms [measured, failure-sims §3]. At disaster
  scale this needs the queue of PLAN.md 2.6.
- **Measured in the real load test** ([load-test.md](../evidence/load-test.md)): the 40
  request threads were full from 14 s and for 96% of the run, with up to 98 requests
  waiting; CPU reached 100% at 268 s; OCR was last (first full at 479 s, 6% of the run).
  The first bottleneck is therefore the request thread, not OCR: each thread is held while
  Tesseract or the provider works (W33, W113).
- **An unread document now blocks a fast-track** (ADR-154, ADR-167: an unread or withheld
  document gives `standard_review`); extraction and coverage still do not name it (W112, W327).

## 6. ROI

### 6.1 Formula

```
annual net benefit  N = B_time + B_leak + B_pen − C_llm − C_ops − C_review
payback (months)      = 12 × C_build ÷ N        shown only when N > 0
```

We add only **non-overlapping** benefits: each event counts towards one benefit only.

| Benefit | Formula | How we avoid double counting |
|---|---|---|
| **B_time** (adjuster time) | V × (1 − r_ref) × m × c_min × ρ | Claims sent to investigation (share r_ref) are not counted as time saved |
| **B_leak** (fraud payments avoided) | P × f × u | u is the share **the current controls did not stop** that the copilot newly stops |
| **B_pen** (late-payment interest avoided) | late claims × average payout × (bank rate + 2%) × days late ÷ 365 | **Not in the base case**; shown separately so it does not overlap with B_time |

| Cost | Content |
|---|---|
| C_llm | Section 4.2: **₹0.2130 a claim, ₹3.11 lakh a year** [estimated from measured tokens per stage, A11] |
| C_ops | Cloud (OCR, database, storage), monitoring, maintenance staff, security testing, evaluation runs |
| C_review | Human review: V × r × m_r × c_min, where r is the share a person reviews (low-confidence facts, investigations, approvals) and m_r the minutes each takes |

**Capacity freed is not cash saved.** B_time is the value of adjuster time that becomes
free. It turns into cash only when spending actually falls: hiring avoided, fewer
temporary staff, less outsourcing or overtime in a disaster. That share is **ρ** (the cash
conversion rate). ρ = 1 is the upper bound "all freed time valued as money", not a cash
saving. **We do not claim headcount reduction.**

### 6.2 Assumptions

| Id | Item | Value | Label | Basis, and what would replace it |
|---|---|---|---|---|
| A1 | Claims a year V (normal days) | 1,460,000 | [calculated] | 4,000 a day × 365 (S1) |
| A2 | Extra disaster claims | 36,000 × D days | D is an [assumption] | Base case D = 0. D = 5, 10, 20 gives V = 1.64, 1.82, 2.18 million [calculated] |
| A3 | Cost of an adjuster minute c_min | ₹6.65 | [calculated] from [secondary] + [assumption] | Salary ₹4.3 lakh/year (Motor Claims Executive, AmbitionBox, self-reported, S11) × 1.3 overhead [assumption] ÷ 84,000 working minutes (250 days × 8 h × 60 × 0.7 utilisation [assumption]). Replace with the insurer's real loaded cost |
| A4 | Minutes saved per claim m | **3 / 10 / 20** (sensitivity) | [assumption] | **No source** (the "70% faster" figures are unsourced articles or vendor claims, S13, S16, S17). Replace with a time study (W117) |
| A5 | Cash conversion ρ | **1.0 / 0.3** | [assumption] | 1.0 is the capacity ceiling. 0.3 stands for "only disaster temps, outsourcing and overtime avoided", with no source. Replace with the insurer's surge staffing record |
| A6 | Average payout per claim | ₹30,000 | [assumption] | Guided by ₹20,000–35,000 averages (Policybazaar, S12) [secondary]. Injury and total loss would raise it. Gives P ≈ ₹4,380 crore a year [calculated] |
| A7 | Fraud share of claims f | 10–15% | [secondary] S13 | A share of claims by count, not motor-specific. Using it on amounts is an [assumption] |
| A8 | Newly stopped share u | **0 / 1% / 3%** | [assumption] | No source. **Base case 0** |
| A9 | Operations C_ops | ₹1 / 3 / 10 crore a year | [assumption] | Replace with a cloud estimate and a staffing plan |
| A10 | Human review r, m_r | r = 30%, m_r = 5 min | [assumption] | Gives C_review ≈ ₹1.46 crore a year [calculated: 1,460,000 × 0.3 × 5 × ₹6.65]. Replace r with the measured share sent to a person |
| A11 | LLM tokens per claim | **about 14,235 (9.49 calls)** | [estimated from measured tokens per stage] | Tokens per stage measured (real run, with damage tokens from 152 public photos, prompt damage-v3, 2026-12-16); the per-claim figures (13,491 tokens in the load test, 14,235 with damage-v3) are estimated from them, assuming 2 copilot questions and 5% of a summary a claim [assumption] (ADR-010 Correction, 2026-12-21) |
| A12 | Exchange rate | ₹92.7024/USD | [primary] S10 | Not refreshed before submission: every rupee figure converted from a USD price here uses this rate of 2026-12-11 |
| A13 | Build cost C_build | **not set** | [unconfirmed] | Needed only for payback, which is shown only when N > 0 |

### 6.3 Worked examples (illustrations of the formula under the assumptions, not results)

**① Minutes saved → capacity** (A1, A3, A4; r_ref = 0) [calculated]

| m (min/claim) | Hours freed a year | Person-days (8 h) | FTE (84,000 min/yr) | Capacity value (ρ = 1) | Cash (ρ = 0.3) |
|---|---|---|---|---|---|
| 1 | 24,333 | 3,042 | 17.4 | ₹0.97 crore | ₹0.29 crore |
| 3 | 73,000 | 9,125 | 52.1 | ₹2.91 crore | ₹0.87 crore |
| 10 | 243,333 | 30,417 | 173.8 | ₹9.72 crore | ₹2.91 crore |
| 20 | 486,667 | 60,833 | 347.6 | ₹19.43 crore | ₹5.83 crore |

1 crore = 10 million. V × c_min ≈ ₹0.97 crore per minute saved per claim.

**② Break-even: minutes saved for N = 0**

`m* = K ÷ (V × c_min × ρ)`, with K = C_llm + C_ops + C_review [calculated]

| K (annual cost) | ρ = 1.0 | ρ = 0.3 |
|---|---|---|
| ₹1 crore | 1.0 min | 3.4 min |
| ₹3 crore | 3.1 min | 10.3 min |
| ₹10 crore | 10.3 min | 34.3 min |

- ROI is most sensitive to **ρ and K**. LLM tokens are **not the main cost**
  [estimated from the measured tokens per stage under A11's assumptions: C_llm is ₹0.031
  crore a year, about 2% of the ₹1.46 crore of human review under A10]. Even a tenfold usage would stay below ₹0.3 crore.
- **A negative example:** m = 10, ρ = 0.3, C_ops = ₹2 crore, C_review = ₹1.46 crore, and
  even C_llm = 0 gives B_time ≈ ₹2.91 crore and **N ≈ −₹0.55 crore** [calculated]; with the
  measured C_llm = ₹0.031 crore it is **N ≈ −₹0.58 crore**.
  **No payback is shown in that case.**

**③ Fraud benefit (an add-on, not the base case)**: B_leak = P × f × u, P = ₹4,380 crore
[calculated]

| f | u = 0 | u = 1% | u = 3% |
|---|---|---|---|
| 10% | ₹0 | ₹4.38 crore | ₹13.14 crore |
| 15% | ₹0 | ₹6.57 crore | ₹19.71 crore |

This table shows sensitivity only, not an effect. f is a share by count used on amounts,
and u has no source. Our fraud measure (1.000 per scenario on 9 synthetic claims) is an
upper bound from the generator's own labels and **cannot be used as u** (W118).
Payee-change fraud is not quantified (no source for frequency or loss) and is left as a
qualitative benefit, so it does not overlap with B_leak.

### 6.4 What we can and cannot claim today

- **Can:** the formula; that capacity and cash are separate; the break-even minutes for a
  given cost; the measured quality numbers in [evidence/metrics.md](../evidence/metrics.md).
- **Cannot yet:** a net benefit or a payback period. m, ρ, u, C_ops and C_build are
  assumptions or unset; C_llm is estimated from measured tokens per stage (₹0.031 crore, A11) and does not decide the result.

## 7. KPIs for a pilot (how the assumptions get replaced)

| KPI | Replaces | How to measure |
|---|---|---|
| Adjuster minutes per claim, with and without the copilot, on 20 claims of equal difficulty | A4 (m) | Time study, same adjusters, alternating (W117) |
| Share of facts and claims sent to a person | A10 (r) | Already reported by the eval gate; in production from the audit trail |
| Coverage agreement and citation faithfulness on hand-checked real claims | — | The eval gate on a real labelled sample |
| Surveyor assigned within 24 h; decision within 7 days of the report | B_pen | Claim timestamps against S3's deadlines |
| Investigations opened from signals, and how many confirmed | A8 (u) | Investigator outcomes on real claims, not generator labels |
| Payouts held by an open case or voided by a payee change | qualitative fraud benefit | Audit events `payment.held`, approvals voided |
| Cost per claim and p95 latency per stage | A11, capacity | Gateway usage records, load-test traces |

## 8. What we did not build, and where it fails

The full list, with impact and the production fix for each item, is
[docs/weaknesses.md](weaknesses.md). The submission documents cover the rest:
[architecture](architecture.md), [scope matrix](scope-matrix.md),
[release notes](release-notes.md), [risk register](risk-register.md),
[exceptions and limitations](exceptions-and-limitations.md) and the
[evidence index](../evidence/README.md). The ones that matter most for this case:

- **Coverage agreement meets the target only on the gate's synthetic labels** (0.887
  against 0.80, Wilson 95% interval 0.774 to 0.947; W108, W94), per claim; per condition it is
  0.736 (103/140), every miss `unclear` against `met` (W387). On that recording the six
  misses are `unclear`; on the 160 near-real claims agreement is 0.556 and 5 claims labelled
  not met came back met, and one of three later real-model runs fast-tracked a claim
  labelled not met ([multi-agent-comparison.md](../evidence/multi-agent-comparison.md)). A
  person approves every payout (red line 3). The labels were written by agents, not claims
  experts.
- **Fraud is four rules, measured on data we built.** No trained model, no cross-insurer
  network, no inflation check for non-collision claims (W50). The three earlier rules score
  1.000 per scenario on 9 synthetic claims (W118) and the base rate on the public Kaggle
  labels (lift 0.93, W161); the shared account or phone rule (ADR-145) is measured only
  against the generator's own injection (W225).
- **No job queue yet.** OCR and model calls run inside the request; a hanging provider
  no longer stops the API since ADR-148, but held stages wait for a person (W33, W113). The
  queue is designed (PLAN.md 2.6), not built.
- **Scanned documents and photos are not scored by the gate** (W95). On 160 near-real
  claims with scans the real model scored extraction 0.549 and coverage agreement 0.556
  once ([near-real-data.md](../evidence/near-real-data.md) §4). An unread document blocks
  a fast-track (ADR-154, ADR-167).
- **Personal own damage only.** Commercial vehicles, third-party and MACT claims are out
  of scope (section 2.0).
- **Not built (non-goals):** real sign-in or SSO (the demo identity is W100), real
  payment rails, cloud deployment, trained models.
- **Not researched:** market size, buyers and licence prices (section 9).

## 9. Unconfirmed items

| # | What | Missing | How to fill |
|---|---|---|---|
| 1 | **Minutes per claim** | No sourced value | Time study (W117) |
| 2 | **Motor fraud share** | IRDAI's original for 10–15% not found; by count or amount unknown | IRDAI annual report, IIB publications |
| 3 | Labour cost | AmbitionBox is self-reported; 1.3× and 0.7 are assumptions; no surveyor fee schedule | The insurer's cost breakdown |
| 4 | IRDAI original text | Read a reprint of S3; not checked against IRDAI's site or amendments; status of a proposed ₹75,000 surveyor threshold | irdai.gov.in |
| 5 | IRDAI Fraud Monitoring Framework 2025 | Only law-firm summaries | Read the original |
| 6 | Data localisation | Whether a pseudonymised prompt is a "record"; where LLM logs must stay | Legal opinion |
| 7 | DPDP dates | Exact core-obligation date | The Gazette |
| 8 | Azure | Official prices; in-India GPT-6 deployment not in the regional table | Azure pricing, Microsoft |
| 9 | OpenAI account | Residency surcharge on Luna; long-context price; whether limits are shared across models (the limits were read on 2026-12-15, section 4.3) | Dashboard, OpenAI |
| 10 | Competitors' real performance | All figures self-reported; no demos | Demos, customer references |
| 11 | Market size, buyers, licence prices | Not researched | A market study |
| 12 | Tokens, calls per claim, retries | Filled from the real load test on 2026-12-15 (section 4.2; provider cross-check within 3.3%); the copilot share rests on two questions a claim [assumption] | evidence/load-test.md, evidence/load-test-provider.md |
| 13 | Payee-change fraud frequency and loss | No source | Qualitative only until found |

## 10. Sources (checked 2026-12-12 unless stated)

| Id | Content | Link | Label |
|---|---|---|---|
| S1 | Assignment brief: AI-Powered Motor Insurance Claims Copilot | (kept locally, not in git) | primary |
| S2 | PLAN.md sections 4 and 9 | [PLAN.md](../PLAN.md) | primary |
| S3 | IRDAI Master Circular on Protection of Policyholders' Interests, 2024 (2024-09-05), pp. 45–46. A reprint; not checked against the original | https://www.caalley.com/irdai_mc/MC_Protection_of_Policyholders_interests_2024.pdf | primary (reprint) |
| S4 | PIB: IRDAI Strengthens Regulatory Framework for Motor Insurance Claim Settlement (2025-12-16, Rajya Sabha answer) | https://www.pib.gov.in/PressReleaseIframePage.aspx?PRID=2204758&reg=48&lang=2 | primary |
| S5 | OpenAI pricing | https://developers.openai.com/api/docs/pricing | primary |
| S6 | OpenAI models | https://developers.openai.com/api/docs/models | primary |
| S7 | OpenAI rate limits | https://developers.openai.com/api/docs/guides/rate-limits | primary |
| S8 | OpenAI data residency | https://developers.openai.com/api/docs/guides/data-residency.md | primary |
| S9 | Microsoft Learn: Azure model availability by region | https://learn.microsoft.com/en-us/azure/foundry/foundry-models/concepts/models-sold-directly-by-azure-region-availability | primary |
| S10 | MSEI archive of RBI reference rates (USD/INR 92.7024 on 2026-12-11) | https://www.msei.in/markets/Currency/Historical-Data/RBIReferenceRateArchives.aspx | primary |
| S11 | AmbitionBox salaries (Motor Claims Executive and related roles) | https://www.ambitionbox.com/profile/motor-claims-executive-salary | secondary (self-reported) |
| S12 | Insurance Business: key trends shaping India's insurance claims (2024-12-03, Policybazaar data) | https://www.insurancebusinessmag.com/asia/news/auto-motor/revealed--key-trends-shaping-indias-insurance-claims-516328.aspx | secondary |
| S13 | Autocar Professional: How AI is revolutionising auto insurance customer experience | https://www.autocarpro.in/news/how-ai-is-revolutionising-auto-insurance-customer-experience-122217 | secondary |
| S14 | Tractable | https://tractable.ai/ | primary (features); figures self-reported |
| S15 | Inspektlabs | https://inspektlabs.com/ | primary (features); figures self-reported |
| S16 | Liberty General and Inspektlabs announcement (Business Standard, 2021-03-12) | https://www.business-standard.com/content/press-releases-ani/liberty-general-insurance-rolls-out-ai-based-automated-car-inspections-121031200862_1.html | primary (announcement); figures self-reported |
| S17 | Claim Genius | https://www.claimgenius.com/ | primary (features); figures self-reported |
| S18 | Shift Technology Claims Fraud product sheet | https://www.shift-technology.com/hubfs/Product%20Sheets/Product%20sheet%20-%20Claims%20Fraud%20-%20EN-US%20-%2023062025.pdf | primary (features); figures self-reported |
| S19 | FRISS | https://www.friss.com/ | primary (features); figures self-reported |
| S20 | Guidewire ClaimCenter | https://www.guidewire.com/products/claimcenter | primary |
| S21 | Duck Creek and HDFC ERGO release (2024-07-12) | https://www.duckcreek.com/resource/press-releases/duck-creek-delivers-hdfc-ergos-solution/ | primary |
| S22 | Autocar Professional: HDFC ERGO introduces AI-tech for automating motor claim settlements (2020-11-02) | https://www.autocarpro.in/news-national/hdfc-ergo-introduces-aitech-for-automating-motor-claim-settlements-77625 | primary (press); figures the company's own |
| S23 | Business Today: Universal Sompo introduces AI-powered tools (2024-07-05) | https://businesstoday.in/personal-finance/insurance/story/universal-sompo-introduces-ai-powered-tools-for-faster-processing-of-motor-claims-436068-2024-07-05 | primary (press) |
| S24 | PIB document on the DPDP Rules 2025 (2025-11-17) | https://static.pib.gov.in/WriteReadData/specificdocs/documents/2025/nov/doc20251117695301.pdf | primary |
| S25 | Tuli & Co: Data Localisation in the Indian Insurance Sector (Legal 500, 2026-10-23) | https://www.legal500.com/intelligence/india/insurance/data-localisation-in-the-indian-insurance-sector | secondary (law-firm commentary) |
| S26 | Search-result summaries only, not read in full (Tractable partners, ICICI Lombard case, IRDAI fraud framework summaries, Artivatic, DPDP 2027-05 date, ₹75,000 proposal, Roadzen) | — | secondary; never the basis of a number |
| S27 | Gen Re 2025 Fraud Survey, India non-life. **Excluded: not motor** | https://www.genre.com/content/dam/generalreinsuranceprogram/documents/india-nonlife-fraud-survey-summary-2025-en.pdf | primary (read and excluded) |
| S28 | Not obtained: PwC India "Reimagining general insurance with AI" (403) | https://www.pwc.in/assets/pdfs/industries/financial-services/reimagining-general-insurance-with-ai-moving-from-experimentation-to-measurable-roi.pdf | not obtained |
| S29 | BCG General Insurance Sector Round-up FY26 (motor premium, loss and combined ratios) | https://web-assets.bcg.com/bd/fd/f605196d4ceab2e184f670081e54/general-insurance-sector-round-up-fy-26.pdf | secondary as used here (unit reading unconfirmed) |
| S31 | GI Council, Indian Non-Life Insurance Industry Yearbook 2023-24: Table 4.3.1 Motor OD (p.79), Charts 4.3.4–4.3.5 by vehicle type (p.82). Read in the PDF on 2026-12-14 | https://www.gicouncil.in/Year-Book/GIC_Yearbook_2023-24.pdf | primary |
| S30 | Guidewire press release: Concierge AI agents for claims intake (2026-12-07) | https://www.guidewire.com/pl/about/press-center/press-releases/20261207/guidewire-launches-concierge-ai-agents-handle-claims-intake-after-hours-and-during-volume-spikes | primary (press release) |
