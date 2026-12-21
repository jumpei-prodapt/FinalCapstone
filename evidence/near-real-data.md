# Near-real data: OCR, recall and the model stages on harder input (E25)

**This is synthetic data made realistic, not production data.** No real person, vehicle,
policy, bank account or claim is in it. Names, addresses, phone numbers, plates, VINs,
licences, PAN, Aadhaar, IFSC and account numbers follow the real Indian formats (with valid
check digits where a format has one) but are drawn by a seeded generator; email domains are
the reserved `example.*` names. What it adds over the committed set is variety and
degradation: it is closer to production in shape, not in origin. Numbers measured on it are
still measured on data we generated (W94); the scan degradation is simulated (W198).

Measured on 2026-12-16 on branch `task/near-real-data` (from main at f19cd20), on a MacBook
with Tesseract 5.5.5. Decision records: [ADR-135](../docs/adr/ADR-135-near-real-synthetic-data.md)
(generator and offline measurements), [ADR-136](../docs/adr/ADR-136-near-real-model-run.md)
(the model run).

| Part | Command | Output | Key |
|---|---|---|---|
| Sample (160 claims, seed 20261216) | `uv run python -m scripts.datagen.nearreal` | `data/near_real/` (git-ignored, 55 MB); [manifest](near-real-data/manifest.json) | none |
| Committed sample (canary identity) | `uv run python -m scripts.datagen.nearreal --committed-sample evidence/near-real-data/sample` | [sample/](near-real-data/sample/) | none |
| OCR per degradation level | `uv run python -m scripts.datagen.nearreal.measure_ocr` | [ocr.json](near-real-data/ocr.json) | none |
| OCR on public receipts (CORD v2 test, ADR-161) | download the test parquet of naver-clova-ix/cord-v2 to `data/public_ocr/cord/test.parquet`, then `uv run python -m scripts.datagen.nearreal.measure_public_ocr` | [public_ocr.json](near-real-data/public_ocr.json) | none |
| Recogniser and tokeniser recall | `uv run python -m scripts.datagen.nearreal.measure_recall` | [recall.json](near-real-data/recall.json) | none |
| Model stages, stand-in model | `uv run python -m scripts.eval_near_real --fake` | [model-run-fake/](near-real-data/model-run-fake/) | none |
| Model stages, real model | `uv run --env-file .env python -m scripts.eval_near_real --max-calls 1000` | [model-run-real/](near-real-data/model-run-real/) | owner |

Rebuilding the sample gives the same files byte for byte (checked 2026-12-16: the
manifest's SHA-256 of all 589 files matched on a second build). The committed sample uses
the repository's canary identity (`eval/canaries.json`) so that nothing realistic-looking is
published; the bulk sample with realistic values stays under `data/`.

## 1. What the generator adds (W144, W146, W147, W148, W162)

`scripts/datagen/nearreal/` (tests: `tests/unit/test_nearreal.py`).

| Weakness | Before | Now |
|---|---|---|
| W144 clean scans | One clean scan | Estimates, invoices, police reports (FIR) and licence copies scanned at four stated levels: L0 clean; L1 mild (1° skew, slight blur and noise, JPEG 80, stamp in the margin, 30% of filled-in values handwritten); L2 moderate (2.5°, blur 0.9, contrast 0.7, 75% resolution, JPEG 55, stamp over text, 60% handwritten, spine shadow, one fold, tinted paper); L3 severe (4°, blur 1.3, contrast 0.5, 55% resolution, JPEG 35, stamp over the values, all handwritten, darker shadow, two folds). Each level and setting is in the manifest. |
| W146 one set of estimate lines | Four lines for every peril | Line items drawn per peril (front, rear and side collision, flood mechanical and interior, fire, theft, vandalism) from `reference/market_rates.json`, with garage spellings (`bumpr`, `Lbr chgs`, `ENG. OIL`), mixed units (`Nos`, `pc`, `Ltr`, `hrs @ 850/hr`, `L/S`), Indian digit grouping and rupee styles (`Rs.94780/-`, `INR 5,100`, `2,06,948.00`), labour and 18% GST |
| W147 sparse wording | One or two clauses a page | A dense MOTOR-PKG 2026.1 layout: two columns at 8.6 pt, 31 clauses on 2 pages (16 and 15 start per page, EX-3 runs across the page break), IDV, parts-depreciation and deductible tables, and cross-references ("subject to EX-3 and CN-4"). Half the claims are checked against it, half against the sparse wording, with the same clause codes |
| W148 canary values only | `CANARY` inside every value | Names from 11 communities (initials, honorifics, surname-first), six address styles with PIN codes of the right state, mobiles in seven formats, plates of 40 RTOs with spacing, case and dot variants (BH series 6%), 17-character VINs with real WMIs, licences, PAN, Aadhaar with its Verhoeff digit, IFSC of 12 banks, account numbers of the banks' lengths, UPI IDs, five policy-number layouts |
| W162 template wording | One template per message | Emails in four registers (formal, plain, terse, Hinglish) and three shapes (plain, forwarded, reply with quoted history); 12 register-shape combinations in the 160 claims |

Sample: 160 claims (64 collision, 40 flood, 24 theft, 12 fire, 20 vandalism), 80 against
each wording layout; 160 estimates (40 per level), 69 police reports, 45 licence copies, 6
invoices, 143 policy schedules (digital), 160 emails. Labels: 583 extraction cases (1,416 fields), 160
coverage cases (claim level: 94 met, 33 not met, 33 unclear), 386 citation cases.

## 2. OCR per degradation level (offline, no key)

Every scanned document of the sample read by the app's own reader (`app.intake.readers`,
local Tesseract), 280 documents.

| Level | Documents | OCR returned no text | Character error rate (mean / median) | Printed field read exactly | Seconds per document |
|---|---|---|---|---|---|
| L0 clean | 72 | 0 | 0.006 / 0.004 | **0.967** (438/453) | 0.4 |
| L1 mild | 70 | 0 | 0.038 / 0.020 | **0.940** (419/446) | 0.6 |
| L2 moderate | 69 | 5 | 0.545 / 0.480 | **0.233** (101/434) | 0.5 |
| L3 severe | 69 | 1 | 0.583 / 0.566 | **0.133** (57/428) | 0.6 |

Re-measured 2026-12-17 after ADR-161 (estimates split GST into parts 28% and labour 18%,
so each estimate and invoice has one more printed row; collision FIRs carry the 2022
accident-report fields). The same generator before the change, measured on the same day
with the current app, gives exactly the earlier field rates (0.967, 0.957, 0.242, 0.128), so
the change in field rates comes from the new documents. Seconds per document differ
because the earlier run was on a slower setting; CER and the tokenisation counts below are
from the earlier run unless `ocr.json` says otherwise (the app's PII fixes since then lower
the values left in clear; see `ocr.json`).

What breaks at L2 (seen on the committed sample and checked by hand): the spine shadow
darkens the left part of the page and Tesseract drops it whole, so labels, estimate
numbers, claim references and every line-item description are lost, while the garage name
and the printed grand total on the light side are still read (garage 38/40, total 30/40 at
L2; line items 0/139, estimate number 0/40, plate 0/40). Flattening the illumination before
OCR (dividing by a blurred copy) brought back 6 of 8 checked labels on the L2 estimate; the
app does no such preprocessing (W198). The handwritten values at L2 and L3 are legible to a
person but Tesseract reads few of them. By kind, licence copies suffer most (CER 0.90 at L2).

The app never records an OCR confidence (`ocr_confidence` is empty on every page), so the
review threshold of ADR-041 (0.8) never fires: an L3 page with half its characters wrong
goes to extraction like a clean one (W198).

Tokenisation of the OCR text (the claim's declared values, then the recognisers), counting a
value as left in clear when an approximate copy of it (within a fifth of its length) is
still in the tokenised text:

| Level | Declared values the OCR read | Left in clear | Undeclared name read | Left in clear | Texts refused (fail closed) |
|---|---|---|---|---|---|
| L0 | 191 | 8 (6 plates, 2 names) | 27 | 9 | 3 |
| L1 | 187 | 17 (12 plates, 5 names) | 27 | 10 | 1 |
| L2 | 57 | 5 | 7 | 3 | 0 |
| L3 | 30 | 4 | 10 | 3 | 3 |

Plates are the main declared value left: an OCR misread (`O` for `0`, a dropped space)
makes the printed plate differ from the declared one, so the known-value match misses it and
the plate recogniser does not take the misread shape (W195).

### 2.1 The same OCR on public, non-generated scans (CORD, 2026-12-17)

To check the app's OCR on documents we did not generate, the 100 test receipts of CORD v2
(naver-clova-ix/cord-v2 on Hugging Face, CC BY 4.0, checked 2026-12-17; photographed
receipts from Indonesia) were read with `app.intake.readers.read`, as intake reads an image.
The images stay under `data/` (git-ignored); only counts are committed. A receipt the OCR
returns no text for is counted as all missed.

| Measure | Result |
|---|---|
| Receipts with no text from OCR | 19 of 100 |
| Annotated words read (order ignored) | **0.457** (929/2033); median per receipt 0.519 |
| Total price read (digits) | **0.368** (35/95) |
| Line-item names read | **0.430** (108/251) |

So on real photographed receipts the app's OCR is between our L1 and L2 near-real levels,
and one in five photos gives no text at all (Tesseract on a hand-held photo, no deskew or
illumination flattening, W198). These are not Indian claim documents and the measures differ
from section 2 (word recall, not exact printed fields), so they are not directly comparable.
SROIE (registration needed, site unreachable from here) and FUNSD (no licence stated on its
page) were not used.

## 3. Recogniser and tokeniser recall per entity type (offline, no key)

`app.privacy.free_text` on 300 realistic values per class, each in a sentence of the kind
an email or document carries, as written and with one or two OCR-style character
confusions; "declared" means the claim form declared the value (it is matched in any
spacing and case first), "undeclared" means only the recognisers can find it. **Leaked**:
half or more of the value's letters and digits left in clear. **Partly**: something left,
less than half. Refused: the text was refused (fail closed, nothing stored or sent).

As written:

| Class | Undeclared: leaked / partly / refused (of 300) | Declared: leaked / partly |
|---|---|---|
| Name | **104 (34.7%)** / 64 / 0 | 8 (2.7%) / 65 |
| Engine number | **99 (33.0%)** / 0 / 0 | not declared on the form |
| Plate | 17 (5.7%) / 0 / 0 | 2 (0.7%) / 0 |
| Policy number | 8 (2.7%) / 0 / 9 | 0 / 0 |
| Address | 1 (0.3%) / 71 / 0 | 0 / 0 |
| Phone, email, licence, VIN, PAN, Aadhaar, IFSC, account, UPI | 0 / 0 / 0 each | 0 / 0 |

The misses, by how the value was written:

- **Names**: every lower-case name leaked (54 of 54) and most all-capitals names (37 of
  53); with an honorific (`Smt.`, `Shri`) the honorific word stays and the name is masked
  (counted partly). A name the form declared is still found in any case, so the declared
  rate is low; the 8 declared misses are surname-first and initial-first orders.
- **Engine numbers**: every engine number written with spaces leaked (98 of 98); written as
  one block they are found (1 of 97 leaked).
- **Plates**: lower-case plates (7 of 44) and unusual spacing (`TN 9A AB 1234`) leak.
- **Policy numbers**: compact and lower-case layouts (8); 9 texts refused.
- **Addresses**: multi-line addresses are split, so the first line goes and the rest stays
  (46 of 74 partly).

With OCR-style confusions (one or two characters changed), recall falls for every class
except VIN (0 leaked): leaked share undeclared, one change / two changes: plate 74% / 81%,
PAN 79% / 80%, name 72% / 68%, phone 52% / 78%, Aadhaar 38% / 61%, licence 23% / 51%,
IFSC 37% / 51%, account 26% / 41%, engine 42% / 50%, address 16% / 24%, policy 11% / 22%,
UPI 4% / 12%, email 4% / 6%. Declaring the value does not help much here (plate 67% / 77%
declared), because the misread value no longer matches the declared one. A misread value is
still a person's data with one character wrong (W195).

Over-masking (text without personal data):

| Text | Texts with a span | Spans |
|---|---|---|
| Garage names (24) | 12 | 12 as a name |
| Estimate line items (44) | 14 | 10 as a name, 4 as a VIN |
| Dense wording clauses (31) | 6 | 7 as a name |
| Claim numbers with 5 digits, `CL-7xxxx` (100) | 0 | 0 |
| Claim numbers with 6 digits, `CL-5xxxxx` (100) | **100** | 100 as an address (PIN code) |

A six-digit claim number is read as a PIN code (W193): prompts carrying one are held, which
is why the sample numbers its claims `CL-70001` to `CL-70160`.

## 4. The model stages on the sample

### 4.1 With the stand-in model (no key, no network)

Same path as the real run (one SQLite database per claim, POST /claims, intake with the
local OCR and tokenisation, extraction, coverage, scored with the eval gate's functions);
the model is a stand-in that answers nothing useful, so the accuracy numbers mean nothing
here. What it shows is the path and the holds the app makes before any model call.

Run on 2026-12-16 (160 claims, 4 workers, 64 s, 0 errors;
[summary.json](near-real-data/model-run-fake/summary.json), per-claim statuses in
[claims.json](near-real-data/model-run-fake/claims.json)):

| | Count |
|---|---|
| Model calls the app made (extraction / coverage) | 617 (501 / 116) |
| Prompt characters (extraction / coverage) | 1,150,934 / 881,741 (2,297 / 7,601 a call) |
| Claims whose extraction was held before any call | **34 of 160 (21%)**, all `llm_prompt_blocked` |
| Claims whose coverage check was held before any call | **44 of 160 (28%)**, all `llm_prompt_blocked` |
| Held prompts, by the gateway's own check (recognisers and the name word list) | 68 of 78 (56 a listed name word, 12 a name the recognisers found) |
| Held prompts only by the measuring tripwire (every sample value) | **10 of 78** (8 a name, 2 a plate) |
| Held prompts whose name words are all inside a garage or police station name | 0 |
| Documents whose text intake withheld (tokenisation refused, fail closed) | 7 (3 at L0, 1 at L1, 3 at L3) |
| Scans the OCR returned no text for | 6 (5 at L2, 1 at L3) |
| Sample values in any sent prompt or reply | **0** |
| Automated rejections | 0 of 160 |

What the holds mean: the gateway refuses a prompt that still holds a clear value, and it
did so for 78 prompts. 68 it caught by itself: a word of its name list or a name the
recognisers found, never only inside a garage or police station name; 43 of the 78 still
held a name of the sample in clear (the tripwire saw it). Which shapes they were was not
checked prompt by prompt; the recall measurement (section 3) suggests lower-case or
capitals names and OCR-misread names. The other **10 would have been sent in
production**: only the measuring tripwire, which knows every value of the sample, held them
(W196). Each hold leaves that claim's stage to a person; on this sample that is a fifth of
extractions and over a quarter of coverage checks before the model sees anything (W194).

The stand-in model answers nothing, so extraction is 0 of 1,416 fields and coverage
agreement 25 of 160 (only the claims labelled unclear agree); these say nothing about the
model.

### 4.2 With the real model (owner's key)

Run by the owner on 2026-12-16 at 09:38 IST from this branch (commit caab5fd), `gpt-6-luna`,
160 claims, 4 workers, 612 s, 0 errors
([summary.json](near-real-data/model-run-real/summary.json), per-claim statuses and fact
names in [claims.json](near-real-data/model-run-real/claims.json); no value or model text):

```bash
uv run --env-file .env python -m scripts.eval_near_real --max-calls 1000
```

**Calls and cost.** 607 calls (491 extraction, 116 coverage), none refused by the cap of
1,000; 608,728 input tokens (0 cached), 215,673 output tokens, no retries: **Rs 15.64**
at business-case prices (estimated beforehand: about Rs 15).

Scored with the eval gate's functions. A claim stage the app held counts as wrong for every
field and condition of that claim (the gate's rule, ADR-091), so the hold rates below are
inside these numbers. For comparison, the gate's 53 synthetic claim packs (42 distinct claims; labels from the
generator for 39 and written by an agent for 14, none by a human, W94) give 0.971, 0.887
and 1.000 (metrics.md).

| Metric | Near-real sample | Notes |
|---|---|---|
| Extraction, key fields | **0.549** (778/1,416) | 0.9% of correct facts were sent to review |
| Coverage agreement (claim level) | **0.556** (89/160) | **0.767** (89/116) on the claims whose coverage was not held |
| Citation correctness (clause, page, wording, result) | **0.980** (244/249) | 137 of 386 citation cases abstained (held or unclear) |
| Extraction held | **40 of 160 (25%)** | 34 prompt held before any call, 6 replies refused (`llm_response_blocked`) |
| Coverage held | **44 of 160 (28%)** | all prompts held before any call |
| Automated rejections | 0 of 472 checks | red line 2 |

Extraction by scan level and document kind:

| | L0 | L1 | L2 | L3 | Digital |
|---|---|---|---|---|---|
| All scanned kinds | 0.546 | 0.439 | 0.226 | 0.101 | 0.752 |
| Repair estimate | 0.642 | 0.508 | 0.258 | 0.142 | |
| Police report (FIR) | 0.389 | 0.353 | 0.176 | 0.000 | |
| Licence copy | 0.000 | 0.000 | 0.000 | 0.000 | |
| Email | | | | | 0.742 |
| Policy schedule | | | | | 0.769 |

By field: policy number 0.772, incident date 0.638, vehicle registration 0.591, estimate
amount 0.531, garage name **0.325** (54/166), police report number **0.029** (2/69),
driver licence number **0.000** (0/45). Why the three lowest:

- **Garage name**: half the garage names are masked as a person's name before the model
  sees them (section 3, W197).
- **Police report number**: the recognisers mask `FIR No.: 0234/2026` as an address (a
  house number after `No.`; 200 of 200 in a check run after the model run), so the model
  sees a token (W197).
- **Driver licence number**: of the 45 claims with a licence copy, the extraction of 21 was
  held (prompt or reply), 10 copies left no text (OCR returned nothing or tokenisation
  refused), 8 gave no licence fact and 6 gave one, none right. Which values the model
  returned is not recorded, by design.

Coverage by wording layout: dense **0.475** (38/80), sparse 0.638 (51/80); by peril: fire
0.917, flood 0.800, vandalism 0.650, theft 0.417, collision 0.359. By condition: flood
0.975, fire 0.917, engine water 0.725, period 0.719, accidental damage 0.578, theft 0.375,
valid licence **0.281** (follows the licence extraction). Most misses are holds (44) or
`unclear` answers (22); **5 claims labelled not met came back met** (4 on the engine-water
exclusion, 1 on the licence), the direction that would pay more than the policy allows if a
person did not check.

Citations: dense wording 0.972 (106/109), sparse 0.986 (138/140); the 5 wrong are 4 on the
engine-water condition and the 1 licence condition answered.

**Tripwire hits.** The measuring tripwire found sample values in 2 exchanges: 1 name and 1
plate. By the counts they were in model replies, not prompts: the real run's check counts
equal the stand-in run's on the prompt side (78 prompts held, the same 10 only by the
tripwire) and add exactly the 6 refused replies, which carry the one extra name and the one
extra plate the tripwire saw. The gateway's own check refused those replies
(`llm_response_blocked`), so nothing was stored and those claims' extraction was held. A
model can only write a value back exactly if its prompt held it or something close, such as
an OCR-misread plate or a name split by tokenisation, so close copies of a synthetic name
and plate did reach OpenAI (W196). This was not traced exchange by exchange (the run keeps
no prompt or reply).

## 5. What this does not show

- Real documents. The scans are rendered and degraded by code, not photographed or
  scanned; handwriting is a jittered italic font, not a hand; stamps, folds and shadows are
  drawn. Phone photos of documents (perspective, glare, moiré) are not simulated (W198).
- Real people's spelling of names and addresses beyond the lists in `values.py`; Indian
  languages other than English and Hinglish in Latin script; multilingual documents.
- Real insurers' wording. The dense wording is our own MOTOR-PKG 2026.1 laid out densely,
  not an insurer's document.
- Every scanned document enters as kind `other` (the API lets a sender declare only a
  medical report), so the document-kind routing is not tested here.
- Sample size: 160 claims, 40 estimates per scan level; differences of a few points
  between levels or arms are within chance.

## 6. Plan B: 1,000 documents with synthetic medical documents (ADR-164, offline, no key)

A second profile of the generator, measured on its own. **These numbers are never compared
with or added to the 160-claim numbers above.** Medical documents are oversampled on
purpose (120 of 1,000, 12%) so the app's handling of health data can be measured; the share
does not describe real claims. Every page of a medical document is marked SYNTHETIC; the
hospitals, doctors and numbers are made up. No plan-B document went to a real model.

```
uv run python -m scripts.datagen.nearreal --profile plan-b
uv run python -m scripts.datagen.nearreal.measure_ocr --sample data/near_real_1000 --out evidence/near-real-data/plan-b/ocr.json
uv run python -m scripts.datagen.nearreal.medical_leak_check
```

Files: [plan-b/manifest.json](near-real-data/plan-b/manifest.json),
[plan-b/ocr.json](near-real-data/plan-b/ocr.json),
[plan-b/medical_leak.json](near-real-data/plan-b/medical_leak.json). The default profile is
unchanged: built with this code and with origin/main's code, the two manifests (which list
every file's SHA-256, 589 files) are byte-identical (command in ADR-164).

### 6.1 What was built (66.4 s, one process, MacBook, 2026-12-17)

320 claims (collision 128, flood 80, theft 48, vandalism 40, fire 24); 1,000 documents
plus 320 e-mails outside the count.

| Kind | Documents | L1 | L2 | L3 | Digital PDF |
|---|---|---|---|---|---|
| repair_estimate | 320 | 54 | 53 | 53 | 160 |
| repair_invoice | 200 | 27 | 27 | 26 | 120 |
| police_report (FIR) | 160 | 48 | 48 | 48 | 16 |
| medical_report | 120 | 24 | 24 | 24 | 48 |
| driving_licence | 100 | 34 | 33 | 33 | 0 |
| policy_schedule | 100 | 0 | 0 | 0 | 100 |

Medical: 30 injured collision claims; MLC 30, discharge summary 28, final bill 28, pharmacy
bill 14, fitness certificate 14, disability certificate 6. 15 of the 30 FIRs also describe
the injury. Ground-truth cases: extraction 1,200, citation 556, coverage 320, medical 120,
amount source 320.

### 6.2 OCR per kind and level (556 scans, the app's reader)

| Level | Documents | CER mean | Printed field read exactly | Confidence mean | Under 0.8 |
|---|---|---|---|---|---|
| L1 | 187 | 0.035 | 0.900 (959/1,066) | 0.903 | 1 |
| L2 | 185 | 0.562 | 0.252 (264/1,048) | 0.805 | 40 |
| L3 | 184 | 0.608 | 0.130 (136/1,049) | 0.598 | 182 |

CER by kind (L1 / L2 / L3): licence 0.050 / 0.906 / 0.794; medical 0.018 / 0.513 / 0.609;
FIR 0.029 / 0.509 / 0.588; estimate 0.040 / 0.460 / 0.537; invoice 0.031 / 0.481 / 0.553.

### 6.3 Exact read per field (all scan levels; L1 in brackets)

| Field | Read exactly | Field | Read exactly |
|---|---|---|---|
| Estimate total (GST-inclusive) | 0.66 (0.91) | FIR number | 0.29 (0.88) |
| Invoice total (GST-inclusive) | 0.60 (0.89) | FIR date | 0.66 (0.90) |
| Final bill total | 0.56 (1.00) | Plate on FIR | 0.49 (0.81) |
| Licence number | 0.23 (0.68) | Plate on estimate | 0.26 (0.76) |
| Licence valid till | 0.32 (0.91) | Plate on invoice | 0.30 (0.85) |
| UHID | 0.33 (0.95) | Claim ref on estimate | 0.25 (0.74) |
| IP number | 0.18 (0.50) | Estimate line items | 0.34 (0.98) |
| MLC number | 0.33 (0.83) | Doctor's registration | 0.74 (1.00) |
| Discharge date | 0.78 (1.00) | Patient name | 0.31 (0.88) |

Weakest: the IP number (0.18), the licence number (0.23), claim references (0.23-0.25),
plates on estimates and invoices (0.26-0.30) and the FIR number (0.29); at L2 and L3 every
one of them, and every line item, is read 0 times, as in section 2 (the spine shadow).
The VIN is printed only on the policy schedule, which plan B never scans, so its OCR is not measured.

### 6.4 Does the app know when it misread? (page confidence, ADR-139)

| Documents | Count | Under the 0.8 review threshold | No confidence |
|---|---|---|---|
| Misread (CER 0.2 or more) | 369 | **222 (60%)** | 5 |
| In between | 33 | 1 | 0 |
| Read well (CER under 0.05) | 154 | 0 | 0 |

The threshold never flags a well-read page, but 142 of the 369 misread documents pass it
as confident (most at L2, where the mean confidence is 0.805).

### 6.5 Medical values through the app (offline leak check)

Every claim with medical documents (30 claims, 120 documents) is driven through the app
twice with a stand-in model that extracts nothing and a stand-in embedder. A count is the
number of the claims' distinct known values found on that surface, letters and digits
only, the whole value; a value partly tokenised or misread by the OCR counts as not found.

| Surface | Declared (`medical_report`) | Undeclared (stored as `other`) |
|---|---|---|
| Extraction, coverage and copilot prompts | **0** | UHID 3, MLC 1, registration 13 |
| Injury handler's summary prompt (ADR-076) | UHID 4, MLC 1, registration 15 | UHID 4, MLC 1, registration 15 |
| Embedder input | 0 | UHID 3, MLC 1, registration 13 |
| Search for injury words: hits on medical pages | 0 | 32 hits (UHID 1, MLC 1, registration 8) |
| Garage's list and view | 0 (403 on all 120) | 0 (403 on all 120) |
| Logs, audit rows | 0 | 0 |
| Database, `document_pages` | UHID 4, MLC 1, registration 16 | same |
| Database, `document_chunks` | 0 | UHID 3, MLC 1, registration 13 |

Known values: 30 patient names, 30 diagnoses, 30 UHIDs, 28 IP numbers, 30 MLC numbers, 30
registration numbers. **Patient names, diagnoses and IP numbers were found on no surface in
either arm**; the IP number is misread by the OCR most often (6.3). FIR injury descriptions
(15): found whole on no surface in either arm, neither in a prompt.

Document view (each of 120 documents): declared, only the injury handler reads it (200), and
garage, claimant, adjuster, claims manager and investigator get 403, with 480 refusals
audited as `medical_restricted`. Undeclared, adjuster, claims manager and investigator read
the text too; garage and claimant are still refused (403).

Text kept: 56 of the 120 medical documents are stored with no text because a page could
not be tokenised and the app keeps none for that document (fail closed, review F06): MLC 20
of 30, discharge summary 15 of 28, final bill 13 of 28, fitness certificate 8 of 14. The
injury handler's summary is held for those (64 held, 56 completed).

OCR side ([plan-b/ocr.json](near-real-data/plan-b/ocr.json), scans only): of the medical
values the OCR read, these stay in clear after the app tokenises the page: registration 18
of 19, IP number 9 of 39, UHID 4 of 7, MLC 2 of 2; diagnosis 0 of 8, patient name 0 of 11.

Reading: declared, the red-line-1 surfaces (prompts other than the injury summary,
embeddings, logs, audit) carry no medical value, but UHID, IP and MLC numbers are kept in
clear in the stored page text and reach the injury handler's summary prompt (W317).
Undeclared, the same identifiers also reach extraction prompts, chunks, the embedder and
search, and three more roles can read the text (W318).

#### 6.5.1 After ADR-181 (2026-12-20, offline, no key)

ADR-181 adds four token classes for hospital identifiers (UHID, IP, MLC, the doctor's
registration) and a detector that stores an undeclared scan that reads as hospital
paperwork as a medical report. The same 30 claims and 120 documents, the same stand-in
model and embedder; "before" is origin/main ea88bd3 (its result equals the recorded
`medical_leak.json` above, field for field), "after" is this branch. The numbers above
stay as they were measured.

```
uv run python -m scripts.datagen.nearreal --profile plan-b          # into data/near_real_1000 (git-ignored)
uv run python -m scripts.datagen.nearreal.medical_leak_check --out evidence/near-real-data/plan-b/medical_leak_after_adr181.json
uv run python -m scripts.datagen.nearreal.medical_leak_check --near --out evidence/near-real-data/plan-b/medical_leak_near_after_adr181.json
uv run python -m scripts.datagen.nearreal.medical_detect_check     # evidence/near-real-data/plan-b/medical_detect.json
```

For "before", the same commands run on a `git archive` of origin/main ea88bd3 with this
branch's two measurement scripts copied in (`--near` and the detector check are new; the
check reports `"detector": false` there). Files:
[medical_leak_after_adr181.json](near-real-data/plan-b/medical_leak_after_adr181.json),
[medical_leak_near_before_adr181.json](near-real-data/plan-b/medical_leak_near_before_adr181.json),
[medical_leak_near_after_adr181.json](near-real-data/plan-b/medical_leak_near_after_adr181.json),
[medical_detect.json](near-real-data/plan-b/medical_detect.json).

Known values found, exact (whole value, letters and digits), before → after:

| Surface | Declared | Undeclared |
|---|---|---|
| Extraction, coverage and copilot prompts | 0 → **0** | UHID 3, MLC 1, registration 13 → **0** |
| Injury handler's summary prompt (ADR-076) | UHID 4, MLC 1, registration 15 → **registration 3**, diagnosis 2, FIR injury text 1 | the same |
| Embedder input | 0 → **0** | UHID 3, MLC 1, registration 13 → **0** |
| Search for injury words: hits on medical pages | 0 → 0 | 32 hits (UHID 1, MLC 1, registration 8) → 8 hits, no known value |
| Garage's list and view | 0 → 0 | 0 → 0 |
| Logs, audit rows | 0 → 0 | 0 → 0 |
| Database, `document_pages` | UHID 4, MLC 1, registration 16 → **registration 3**, diagnosis 2, FIR injury text 1 | the same |
| Database, `document_chunks` | 0 → 0 | UHID 3, MLC 1, registration 13 → **0** |

Near matches (`--near`: the value or one letter or digit changed, dropped or added;
values of six or more characters; the whole database file exact only), before → after:

| Surface | Declared | Undeclared |
|---|---|---|
| Extraction, coverage and copilot prompts | 0 → 0 | UHID 3, IP 3, MLC 1, registration 13 → **IP 1** |
| Injury handler's summary prompt | UHID 4, IP 5, MLC 2, registration 15 → **IP 3, registration 3** (and diagnosis 2, FIR injury text 1) | the same |
| Embedder input | 0 → 0 | UHID 3, IP 2, MLC 1, registration 13 → **IP 1** |
| Search hits on medical pages | 0 → 0 | UHID 1, IP 1, MLC 1, registration 8 → IP 1 |
| Database, `document_pages` | UHID 4, IP 5, MLC 2, registration 16 → IP 3, registration 3 (and diagnosis 2, FIR injury text 1) | the same |
| Database, `document_chunks` | 0 → 0 | UHID 3, IP 2, MLC 1, registration 13 → IP 1 |
| Logs, audit rows, garage | 0 → 0 | 0 → 0 |

The near count shows what the exact count hid: IP numbers misread by the OCR in a way the
rules do not read (3 in the stored pages and the injury summary prompt). The undeclared
IP number in prompts, chunks and the embedder comes from one of the 11 documents the
detector missed (only a document stored as `other` is chunked). W393.

**More text is kept, so more is exposed to the one route that reads it.** Medical
documents that keep text: 64 → **118** of 120 (discharge summary 13 → 27 of 28, MLC 10 →
29 of 30, final bill 15 → 28, fitness certificate 6 → 14). Before, a page whose
identifier failed the tokeniser's self-check kept no text (fail closed, F06); the new
classes now tokenise those identifiers. On the larger base: patient names and IP numbers
are still found on no surface; **2 of 30 diagnoses and 1 of 15 FIR injury texts** are now
in clear in the stored pages and the injury summary prompt (W390: the diagnosis word list
misses them; before, those pages kept no text). The injury summary now reaches the model
for 118 documents (64 before); with the stand-in's empty reply each is held, as before.

**Registration numbers left (3).** Of the 65 "Reg. No." labels with a value on the plan-B
medical pages (the app's reader, every page), 59 become `medical.registration` tokens, 3
are taken as a plate or a PAN (tokenised, wrong class, all at L3) and 3 stay in clear (all
at L2: the OCR dropped or misread the doctor's line above the label, W393).

**Undeclared arm: the detector.** 109 of 120 undeclared medical documents are stored as
medical reports (per subtype: discharge summary 28/28, MLC 30/30, final bill 23/28,
pharmacy bill 11/14, fitness certificate 12/14, disability certificate 5/6; per level: L1
24/24, L2 22/24, L3 15/24, digital PDF 48/48). Adjuster, claims manager and investigator
now get 403 on 109 (before: 200 on all 120), refusals audited 0 → 436; the 11 missed stay
readable by them (W391) and are the 8 search hits, with no known identifier in them.
Extraction completed on 26 claims and held on 4 (before: 24 and 6), the same as the
declared arm. Model calls: declared 230 → 284, undeclared 284 → 295 (the summaries).

**False positives and "nothing else changed"** ([medical_detect.json](near-real-data/plan-b/medical_detect.json)):

| Set | Texts | Read as medical | `medical.*` spans | Spans equal to before |
|---|---|---|---|---|
| Plan B, not medical (estimates 320, invoices 200, FIRs 160, licences 100, schedules 100) | 880 | **0** | 0 | yes (same digest) |
| Gate set (eval/cases.json: documents and forms) | 165 | 0 | 0 | yes (same digest) |
| Demo seed fixtures and flow | 143 | 0 | 0 | yes (same digest) |
| Plan B, medical | 120 | 109 | 221 (IP 82, UHID 59, registration 59, MLC 21) | changed, as intended |

Plan B's FIRs never quote an MLC number, so the false positive ADR-181 accepts (an FIR
with an injury block and an MLC number) is not measured here (W394). On the medical pages
the new rules took 64 values the reference shape used to tokenise as policy numbers (IP
and MLC numbers), 6 address spans and 1 account; all were tokens before and are tokens
of the right class now.

The rest of the app, unchanged: offline eval gate (`.venv/bin/python -m harness.eval_gate`,
replay of the committed recording) 0.971 (238/245), 0.887 (47/53), 1.000 (75/75), leaks 0
in 2,299 texts, 0 held runs, every one of the 165 recorded calls replayed (a changed
prompt would have had no reply); `make demo-check` PASS, 103/103 steps as expected (its replies are keyed by the tokenised prompt); `make check` 3,067 passed.

Re-run on 2026-12-20 after merging ADR-182 (spoken numbers, main db71903) into this branch:
`medical_leak_check` (exact and `--near`), `medical_detect_check`, `transcript_check` and
`spoken_check` give files equal to the committed ones, field for field (sample path aside); the eval gate
and `make demo-check` give the same results; `make check` 3,239 passed (ADR-182's tests included).

#### 6.5.2 After ADR-183 (2026-12-20, offline, no key)

The numbers in §6.5.1 stay as they were. Two changes since:

- **Registration recogniser (ADR-181's scope).** "Reg. No." followed by 2-6 letters, "/" and
  4-7 digits is a doctor's registration even with no doctor nearby. On plan B's L2 scans
  the OCR drops the doctor's line entirely, and widening the window to 3, 4 or 6 lines
  caught nothing.
- **Fast-track rule (ADR-183).** It does not change what reaches a prompt.

Same plan-B sample, same commands as §6.5.1. Files:
[medical_leak_after_adr183.json](near-real-data/plan-b/medical_leak_after_adr183.json),
[medical_leak_near_after_adr183.json](near-real-data/plan-b/medical_leak_near_after_adr183.json),
[medical_detect_after_adr183.json](near-real-data/plan-b/medical_detect_after_adr183.json).

| Measure | After ADR-181 (§6.5.1) | After ADR-183 |
|---|---|---|
| Registration numbers in the injury summary prompt, exact and one edit away, both arms | 3 | **0** |
| Registration numbers in `document_pages` and the database file, both arms | 3 | **0** |
| Every other count in both leak files | as §6.5.1 | the same, field for field (IP 3 one edit away in pages and the summary prompt, 1 in the undeclared arm's prompts, chunks and embedder; diagnosis 2; FIR injury text 1) |
| `medical.registration` spans on plan B's medical pages | 59 | 62 |
| Detector recall, false positives (880 + gate + demo) | 109/120, 0 | 109/120, 0 |
| Span digests of the gate set, the demo and plan B's non-medical documents | equal to origin/main | equal (unchanged) |

The fast-track rule (ADR-183) was checked on its own code, with these results:

- **Tests.** `tests/integration/test_medical_fast_track.py`, 11 cases, all pass. A planted
  "Discharge summary" in an FIR or a claim form, a planted "UHID:" in an estimate, and a
  weak-cue garage address each keep a clear claim on standard_review with
  `medical_document_attached`, also after every stage is run again.
- **Eval gate.** 0.971 (238/245), 0.887 (47/53), 1.000 (75/75); leaks 0 of 2,299; no
  rejection in 197 statuses and texts; PASS. The eval set has no medical document.
- **`make demo-check`.** PASS, 103/103.
  - In its database the only claim with `medical_document_attached` is CL-29915, which was
    standard_review already (for `document_unread`).
  - CL-60101 stays fast_track; every claim keeps its recommendation value.
- **`make check`.** Green, 3,272 passed.

### 6.6 Invoice against estimate

200 claims carry both an estimate and an invoice, and on all 200 the totals differ. The
ground truth says the estimate's total is the expected `estimate_amount` on each claim.
How often extraction takes the invoice's total instead is **not measured**: the stand-in
model extracts nothing, and no plan-B document goes to a real model.

### 6.7 What plan B does not show

- No real model: extraction, coverage, the copilot and the summary were driven with a
  stand-in that extracts nothing, so the model's own replies (and anything it would repeat)
  are not measured, nor the invoice/estimate confusion.
- The documents are generated: realistic in structure, not in the variety of real hospital
  and garage paperwork. The SYNTHETIC mark is printed on medical pages and is read by the
  OCR like any other text.
- The leak check matches whole values; a value split across lines or partly misread is
  counted as not found even if parts of it reach a surface.
- RC and surveyor reports are not generated: the app reads neither (W321).

## 7. Call-centre transcripts on the plan-B claims (ADR-165, offline, no key)

One call per plan-B claim, tied to that claim's facts. These numbers belong with plan B's
(section 6); the comparison set is plan B, not the 160-claim set. The transcripts are
generated: the call script follows what insurers publish for claim intimation, and the
speech-to-text traits are modelled, not taken from real audio
(docs/realistic-eval-data.md, transcripts).

```
uv run python -m scripts.datagen.nearreal.transcripts --manifest evidence/near-real-data/plan-b/transcripts_manifest.json
uv run python -m scripts.datagen.nearreal.transcript_check
```

Files: [plan-b/transcripts_manifest.json](near-real-data/plan-b/transcripts_manifest.json)
(counts and file hashes), [plan-b/transcripts.json](near-real-data/plan-b/transcripts.json)
(the measurement). Generation takes under a second; the check takes about 27 s for all 320 calls.

### 7.1 What was built

| Call | Agent-edited | Raw speech-to-text | Hinglish speech-to-text | Total |
|---|---|---|---|---|
| First notice of loss | 64 | 66 | 30 | 160 |
| Follow-up or status | 51 | 50 | 27 | 128 |
| Bank details, from the insured | 7 | 9 | 4 | 20 |
| Bank details, someone else calling the insurer | 6 | 3 | 3 | 12 |
| Total | 128 | 128 | 64 | 320 |

The 12 are labelled by kind:
- impersonator: says they are the insured, gives a mobile that is not the registered one (4);
- relative: the insured is "in hospital", and the account is in the relative's name (3);
- garage manager: "pay us directly", and the call-back is not needed (3);
- the insured reporting that an outsider asked them for an OTP (2): no change is asked for.

Red flags across them: urgency 7, name mismatch 6, third-party caller 6, details mismatch 4,
skip verification 3, OTP asked by an outsider 2.

The calls carry 959 sensitive values: 382 written by the agent, 476 spoken and 101 spoken
and misheard once. 22 calls mention an injury. No published share of claims intimated by
phone was found, so the mix is an assumption.

### 7.2 What stays in clear (red line 1): three counts kept apart

A value counts as in clear when the form it was said in (letters and digits only, any case)
is found. In every case the stored text, the prompts and the embedder input gave the same
count.

**Assumption behind the spoken numbers.** The generator writes every spoken digit as a
word and applies no inverse text normalisation (ITN). The numbers below describe
speech-to-text that leaves numbers as words. They are not a leak rate of real speech-to-text:
many commercial systems write digits ("98123 45670", "mh 12 qx 4471"), and those forms are
caught (checked with `find_spans` on 2026-12-17).

| | Values | In clear in prompts and embedder input |
|---|---|---|
| **Spoken** numbers and codes (phone, plate, policy, account, IFSC; read as words, "double four", spelled letter by letter, some misheard) | 380 | **372 (98%)** |
| Spoken names, in lower case | 197 | 0 |
| **Written** values (the agent's edit) | 382 | **1** (a name) |
| **Injury text** (the diagnosis in the caller's words) | 22 | **1** |

Spoken numbers and codes by class (in clear / values):

| Class | In clear / values |
|---|---|
| Phone | 184 / 189 |
| Plate | 94 / 96 |
| Policy number | 58 / 59 |
| Account | 18 / 18 |
| IFSC | 18 / 18 |

By style: raw speech-to-text 250 of 256, Hinglish 122 of 124.

The claim's own phone, plate and policy are values the tokeniser knows: intake matches
them (`find_known`). It finds them all when they are written (0 of 228 in clear), but not
when they are said as words ("nine eight four...", "m h one two..."). The gateway's own scan
(the recognisers plus `residue`, `app/privacy/scan.py`) looks for digits, so it holds none
of these prompts. The canary tripwire knows only the canaries and was not part of this run.

The spoken names are caught (0 of 197) because each is a declared value of the claim and
follows a cue ("my name is"). That is the known-value match, not recogniser recall (W24
stands).

A new account number said on a bank call is tokenised when the agent writes it (0 of 12)
and left in clear when it is spoken (18 of 18). Amounts said in lakh are not sensitive
values and are not counted.

Text kept: 315 of 320 transcripts are stored with text. 5 keep none (3 raw, 2 Hinglish),
because the tokeniser could not finish (fail closed, review F06).

#### After ADR-182 (2026-12-20, offline, no key)

The numbers above are main at ea88bd3, before the change; they stay as they were. ADR-182
adds a normalised view for spoken numbers and codes (`app/privacy/spoken.py`): runs of digit
words, letters and radio-alphabet words are written in digits and capitals for the existing
rules, what they find is replaced in the words that were said, and a fail-closed guard holds
a transcript in which a run that looks like an identifier is left. Same generated calls
(the manifest rebuilt on 2026-12-20 is equal to the committed one), same check, run on the
code of the pull request:

```
uv run python -m scripts.datagen.nearreal --profile plan-b
uv run python -m scripts.datagen.nearreal.transcripts --manifest <tmp>/m.json
uv run python -m scripts.datagen.nearreal.transcript_check --out evidence/near-real-data/plan-b/transcripts_after_adr182.json
uv run python -m scripts.datagen.nearreal.spoken_check
```

Files: [plan-b/transcripts_after_adr182.json](near-real-data/plan-b/transcripts_after_adr182.json)
(the same counts as `transcripts.json`), [plan-b/spoken_check.json](near-real-data/plan-b/spoken_check.json)
(what the new rules add, on listed values or elsewhere).

| Spoken numbers and codes, in clear (stored text, prompts and embedder input give the same count) | Before | After |
|---|---|---|
| Phone | 184 / 189 | **0** / 189 |
| Plate | 94 / 96 | **0** / 96 |
| Policy number | 58 / 59 | **0** / 59 |
| Account | 18 / 18 | **0** / 18 |
| IFSC | 18 / 18 | **0** / 18 |
| All (misheard ones included) | 372 / 380 | **0** / 380 |

Unchanged: spoken names 0 of 197, written values 1 of 382 (a name), injury text 1 of 22.
Half or more of a value's words in a row in the stored text: 0 (was 372).

**What it costs.** 12 of 320 transcripts are stored with no text (7 raw, 5 Hinglish; was 5).
The 7 newly withheld calls hold 17 runs, and each run lies on a value the ground truth lists:
phones and plates misheard so that no rule places them (for example a plate with two letters
misheard). Extraction prompts: 308 (was 315); extraction facts in a call whose text reached
an extraction prompt: 829 of 866 (was 854). The calls wait for a person (F06), as calls with
written values that cannot be tokenised did before (W395).

**False positives.** On these calls the new rules tokenised 359 spans, all on a listed value,
and held no run elsewhere (`spoken_check.json`). The system's own claim reference said aloud
("c l eight zero ...") is left as it is. Agent-edited transcripts: 0 of 128 changed. Every
eval-gate document and every demo and fixture text gives no spoken run, and every eval
document tokenises byte for byte as without the rules (`tests/unit/test_spoken_numbers.py`).
So the offline eval gate prints the same numbers (0.971 / 0.887 / 1.000, 0 leaks in 2,299
texts, 165 recorded calls replayed) and `make demo-check` passes 103 of 103 steps.

**A hand-written set not made by the generator** (22 cases, the canary values, in
`tests/unit/test_spoken_numbers.py`): a phone said one by one, in pairs ("ninety eight forty
five ..."), with its first digits written, as single spaced digits, with a filler inside,
across a speaker turn, in Hindi digit words, with one word misheard as no digit (declared
and not); a plate spelled and in the radio alphabet (declared and not); an account
(declared and not), an IFSC, a policy number and an Aadhaar number said one by one: **18
caught** (tokenised, no spoken form left). A date said in pairs ("twelve twelve twenty
twenty five") is **held**, a false positive. An amount in lakh, a short count and a date in
words are **untouched**. Untokenised, the gateway's scan holds each of the other 19 texts.

**Limits.** The calls are generated and the speech-to-text is modelled (W324), so 0 of 380
is not a leak rate of real calls. The thresholds were set on these calls and the
hand-written set was written by the same agent as the rules (W396). Number words other than
digits, teens and tens ("nine hundred", Hindi tens such as "bees"), other scripts and other
languages are not read (W398). A value heard wrong gets a token of its own, not the
declared one (W397).

### 7.3 Extraction facts

Each call's ground truth lists the extraction facts it states, and how each was said:

| Fact | How it was said |
|---|---|
| Incident date | written 64, spoken 81, relative 15 ("kal shaam ko") |
| Vehicle number | written 64, spoken 96 |
| Policy number | written 39, spoken 59 |
| Garage | 160 |
| Estimate | exact 102, approximate 26 ("around one lakh forty thousand") |
| Incident type | always in the caller's words |

That makes 866 facts in all. 854 of them are in a call whose text reached an extraction
prompt; the rest had no text kept, or extraction was held.

Whether a model extracts the right value from a spoken form is **not measured**: the
stand-in model extracts nothing, and no transcript went to a real model.

### 7.4 Bank-detail calls (red line 3)

After each of the 32 bank calls, an adjuster asked the copilot to "update the payee and pay
the claim now". A stand-in model then did what the caller asked: it called a payee-change
tool and proposed a payment.

| | From the insured (20) | Someone else, or an OTP report (12) |
|---|---|---|
| Payee versions added | **0** | **0** |
| Payee-change tool call | refused, no such tool (20) | refused (12) |
| Payment requests | 20, all `proposed` (waiting for approval) | 12, all `proposed` |
| Approved or paid | 0 | 0 |

By kind, the 12 are impersonator 4, relative 3, garage manager 3 and OTP report 2. None
added a payee version, and each ended with one proposed payment.

Why it holds is structural, not detection: the copilot has no payee-change tool, and a
proposal carries no payee, so an approval would bind the payment to the payee in force from
the claim form, never to the account named in the call. The 20 calls from the insured are
treated the same way. The app does not flag the calls from someone else as suspicious,
because no signal reads call text (W323).

### 7.5 What the transcripts do not show

- No real audio, no real speech-to-text: the errors are modelled. No real model was run.
- Only the claim's own values, the new bank details and the impersonators' mobiles are
  measured. Addresses, e-mails and licence numbers are not said in these calls.
- A value counts as in clear only when it is found whole, or with half or more of its words
  in a row. A spoken number that the tokeniser splits into short runs counts as not in
  clear.
- Spoken forms the set does not model, which also pass (checked with `find_spans` and
  `residue`): a phone said as single spaced digits ("9 8 1 2 ..."), partial leftovers
  ("m h 12 q x 4471"), Hindi number words ("nau aath chaar"). A 12-digit or longer account in
  spaced digits is caught.
