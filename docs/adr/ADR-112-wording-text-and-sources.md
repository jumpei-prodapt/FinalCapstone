---
id: ADR-112
title: The nine new wordings are paraphrased from the standard Indian package form and public add-on terms, with synthetic amounts where no source was read, and one clause library
importance: high
criteria: [external_commitment]
decided_by: human
status: accepted
approved_in: Owner in chat in the policy-wordings session on 2026-12-14, choosing "3件とも承認 (Recommended)" for ADR-112, ADR-113 and ADR-114
date: 2026-12-14
sources:
  - docs/adr/ADR-104-wording-set-and-peril-catalogue.md (the matrix and clause codes, approved by the owner 2026-12-14; on branch task/fix-coverage-w108)
  - https://policyholder.gov.in/motor-insurance-partial-loss-claims and its linked IRDA order IRDA/NL/ORD/MISC/006/01/2013 (GR 9 parts depreciation and the ten Section I perils; scanned PDF, OCR read locally; checked 2026-12-14)
  - 'https://taxguru.in/wp-content/uploads/2019/11/Exposure-Draft-Revisiting-the-product-structure-of-Motor-Own-Damage.pdf (IRDAI working group report, 20 Mar 2019: which GRs still shape wordings, proposed standard nil depreciation, engine and return-to-invoice wordings, the schedule text for limitations as to use, driver and geographical area; checked 2026-12-14)'
  - 'https://www.rahejaqbe.com/uploads/images/private-car-package/pdf/download/private-car-package-wording-V03.pdf (a private car package wording on the standard form, UIN IRDAN141RP0001V02200809: perils, exclusions, IDV table, CTL above 75% of IDV, general exceptions, NCB grid, towing Rs 1,500; structure only; checked 2026-12-14)'
  - 'https://www.iffcotokio.co.in/content/dam/iffcotokio/pdfs/Wording-5years_LongTerm_Package-TWP.pdf (a two-wheeler package wording, UIN IRDAN106RP0006V01201819: accessories theft only with the vehicle; structure only; checked 2026-12-14)'
  - 'https://www.universalsompo.com/assets/file/motor-private-car/motor-private-car-addon.pdf (add-on terms: depreciation waiver, engine protector incl. hydrostatic lock, consumables, key replacement, roadside assistance, NCB protector; checked 2026-12-14)'
  - 'https://taxguru.in/corporate-law/irdai-mandates-layer-motor-insurance-cover-15-december-2026.html (IRDAI/CIR/MOT/10/2026 of 2 Nov 2026: four sections from 15 Dec 2026; the annexure with the uniform wording was not read; checked 2026-12-14)'
  - "command: uv run pytest tests/unit/test_wording_set.py (every clause on its PDF page, DF-3 in the nine, one title per code, no insurer name in any wording or claim document)"
revisit_when: The IRDAI uniform wording annexure is read, a real wording replaces the synthetic set, or a deductible or towing amount is verified against GR.40 or the tariff
reviewed: false
---

## Context

ADR-104 fixed which ten wordings exist and what each clause code means. The text of the
nine new wordings still had to be written: it must read like an Indian motor wording, so
coverage and its eval test something real, but may not copy any insurer's text, logo or
name. Some amounts in the standard form point to tariff tables we could not read (the
compulsory deductible of GR.40; the two-wheeler towing limit).

## Options

1. **Paraphrase the standard form from a shared clause library, synthetic amounts labelled
   (recommended).** One function per clause code, parameterised by vehicle kind (car,
   two-wheeler), electric or not, and which add-on buys back EX-2; each wording is a list of
   clause groups paginated onto A4 pages like 2026.1. Facts come from the sources above;
   amounts not read are synthetic and say so in code (car deductible INR 1,000 as 2026.1;
   two-wheeler INR 500; towing INR 1,500 car as the standard form, INR 500 two-wheeler).
   Costs: an agent's paraphrase, not a lawyer's. Buys: one meaning per code by construction,
   tests can check it, and nothing is copied.
2. **Copy a public wording and rename the insurer.** Most realistic, but it is an insurer's
   text: refused by AGENTS.md and the brief.
3. **Shorter generic text per product.** Quick, but DF-3, EX-2 buy-back and the two-wheeler
   theft rule are what coverage judges, so they need real substance.

## Decision

Option 1 (approved by the owner on 2026-12-14). What the wordings now say that changes what is covered, for the owner:

- All ten Section I perils are base cover in every package and stand-alone wording (flood
  included), as in the standard form. PC-FT insures only fire (OD-2.2) and theft (OD-2.3);
  PC-TL insures total loss only (no OD-2.x clause; DF-3 says partial damage is not covered).
- EX-2 excludes water entering the engine (the traction battery or motor on PC-EV); EP-1
  (or EVB-1 on PC-EV) buys it back where the wording offers that add-on. TW-PKG, PC-FT and
  PC-TL offer no buy-back.
- Two-wheeler theft of accessories is covered only when the vehicle is stolen with them
  (standard two-wheeler form).
- ZD-1 is limited to two claims a period everywhere (as 2026.1; the 2019 working group's
  proposal); tyres and batteries keep their depreciation.
- Deductible INR 1,000 car, INR 500 two-wheeler (synthetic; GR.40 not read).
- TW-PKG 2026.2 (from 2026-12-15) moves to the four-section structure of IRDAI/CIR/MOT/10/2026:
  section titles and pages move, it adds the optional Section II liability to pillion riders
  (TP-2, "not taken" on our schedules) and CN-5 (the option form); the own damage cover of
  every clause is unchanged. PC-PKG4L is the car product on the same structure.

## Consequences

Coverage (I13) reads DF-3 for covers that leave a peril out. A person should read the nine
wordings once before they are shown as "modelled on real Indian documents" (W119). The
annexure of the 2026 circular may word Section IV differently; revisit when it is read.
