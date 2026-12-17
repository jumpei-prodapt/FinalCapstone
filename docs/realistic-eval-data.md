# Realistic evaluation data — plan per item

Status: plan, 2026-12-17. Scope: the near-real evaluation data (ADR-135,
`scripts/datagen/nearreal/`, `evidence/near-real-data.md`). Survey done on 2026-12-17;
sources below are links, checked 2026-12-17, and need a re-check before they are relied on.
Owner's picks are recorded in the last section. Rules: existing wordings, citation labels
and gate numbers stay unchanged; no real personal data; any change of evaluation data or
method that alters a presented number is a high-importance ADR the owner decides.

| # | Item | What changes | What it affects | Cost | Freeze risk |
|---|---|---|---|---|---|
| 1 | Policy wordings (owner chose option 1) | Add one extra wording generated to the IRDAI-standard Private Car Package structure (UIN, definitions, depreciation-by-age table, IDV, add-on endorsements); structure only, no insurer text | New, separately measured retrieval/citation number; current wordings, 386 labels and `make gate-ai` untouched | 3–4 h (generator + ~30 labels + measure) | Medium: new number to present |
| 2 | Police reports (FIR) | Align generated FIR to the CMV (Fifth Amendment) Rules 2022 accident form fields (FIR no., police station, date/time/place, victims, IO); cite BNS sections instead of IPC | Extraction on near-real FIRs; OCR rates on the 280 scans may move | 2 h + re-measure | Medium: re-measured OCR numbers |
| 3 | Repair estimates and invoices | Split labour 18% / parts 28% GST in the generator; mark estimate vs final tax invoice | Generated documents only. Checked: no business rule reads GST (`grep -ri gst app` hits only a word list in `app/privacy/wordlists.py`) | 1 h + re-measure OCR | Low–medium |
| 4 | OCR benchmark on public sets | Measure the app's OCR on SROIE / CORD / FUNSD under `data/` (git-ignored), commit counts and rates only; licences checked first | New number for non-generated scans; nothing existing changes | 3 h (download, adapter, run) | Low code risk; licence check needed |
| 5 | Driving licences | Align the generated licence to the Sarathi layout (no Indian dataset exists; IDNet is US/EU) | Near-real licence images; OCR re-measure | 1–2 h | Low |
| 6 | Emails | Optional external extraction check on Cleanlab `insurance-claims-extraction` (card to check: synthetic?, licence; not Indian) | New external number only | 2 h | Low |

Deferred regardless of picks:

- **Option 2 for wordings** (replace the current wordings with real-format ones): needs
  relabelling the 386 citations, re-measuring the AI gate and updating every doc quoting
  those numbers. Recorded in `docs/roadmap.md` and `docs/weaknesses.md` (W305).

Sources (checked 2026-12-17):

- Wordings structure: ICICI Lombard, SBI General, Universal Sompo, IFFCO Tokio Private Car
  Package Policy wordings (structure only, no text copied):
  https://www.icicilombard.com/docs/default-source/default-document-library/private-car-package-policy-wording.pdf?sfvrsn=39fd6fc2_12 ,
  https://www.sbigeneral.in/buy-online/uploads/policy_pdf/MotorprivateCarPolicyWording.pdf ,
  https://www.universalsompo.com/assets/file/motor-private-car/motor-private-car-policy-wordings.pdf ,
  https://www.iffcotokio.co.in/content/dam/iffcotokio/policy-wordings/motor/PRIVATE_CAR_PACKAGE_POLICY-3-YEARS.pdf
- FIR form: https://taxguru.in/wp-content/uploads/2022/03/Central-Motor-Vehicles-fifth-Amendment-Rules-2022-FORM.pdf
- GST on repairs: https://www.acko.com/car-insurance/blogs/can-car-insurer-refuse-reimburse-gst-claim/ ,
  https://taxclue.in/gst-on-vehicle-repair , GST Council circular 217/11/2024.
- OCR sets: SROIE (ICDAR 2019), CORD (clovaai), FUNSD (Jaume et al. 2019).

## Owner's picks

Owner, in chat, 2026-12-17: build items 1, 2, 3 and 4 before the freeze; items 5 and 6
recorded for later (W306); wordings option 2 deferred (W305). Decision: ADR-161.

Built in this pull request: item 3 (GST split, `scripts/datagen/nearreal/estimates.py`) and
item 2 (2022 accident-report fields on collision FIRs; FIRs already cited BNS/BNSS). Item 4
(public OCR benchmark): CORD v2 test only, after the owner's yes to download (2026-12-17);
SROIE and FUNSD not used (registration; no stated licence). Result: evidence/near-real-data.md
section 2.1. Item 1 (real-format wording): not built. Item 5 (licences) is in progress in a
separate task, licence-card-canary (2026-12-17): a synthetic Indian licence-card generator
moved to canary values, in its own pull request; it is not built here.
