---
id: ADR-164
title: A second near-real profile (plan B) of 1,000 documents on 320 claims with 120 synthetic medical documents, measured apart; the 160-claim profile and its numbers stay unchanged
importance: high
criteria: [presented_claim, red_line_control]
decided_by: human
status: accepted
approved_in: 'Owner in chat in the realistic-eval-data session on 2026-12-17 ("案2で承認": option 2, plan B as a second profile, the 160-claim profile and its numbers unchanged). Plan B itself was approved earlier in the PM chat; the independent advisor (Fable) recommended option 2, advice only'
date: 2026-12-17
sources:
  - docs/realistic-eval-data.md (plan B section; research of 2026-12-17 with links)
  - https://testing.nabh.co/wp-content/uploads/2025/07/D.-E-Mitra_FORMAT-04_Hospital-Discharge-Summary-Format.pdf (NABH sample discharge summary, structure only, checked 2026-12-17)
  - https://wellness.healthindiatpa.com/Downloads/STANDARD_DISCHARGE_SUMMARY_IRDA.pdf (standard discharge summary fields, checked 2026-12-17)
  - https://aiimsrishikesh.edu.in/images/upload_documents/MLC%20SOP.pdf (MLC practice, checked 2026-12-17)
  - https://cleartax.in/s/gst-on-hospital-room-rent-beds (Notification 12/2017-CT(Rate) entry 74 and the Rs 5,000 room proviso, checked 2026-12-17)
  - "Unverified: the renaming of the cashless scheme for road-accident victims to PM-RAHAT (S.O. 952(E), Feb 2026) comes from a web-search summary of https://egazette.gov.in/WriteReadData/2026/270414.pdf; the gazette itself was not read (2026-12-17). Nothing in the generator depends on it"
  - "command: grep -n 'MEDICAL_REPORT' app/extraction.py app/coverage.py app/search.py app/copilot/*.py app/parties.py app/recommendation.py (what the app does with a medical report, ADR-072)"
  - "command: uv run python -m scripts.datagen.nearreal --profile plan-b (counts and build time in evidence/near-real-data/plan-b/manifest.json)"
  - "command: uv run python -m scripts.datagen.nearreal.measure_ocr --sample data/near_real_1000 --out evidence/near-real-data/plan-b/ocr.json"
  - "command: uv run python -m scripts.datagen.nearreal.medical_leak_check (evidence/near-real-data/plan-b/medical_leak.json)"
  - "command: D=$(mktemp -d); git archive origin/main app harness scripts tests/fixtures pyproject.toml | tar -x -C $D; W=$PWD; (cd $D && PYTHONPATH=$D uv run --project $W python -m scripts.datagen.nearreal --out $D/old); uv run python -m scripts.datagen.nearreal --out $D/new; cmp $D/old/manifest.json $D/new/manifest.json (the default profile is unchanged: same manifest, which lists every file's SHA-256; result in evidence/near-real-data.md section 6)"
revisit_when: Real (de-identified) hospital documents become available from a partner, the app starts extracting anything from a medical report, or a recogniser for hospital identifiers (UHID, IP number, registration number) is added
reviewed: false
---

## Context

The assignment asks for about 1,000 PDF and scanned documents. The volume set v2 has 1,000
documents from plain templates (W162); the near-real set (ADR-135) is realistic but has only
160 claims and no medical documents, so the app's handling of health data (ADR-072: declared
at upload, never extracted, cited or indexed, not summarised for anyone but the injury
handler (ADR-076), readable only by the injury handler) is not exercised on realistic hospital paperwork. The owner approved plan B in the
PM chat on 2026-12-17: 1,000 near-real documents with realistic synthetic medical documents
as the main goal. Changing the evaluation data alters presented numbers and touches red
line 1, so the importance is high.

## Options

1. Keep v2's template documents as the documents row. No work; no realistic medical
   documents, and health-data handling stays unmeasured on hospital paperwork.
2. Plan B as a second profile of the near-real generator (`--profile plan-b`, 320 claims,
   seed 20261217, data/near_real_1000/): fixed per-kind quotas (estimates 320, invoices 200,
   FIRs 160, medical 120, licences 100, schedules 100 = 1,000; emails apart), a scan share per
   kind (50/40/90/60/100/0 %, scans at L1-L3 evenly, the rest digital), 120 medical documents
   on 30 injured collision claims (MLC 30, discharge summary 28, final bill 28, pharmacy 14,
   fitness 14, disability 6), measured apart (OCR per kind and level, an offline leak check
   through the app). The 160-claim profile, its files and every number already presented
   stay unchanged. Costs one more profile to maintain.
3. Replace the 160-claim profile with plan B. One data set, but every near-real number
   presented so far (OCR, recall, the owner's real-model run E25) would have to be measured
   again, the real-model run needs a key and a budget, and the freeze is today.

## Decision

Option 2, approved by the owner. It reaches the documents volume with realistic content and measures
health-data handling on it without moving any number already presented. Plan B's numbers sit
in their own table and are never compared with or added to the 160-claim numbers. Medical
documents are oversampled on purpose (12% of the documents, on 9% of the claims) so
health-data handling can be measured; the share does not describe real claims. No plan-B
medical document goes to a real model, and no generated file or screenshot is committed.

## Consequences

- The ground truth follows ADR-072: medical documents have no extraction fields; their
  cases say declared, not extracted, not cited, not indexed, readable by the injury handler.
  The known medical values (patient, diagnosis, UHID, IP number, MLC number, the doctor's
  registration number) are recorded so leak checks can run.
- CPA (owner-driver) and passenger PA pay a fixed benefit for death or disability; they do
  not reimburse hospital bills. A final bill or pharmacy bill on such a claim is labelled
  `purpose: evidence_of_injury` in the ground truth: evidence that the injury happened, not
  a request to reimburse it. The app reimburses no hospital bill.
- Half of the 30 injured claims' FIRs describe the injury in the brief facts (labelled
  `injury_described`). An FIR is never a medical report, so ADR-072 does not protect this
  health text; the leak check counts how much of it reaches the model.
- Every claim also has an `amount_source` case: the estimate's total is the expected
  `estimate_amount`, the invoice's total is not. Whether extraction confuses the two needs
  a model run; the stand-in model extracts nothing.
- Scope of the leak check, exactly: offline, a stand-in model that extracts nothing and a
  stand-in embedder; every claim with medical documents, sent twice: declared
  (`document_kind=medical_report`) and undeclared (stored as `other`, W78, W244). Routes
  measured: intake, extraction and coverage prompts; the injury handler's summary prompt
  (POST /documents/{id}/summary, ADR-076), counted apart; the embedder's input; a search
  for injury words; what a linked garage can list and read; the document view of garage,
  claimant, adjuster, claims manager, investigator and injury handler; log records; audit
  rows; the SQLite file, table by table. "No value reaches a prompt" is claimed only for
  these routes, with this stand-in model; a real model's replies are not measured. The app
  is not changed here; the owner decides from these numbers whether a fail-closed medical
  detector is worth a red-line change.
- UHID, IP number and MLC number are identifiers tied to a health record; no recogniser
  covers them, so they stay in clear in stored page text and reach the injury handler's
  summary prompt (ADR-076). Recorded as a red-line weakness, priority high (W317); the
  doctor's registration number is a public professional id, lower risk. The fix (label-
  anchored recognisers) comes after the presentation, not in this PR.
- Every page of a medical document carries a SYNTHETIC mark at the top and the foot.
  Hospital, doctor and pharmacy names are made up from common Indian words and names: a
  real hospital brand may use the same word and a real person may share a doctor's name.
  Registration numbers use council codes no Indian council uses; UHID, IP and MLC numbers
  keep the real shape so the app treats them as it would a real one (a "SYN-" prefix made
  the recognisers misread them as phone or policy numbers).
- The structure imitates real formats; no text is copied. The generated data stays in git-ignored data/; only the manifest and the
  metrics are committed.
- What the leak check found and what plan B does not show are recorded in
  evidence/near-real-data.md section 6 and docs/weaknesses.md (W317 onwards).
- Not run on plan B: the model stages with a real model (no key in this task).
