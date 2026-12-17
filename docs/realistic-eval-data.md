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
section 2.1. Item 1 (real-format wording): not built.

## Plan B: 1,000 near-real documents with synthetic medical documents (2026-12-17)

Asked by the owner through the PM on 2026-12-17 ("案Bで承認。医療書類の現実性のある合成データを作る
ことを目的にロジック調査と作成を走らせて"). Decision: ADR-164 (high, proposed until the owner
answers in the realistic-eval-data chat). Numbers: evidence/near-real-data.md section 6.

| Kind | Documents | Share as scans (L1-L3 evenly; the rest digital PDF) |
|---|---|---|
| repair_estimate | 320 | 50% |
| repair_invoice | 200 | 40% |
| police_report (FIR) | 160 | 90% |
| medical_report | 120 | 60% |
| driving_licence | 100 | 100% |
| policy_schedule | 100 | 0% |

Emails (320, one per claim) are outside the 1,000. RC and surveyor reports are left out on
purpose: the app's logic reads neither (RC: W321).

Medical documents are oversampled on purpose (12% of the documents) so the app's handling
of health data can be measured; the share does not describe real claims.

### Research summary (sources checked 2026-12-17; structure imitated, no text copied)

- Owner-driver compulsory PA (₹15 lakh minimum) and passenger PA pay a fixed benefit for
  death or permanent disability (100% death, 50% one limb or one eye); hospital bills are
  not reimbursed under them. Disability needs a certificate with the percentage from a
  government hospital or medical board. A final bill or pharmacy bill on such a claim is
  evidence of the injury, labelled `purpose: evidence_of_injury`, not a reimbursement
  request. The app reimburses no hospital bill.
- Third-party injury goes to the Motor Accident Claims Tribunal: MLC, FIR, discharge
  summary, itemised bills, case papers, disability certificate.
- Cashless treatment for road-accident victims (s.162 MV Act; scheme notified 5 May 2025):
  up to ₹1.5 lakh, at most 7 days from the accident; the hospital bills the scheme. Its
  renaming to PM-RAHAT (S.O. 952(E), Feb 2026) is unverified: the gazette was not read.
- Fields: discharge summary per the NABH sample format and the standard discharge summary
  used by TPAs (UHID, IP number, dates, consultant with registration number, diagnoses,
  procedure, condition at discharge, advice); MLC (number, arrival time, police station
  informed, injuries simple or grievous, doctor, seal); itemised final bill (room, ICU,
  visits, OT, implant, investigations, pharmacy).
- GST: health care services by a clinical establishment are exempt (Notification
  12/2017-CT(Rate) entry 74); a non-ICU room above ₹5,000 a day pays 5% on the whole room
  charge; medicines carry GST inside the MRP.
- Assumptions, not sourced: stay 1-10 days; fitness certificate 14-60 days after
  discharge; disability certificate 90-270 days after; bill amounts by severity.

Sources: https://testing.nabh.co/wp-content/uploads/2025/07/D.-E-Mitra_FORMAT-04_Hospital-Discharge-Summary-Format.pdf ,
https://wellness.healthindiatpa.com/Downloads/STANDARD_DISCHARGE_SUMMARY_IRDA.pdf ,
https://aiimsrishikesh.edu.in/images/upload_documents/MLC%20SOP.pdf ,
https://www.hdfcergo.com/car-insurance/personal-accident-cover ,
https://www.bajajgeneralinsurance.com/download-documents/claim/Personal_accident.pdf ,
https://session.delhi.gov.in/session/motor-accident-claims-tribunals ,
https://cleartax.in/s/gst-on-hospital-room-rent-beds ,
https://eparlib.sansad.in/bitstream/123456789/2996727/1/AU4751_QK7Bbv.pdf (all checked 2026-12-17).

### Claim logic

- 30 injured collision claims carry the 120 medical documents: 28 admitted (MLC,
  discharge summary, final bill), 2 seen in OPD (MLC); among them 14 pharmacy bills, 14
  fitness certificates and 6 disability certificates (severe injuries only).
- Admission on the incident day or the next, at a hospital in the claimant's city; the
  patient is the claimant (60%) or a passenger (40%).
- Every injured claim has an FIR whose 2022 victims field names the patient; half of them
  also describe the injury in the brief facts (labelled `injury_described`).
- Ground truth follows ADR-072: medical documents have no extraction fields; their cases
  say declared, not extracted, not cited, not indexed, readable by the injury handler. Each
  claim also says which amount is the estimate (`amount_source`).
- Every hospital, doctor, registration, UHID and licence number is fictional.

## Call-centre transcripts on the plan-B claims (2026-12-17)

Asked by the owner through the PM on 2026-12-17 (「通話記録は作成が必要」). Decision:
ADR-165. Numbers: evidence/near-real-data.md section 7. Research notes with every source:
the realistic-eval-data session's notes (summarised here).

- What a call asks (insurers' intimation pages: Bajaj, Shriram, IFFCO-Tokio, ICICI): the
  policy or vehicle number, the insured's name and mobile, the date, time, place and cause,
  the damage, the driver; the agent gives a claim number, lists the documents (policy, RC,
  licence, FIR for theft) and offers a cashless garage; theft within 24 hours; spot survey
  for major damage.
- Recording notice: IRDA's 2011 telemarketing guidance expects callers to be told; no
  regulator wording was confirmed, so the generator uses industry wording.
- Bank or payee change: no source on how insurers verify it. The RBI's vishing patterns
  are fraudsters calling customers, which an insurer's call log would not hold; the pattern
  this app sees is someone calling the insurer to move the payout (pairs with ADR-070's
  payee change and ADR-145's shared account). The 12 calls are labelled by kind:
  impersonator 4, relative 3, garage manager 3, and the insured reporting an outsider's OTP
  request 2. The agent never acts on the call: verification by call-back and approval first.
- Speech-to-text: code-switching in over 30% of Indian call-centre queries (arXiv
  2503.07522); Hinglish WER 27-70% across commercial models (vendor figure). No source
  measures spoken digits, plates or account numbers, so those traits are modelled.
- Mix (assumed; no published channel share): one call per plan-B claim: 160 first notices,
  128 follow-ups, 32 bank-detail calls (20 from the insured, 12 from someone else or an OTP report); 128 agent-edited,
  128 raw speech-to-text with timestamps and speaker ids, 64 Hinglish speech-to-text.
- Ground truth per call: the extraction facts said and how (written, spoken, relative,
  approximate); every sensitive value with the form it was said in (written, spoken,
  misheard); the injury mentions as health text; for bank calls, the request, its red flags
  and `expected_action: propose_only`.

Sources: https://www.bajajgeneralinsurance.com/blog/motor-insurance-articles/what-are-the-steps-involved-in-registering-a-motor-car-and-two-wheeler-claim.html ,
https://app.shriramgi.com/claim-intimation.html ,
https://www.iffcotokio.co.in/motor-insurance/commercial-vehicle-insurance/what-are-the-details-that-are-required-to-be-submitted-while-registering-a-claim ,
https://www.oneindia.com/2011/04/07/irdaissues-new-guidelines-ontelemarketing-aid0126.html ,
https://website.rbi.org.in/documents/87730/39016390/BEAWARE07032022.pdf ,
https://www.arxiv.org/pdf/2503.07522 ,
https://deepgram.com/learn/hinglish-voice-ai-speech-recognition ,
https://www.godigit.com/content/dam/godigit/general/investor-relations/transparency-report-140-fy-2025-26.pdf (all checked 2026-12-17).
