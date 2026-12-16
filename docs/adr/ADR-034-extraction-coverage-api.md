---
id: ADR-034
title: Extraction and coverage run on request through the API; the system fixes the conditions and the clause each one cites, and the model only judges and points to evidence
importance: high
criteria: [spec_change, red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat in the spec-llm-coverage session on 2026-12-12 (option 1, the system fixes the conditions; as recommended)
date: 2026-12-12
sources:
  - The assignment PDF, Coverage Results (claim_id, policy_clause, condition, result met | not_met | unclear, evidence_ref) and Requirement 2 (low-confidence fields to a human); kept locally, read 2026-12-12
  - PLAN.md 2.2 (LLM for extraction and coverage reasoning), 2.5 (two citations; unclear plus missing documents; versions per result), 8 (Q1)
  - tests/fixtures/synthetic/policy/motor_package_2026_1.json and labels/gt_coverage.json (condition codes accidental_external_damage, within_policy_period, valid_driving_licence)
  - app/models.py (ExtractedFact, CoverageAssessment, CoverageResult, CoverageMissingDocument) and docs/adr/ADR-023, ADR-025
  - docs/adr/ADR-003-llm-gateway-boundary.md (fail-closed reason codes, the fake transport)
revisit_when: Extraction or coverage moves to the job queue, a second product or incident type gets a condition catalogue, or the copilot needs its own search API
---

## Context

The M1 acceptance tests for EXTRACTION-LOW-CONFIDENCE-TO-HUMAN, COVERAGE-CITATIONS,
COVERAGE-UNCLEAR-WITHOUT-EVIDENCE, NO-REJECT-GENERATED-TEXT, the LLM leak tests and
NEG-PROMPT-INJECTION drive extraction and coverage through the API before either exists.
The routes, the shapes and what the model is asked to return have to be fixed now, and so
does who decides which conditions are checked: if the model chooses them, "unclear plus
the missing documents" cannot be computed and a citation can point at a clause that does
not exist.

## Options

1. **The system fixes the conditions (recommended).** A catalogue per incident type lists
   each condition, the clause it cites and the document kinds that can evidence it. The
   model judges each condition and points to evidence; the system checks the evidence and
   cites the clause itself. Citations of clauses are right by construction, and missing
   documents follow from the catalogue. Costs: a catalogue to keep per incident type.
2. The model names the conditions and clauses; the system only checks that the clause
   exists in the wording version. Flexible, but missing documents and the eval's condition
   codes depend on the model's wording.

Running: on request through the API (recommended for M1: deterministic tests, an adjuster
can re-run) or only from the job queue after intake (needs the queue first). The queue can
call the same service later.

## Decision

Option 1, on request. The contract the tests use:

- `POST /policy-wordings` (claims manager): the body is a wording in the format of
  `tests/fixtures/synthetic/policy/motor_package_2026_1.json`. 201
  `{wording_id, product_code, version}`. The insurer's text, not personal data.
- `POST /claims/{claim_id}/extraction` (adjuster, senior adjuster, claims manager): one
  model call (`purpose: extraction`) per document of the claim that has text, its pages
  labelled. The model returns
  `{"facts": [{"field", "value", "confidence", "page"}]}`. 200
  `{claim_id, status: "completed", reason: null, facts: [Fact]}`, or 202
  `{claim_id, status: "held", reason: <ADR-003 code>, facts: []}` with nothing stored
  from the held call.
- `GET /claims/{claim_id}/facts`: `[Fact]`, where Fact is `{fact_id, field, value,
  confidence, needs_review, review_status, document_id, page}` and `value` is tokenised.
  A fact below the review threshold (set by the implementation between 0.6 and 0.9) has
  `needs_review: true, review_status: "pending"`; others `false, "not_required"`. A fact
  whose confidence is missing or not a number from 0 to 1 is never accepted without
  review (it goes to review or is dropped). A page with low OCR confidence sends its facts
  to review whatever the model says.
- `POST /claims/{claim_id}/coverage` (same roles): picks the wording in force on the
  incident date (ADR-025), sends one model call (`purpose: coverage`) with the catalogue's
  conditions for the claim's incident type, the facts and the documents' tokenised text,
  and asks for `{"conditions": [{"condition_code", "result", "evidence":
  {"document_id", "page"} | null, "rationale"}]}`. 200 `{assessment_id, claim_id,
  status: "completed", reason: null, wording: {product_code, version}, results: [Result]}`
  or 202 held with `results: []` and nothing stored.
- `GET /claims/{claim_id}/coverage`: the latest completed assessment in the same shape,
  or 404 `{"detail": "coverage_not_found"}`.
- Result: `{condition_code, condition, result, policy_citation: {clause_code,
  wording_version, page_start, page_end}, evidence: {document_id, page} | null,
  missing_documents: [DocumentKind], rationale: str | null}`.
- Catalogue for `collision` (M1; codes as in labels/gt_coverage.json):
  `accidental_external_damage` cites OD-2.1, `within_policy_period` cites DF-2,
  `valid_driving_licence` cites EX-3 (evidenced by a `driving_licence` document).
- Checks after the model, in the system:
  - evidence must be an existing page of a document of this claim, otherwise it is
    dropped;
  - `met` or `not_met` without valid evidence becomes `unclear` (the database also refuses
    it, ADR-023);
  - a catalogue condition the model left out is `unclear`; a condition code not in the
    catalogue is dropped;
  - an `unclear` result lists the catalogue's evidence kinds that the claim lacks;
  - `rationale` passes the gateway's response check, and a rationale that says the claim is
    rejected, denied, declined or repudiated is not passed on (it becomes null; the result
    stays). `not_met` is a finding on one condition, never a claim decision. In M1 neither
    run changes the claim status; a person, or the later recommendation step, moves it.
- `POST /claims/{claim_id}/search` (same roles) `{"query": str}`: the query is tokenised,
  then embedded through the gateway. 200 `{results: [{document_id, page, text}]}`, text
  tokenised. By the end of a completed extraction run at the latest, every text page of the
  claim's documents is chunked, embedded through the gateway and stored (ADR-004).
- No `Idempotency-Key` on these routes: re-running creates a new run and changes no money.
- Nothing the model returns can create, approve or execute a payment or change a payee
  (ADR-007); extra keys in its output are ignored.

## Consequences

- Policy citations cannot be invented; evidence citations are checked against the claim's
  own pages; the eval can compare condition codes with the labels directly.
- The catalogue covers collision only in M1; other incident types get every condition
  unclear until their catalogue exists (docs/weaknesses.md).
- Synchronous runs keep the tests simple; at catastrophe volume they move to the job queue
  with the same service.
- Document classification (which upload is a driving licence) is not specified here; until
  it exists, every claim lacks a `driving_licence` document and that condition stays
  unclear, which is the right answer for CL-30418 (labels/gt_coverage.json).
- Amended by ADR-104 (owner, 2026-12-14): a catalogue per peril, not collision only, and
  the wording taken from the claim's policy schedule record.
