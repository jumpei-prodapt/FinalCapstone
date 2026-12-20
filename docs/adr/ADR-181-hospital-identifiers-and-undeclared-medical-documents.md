---
id: ADR-181
title: Hospital identifiers (UHID, IP, MLC, the doctor's registration) are tokenised as medical classes, and a scanned document that reads as medical is stored as a medical report even when not declared
importance: high
criteria: [red_line_control, presented_claim]
decided_by: ai
status: proposed
date: 2026-12-20
sources:
  - docs/weaknesses.md W317, W318 (index rows; ADR-164 records both)
  - evidence/near-real-data.md section 6.5 (the offline leak check, both arms) and evidence/near-real-data/plan-b/medical_leak.json
  - docs/adr/ADR-072-medical-documents-restricted.md (what a medical report is and who reads it)
  - docs/adr/ADR-164-near-real-1000-documents-medical.md (plan B, how the identifiers are generated)
  - "command: grep -n 'MEDICAL_REPORT' app/extraction.py app/coverage.py app/search.py app/copilot/*.py app/parties.py app/recommendation.py app/intake/documents.py (every place ADR-072 is enforced keys on Document.kind)"
  - "command: grep -n 'readers.read\\|def store\\|_refresh_if_unread' app/intake/documents.py (OCR runs inside the upload, before store; a page whose OCR is pending gets its text on a later resend)"
  - "command: grep -rliE 'discharge summary|UHID|MLC|Reg\\. ?No|Regn|hospital' eval (empty on 2026-12-20: the gate set holds no hospital wording)"
  - "command: grep -n 'uhid=\\|ip_number=\\|mlc_number=\\|registration=' scripts/datagen/nearreal/medical.py (the shapes plan B prints)"
revisit_when: Real (de-identified) hospital documents are available to measure the recognisers and the detector on; a model-based document classifier is added; or a false positive hides a motor document from an adjuster in a pilot
reviewed: false
---

## Context

The offline leak check of plan B (ADR-164, evidence/near-real-data.md section 6.5) shows
two gaps against red line 1:

- **W317.** No recogniser knows a UHID, an IP (in-patient) number, an MLC (medico-legal case)
  number or a doctor's registration number. Even on a declared medical report they stay in
  clear in `document_pages.text_tokenised` (UHID 4, MLC 1, registration 16 known values)
  and reach the injury handler's summary prompt (UHID 4, MLC 1, registration 15).
- **W318.** A medical document uploaded without `document_kind=medical_report` is stored
  as `other`. ADR-072's restrictions all key on `Document.kind`, so none apply: the same
  identifiers reach extraction, coverage and copilot prompts (UHID 3, MLC 1, registration
  13), chunks and the embedder, search returns its pages, and the adjuster, claims manager
  and investigator can read the text.

A mock grading capped Security at 2/5 on this evidence. Patient names, diagnoses and IP
numbers were found on no surface in either arm (the IP number only because OCR misreads
it most; 9 of 39 read IP numbers stay in clear after tokenising, section 6.5).

Constraints: text reaches an LLM only through the gateway, tokenised; the system never
classifies with an LLM at intake (no model call before tokenising); OCR runs inside the
upload request, before the document is stored, so the clear page text is in memory there;
the eval gate set and the demo data contain no hospital wording (command above), so a
change that only fires on hospital wording should leave their prompts byte-identical.

## Options

### (a) W317: recognisers for hospital identifiers

**a1. Label-anchored recognisers with four new token classes (recommended).**
- New classes, prefixes in `CLASS_PREFIX` style (letters only, so `tok_<prefix>_<body>`
  keeps its three parts): `medical.uhid` → `uhid`, `medical.ip_number` → `ipno`,
  `medical.mlc_number` → `mlc`, `medical.registration` → `mreg`. Normalised like the other
  identifiers (letters and digits, upper case). Clear values go to the vault, encrypted,
  as for every class.
- Rule `medical_identifiers` (its own function in `app/privacy/recognisers.py`), placed
  right after `cued_values`, so a label decides the class before a shape rule reads the
  value as a phone or a long number:
  - a label, then the value: `UHID`, `MRN`, `MR No`, `Hospital ID`, `Patient ID` →
    UHID; `IP No`, `IPD No`, `IP Number`, `In-patient No`, `Admission No` → IP number;
    `MLC No`, `MLC Number`, `Medico-legal case No` → MLC number. The value is one run of
    letters, digits, `/` and `-` (4 to 24 characters, at least one digit), also with
    single spaces between groups;
  - the self-labelled shapes on their own: `UHID` followed by digits, `IP/<year>/<digits>`,
    `MLC/<digits>/<digits>`;
  - labels read through the OCR's usual look-alikes (`UH1D`, `MLC N0`), as `cued_near_values`
    does (ADR-156).
- Rule `doctor_registrations` (own function), placed **after `shaped_values`**, so a
  vehicle registration that the plate rule already took stays a plate (linking and the
  fraud checks match plate tokens): `Reg. No`, `Regn. No`, `Registration No` followed by
  a council-style value (`<2-6 letters>/<digits>`, `<letters> <digits>`, or digits only)
  that is not a plate shape.

The registration number is **in**. It is a public professional id (the medical
council's register is searchable), but on a claim it ties one named patient to one
treating doctor at one hospital on one date: it is health-context data about two people,
the doctor is a data principal under the DPDP Act too, and the doctor's name next to it is
already tokenised by the name rule. Masking it costs nothing the app uses (nothing
extracts or checks a registration); a person who needs it reads the original scan. Out
would leave 13 to 16 values per arm in clear (section 6.5), the largest count of the four.

Cost: four classes and two rules to maintain; values written without a label and not in a
self-labelled shape (a bare `12345678` next to "UHID" on another line) are still left to
the catch-all `long_numbers` (masked as an account) or missed. The gateway's self-check
(`app/privacy/scan.py`) gets the new rules through `find_spans`, so a prompt that still
holds a labelled clear identifier is held instead of sent.

**a2. Shape rules only, no labels.** Catches plan B's `UHID…`, `IP/…`, `MLC/…` shapes,
which are our generator's. Real hospitals use many formats (digits only, hospital
prefixes); without the label it would miss them, or mask every number of that length.
Fits our data better than the world: rejected.

**a3. Mask every number on a medical report.** Simple and fail-closed, but only for
declared or detected reports (no help on the undeclared ones the detector misses), and
it also masks dates and amounts the injury summary needs (final bill total, discharge
date). Rejected as the main fix; it stays an option if a1's recall is poor.

### (b) W318: a fail-closed medical detector at intake

**When it runs.** The text is known only after OCR. OCR runs in `upload()` before the
write transaction, so the detector runs there, on the clear page text in memory, before
anything is tokenised or stored: the document is stored as `medical_report` from the
start and its pages never become chunks. Where a page's OCR is pending (text unknown),
the document is stored as today and the detector runs again in `_refresh_if_unread` when
the text arrives on a resend; a positive then changes the kind to `medical_report` and
drops the document's chunks and facts. Only `kind=document` (scans and PDFs, the only
kind ADR-072 lets one declare); photos and e-mails are out of scope (a new weakness).

**What it looks for** (deterministic, no model, codes only; letters folded for the OCR's
look-alikes):
- one strong signal is enough: a heading or label only hospital paperwork carries —
  discharge summary, medico-legal certificate / MLC No, UHID / MRN, IP No / IPD No,
  in-patient bill, disability certificate (medical board), medical fitness certificate;
- otherwise three different weak signals: hospital, patient, diagnosis, admitted or
  discharged, ward or OPD, a doctor with a registration number, pharmacy or prescription.
  A police FIR that says the injured person was taken to hospital and admitted holds two,
  and stays a police report (W319 stays open for its health text).

**Access and audit.** A detected document is `DocumentKind.MEDICAL_REPORT`, so every
ADR-072 rule applies unchanged: only the injury handler reads the text; the adjuster,
claims manager and investigator get 403 `medical_restricted`, audited; parties get the
same `restricted_document` body; no extraction, coverage citation, chunk, embedding or
search hit; the copilot does not read it. The detection itself is recorded: a nullable
column `documents.kind_source` (`declared` | `detected`, null for every other kind) and an
audit row `document.medical_detected` with a reason code (`strong_signal` |
`weak_signals`), plus `log_event` with the same codes. Never the text or the matched word.
ADR-072's "never downgraded" rule is kept for declared reports, and the duplicate check
(`document_exists_with_other_kind`) compares the effective kind, so the same bytes
uploaded again undeclared are detected again and match.

**False positives** (a motor document that mentions a hospital). Fail closed means we
accept them: the cost is that an adjuster cannot read that document and extraction skips
it until it is corrected. A motor estimate, invoice, licence or policy schedule carries no
strong signal; an FIR carries at most two weak ones. A real FIR that quotes the MLC
number would be classified medical: accepted and recorded. Measured before merging on the
gate set, the demo data and plan B's 880 non-medical documents (plan below).

**How a wrong call is corrected.**
- **b1. The injury handler clears a detected mark (recommended).** Only the injury handler
  can read the text, so only they can judge it. New route `POST /documents/{id}/kind`
  `{"kind": "other", "reason": "not_medical"}`: injury handler only (others 403 `role`,
  audited); only on `kind_source = detected` (a declared report: 409
  `declared_medical_report`, ADR-072 unchanged); idempotent; audited
  `document.medical_cleared`. Afterwards the document is `other`: staff read it and the
  existing extraction re-run picks it up. Its medical tokens stay tokens (over-masking is
  safe). The reverse, marking an undeclared `other` document medical by hand, is the
  same route with `medical_report` (injury handler or claims manager), so a miss is
  corrected too.
- b2. No correction route. A false positive stays restricted for good; the adjuster
  asks the injury desk. Cheapest; a hidden FIR could hold a claim back.
- b3. A claims manager clears it. They cannot read the text (ADR-072), so they would
  decide blind.

**Detector options themselves:**
- **D1. Deterministic signals at intake, as above (recommended).** Explainable, no model,
  runs before anything is stored, measurable offline.
- D2. Ask the LLM to classify. Needs the text tokenised first and a model call at intake;
  the classification would then decide an access rule (LLM output triggering a control),
  and no model run is allowed for plan B.
- D3. Treat every scanned `other` document as medical until a person classifies it.
  Fully fail-closed; makes every estimate and FIR unreadable to the adjuster: the demo,
  the gate set and the recommendation all break.

## Decision

Proposed: **a1** (four classes, registration in) and **b with D1 and b1**. Waiting for
the owner's decision in this session's chat.

## Consequences

- Plan B's identifiers become tokens on every surface, declared or not; the detector moves
  undeclared medical scans under ADR-072. The injury handler sees tokens instead of the
  UHID, IP, MLC and registration numbers; there is no unmask route for medical classes
  (the original scan is the source).
- `documents` gains one nullable column (created by `create_all`; the repo has no
  migration tool, the same as earlier columns).
- The recognisers are written against our generator's layout and real public formats; on
  real hospital paperwork recall is unmeasured (W320 stays).

### Measurement plan (offline, no key, before and after, reported with numbers)

1. Regenerate plan B into the git-ignored `data/near_real_1000` (`uv run python -m
   scripts.datagen.nearreal --profile plan-b`), then run
   `scripts.datagen.nearreal.medical_leak_check` on origin/main and on this branch, both
   arms, writing the after result to a new file (the original `medical_leak.json` stays).
   Report per kind the known values left in `document_pages.text_tokenised`, prompts, the
   injury summary prompt, chunks and embedder input.
2. Detector recall: medical documents classified medical, per subtype and scan level, in
   the undeclared arm.
3. False positives: on plan B's 880 non-medical documents, the gate set's documents and the
   demo data, the number classified medical and the number of new `medical.*` tokens.

### How we check nothing else changed

- `make check` green; `make demo-check` 103/103 (replies are keyed by a hash of the
  tokenised prompt, so a changed prompt breaks replay); offline
  `.venv/bin/python -m harness.eval_gate` with the same numbers as main (0.971 / 0.887 /
  1.000, 0 leaks). Any change is reported with the reason.
- The tokenised text of every gate-set and demo document, before and after, compared
  byte for byte (expected: identical).
