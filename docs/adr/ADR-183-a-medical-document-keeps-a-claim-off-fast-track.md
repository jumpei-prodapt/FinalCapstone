---
id: ADR-183
title: A claim with a medical report attached, declared or detected, is not fast-tracked; standard_review with its own reason code medical_document_attached, so planting hospital words in a document gains nothing (recommendation-v6)
importance: high
criteria: [red_line_control, spec_change, presented_claim]
decided_by: human
status: accepted
approved_in: 'Owner in chat in the medical-identifiers session on 2026-12-20, after the revised proposal and the independent advisor review relayed by the PM (advice, not approval): "案Bで承認" (option B, with the one protected file tests/support/recommendation.py: rules version v6 and the new reason code)'
date: 2026-12-20
sources:
  - "app/recommendation.py evaluate and _unread_documents (main baeabd6): a document blocks fast_track only when its OCR is not done or its text was withheld (ADR-154, ADR-167); MEDICAL_DOCUMENT only makes coverage and fraud stale (STALE_BY)"
  - "app/intake/medical.py looks_medical (ADR-181): one strong cue, or three weak cue groups, makes an undeclared scan or PDF a medical report"
  - "command: .venv/bin/python -c \"from app.intake.medical import looks_medical; print(looks_medical(['FIRST INFORMATION REPORT\\nDischarge summary\\nThe driver fled the scene.']))\" (strong_signal: one planted line hides an FIR from the adjuster)"
  - "command: .venv/bin/python -c \"from app.intake.medical import looks_medical; print(looks_medical(['Repair estimate\\nGarage address: Ward No. 12, Dr. Ambedkar Road, near City Hospital']))\" (weak_signals: a benign false positive)"
  - "app/main.py INTAKE_ROLES and _declared_kind: only intake agent, adjuster, senior adjuster and claims manager upload, and any of them may declare medical_report"
  - "command: make demo-check with a prototype of option B on main baeabd6 (PASS 103/103; the prototype was reverted); the same prototype ran tests/integration/test_demo_keyless_replay.py, test_demo_outcomes.py, test_demo_walk.py, test_demo_seed_guards.py, test_medical_detection.py and tests/acceptance/test_document_summary.py green, and failed only test_medical_report_staleness on the protected helper's list of reason codes (expected: the code is new)"
  - "command: grep -c medical eval/cases.json (0: the eval set has no medical document; the eval gate computes no recommendation)"
  - docs/adr/ADR-154-fast-track-guards-unread-documents-and-claimant-identity.md
  - docs/adr/ADR-167-withheld-document-text-counts-as-unread.md
  - docs/adr/ADR-181-hospital-identifiers-and-undeclared-medical-documents.md
  - docs/adr/ADR-072-medical-documents-restricted.md
revisit_when: A route lets the injury handler confirm or clear a detection (W391), or the investigator gets access to medical reports, or the business wants injury claims fast-tracked
reviewed: false
---

## Context

ADR-181 stores an undeclared scan or PDF that reads as hospital paperwork as a
`medical_report`. ADR-072 then lets only the injury handler read it: the adjuster, the
claims manager and the investigator get 403. The security verification after #159 showed
the other side of that.

- **Planted words.** A police report (FIR), a garage estimate or a claim form with one
  planted line, such as "Discharge summary" or "UHID:", is stored as a medical report.
  Nobody who settles the claim can read it any more.
- **It still counts as read.** The recommendation blocks fast_track for a document only when
  its pages were not all read (ADR-154) or its text was withheld (ADR-167). A medical report
  only makes coverage and fraud stale; once they are run again the claim can reach
  `fast_track`. With a real model, hiding an adverse FIR this way could help a claim to
  fast_track.
- **Insiders can declare.** Any intake role (intake agent, adjuster, senior adjuster, claims
  manager) may declare an upload `medical_report`, with the same effect.
- **Benign false positive.** "Ward No. 12, Dr. Ambedkar Road, near City Hospital" in an
  estimate's address hits three weak cue groups, so the estimate becomes medical.

fast_track means an adjuster may settle the claim alone (ADR-060). A claim that holds a
document the adjuster may not read is not "all checks clear" from the adjuster's seat.

## Options

- **A. Block only detected documents.** Find them on read from the `document.medical_detected`
  audit row, with no schema change, as ADR-167 did.
  - Buys: the external route (planted words) gains nothing. Injury claims with a report an
    insider declared can still be fast-tracked.
  - Costs: an insider who declares an adverse FIR medical still hides it from the adjuster
    and keeps fast_track open. The rule depends on an audit row rather than on what the
    document is.
- **B. Block any medical report, declared or detected.** A claim with an attached
  `medical_report` is standard_review with `medical_document_attached`.
  - The evidence cites each document, `kind: medical_report`, and for a detected one the
    detection code from its audit row (`strong_signal`, `weak_signals`). The reviewer can
    then see that the machine made the call. Codes only, no text.
  - Buys: both routes close. The rule matches what fast_track means: the person who settles
    alone can read every document. It is a plain query on `Document.kind`.
  - Costs: every claim with an injury report goes to a person. In motor claims an injury
    usually means bodily injury and often a third party, which already needs a person. The
    adjuster cannot read the report either way.
- **C. Count a detected document as unread** (reuse `document_unread`).
  - Buys: no new reason code, so the protected list of codes does not change; only the
    rules version does.
  - Costs: wrong meaning. The text was read and is kept; the reviewer sees "Some document
    text could not be read" and looks for an OCR failure that is not there. It also leaves
    the declared route open, as in A.

## Decision

**B.** A claim with an attached `medical_report`, declared or detected, is standard_review
with the reason `medical_document_attached` (stage `documents`). It is never
refer_to_investigation by this rule, and never a rejection. One reason decided it: it closes
both routes, and it matches the meaning of fast_track, which is that the adjuster may
settle alone and so must be able to read every document.

- **Evidence.** Each item is `{"type": "document", "id": <document_id>, "kind":
  "medical_report"}`; for a detected document it adds `"detected": <code>` from the latest
  `document.medical_detected` row. Ids and codes only.
- **Detected on refresh.** A document detected only when it was sent again keeps the kind
  `document` (ADR-181 D1), and its page that arrived later stays unread. ADR-154 already
  keeps that claim off fast_track with `document_unread`, so B adds nothing for it.
- **Where it is decided.** A query inside `evaluate`, made each time the recommendation is
  computed, as `_unread_documents` does: `Document.kind == medical_report`,
  `link == ATTACHED`, the claim's id. It is not a flag set at upload.
- **Rules version.** `RULES_VERSION` goes from `recommendation-v5` to `recommendation-v6`, as
  ADR-154 asks for each rule change.
- **Display.** `web/display.py` gets the label "A medical document is attached; the injury
  handler reviews it before settlement."
- **Advisory only.** The recommendation is advice and routing; B changes neither who may
  approve a payout nor the limits (red line 3 is unchanged).
- **Tests the pull request adds** (`tests/integration/`). On an otherwise clear claim:
  - a declared report, a detected report with a strong cue and a detected report with weak
    cues each give standard_review with `medical_document_attached`, and still do after
    every stage is run again;
  - the same claim without the document gives fast_track;
  - a medical report plus an open fraud signal still gives refer_to_investigation;
  - the evidence holds ids and codes only, and a canary planted in the document is absent
    from the body, the audit rows and the logs;
  - an unattached medical document affects no claim;
  - the case detected on a resend stays `document_unread`;
  - the planted-cue FIR, estimate and claim form keep the claim off fast_track, the claim is
    never rejected, and a payout still needs approval.
- **No change** to payments, approvals, the fraud rules, ADR-072's access rules or the
  detector's cues (W402 is recorded, not tuned here).

### Protected files this needs (approval by name)

| File | Change |
|---|---|
| `tests/support/recommendation.py` | line 190 `recommendation-v5` → `recommendation-v6`; `REASON_STAGE` gains `"medical_document_attached": "documents"` |

**No change** to `harness/required.yaml`. ADR-167 added no requirement id for its fast-track
guard either. The rule is recorded as business rule **R9** in `docs/business-rules.md`, with
its tests under `tests/integration/`, as ADR-167 did for R7.

That file is not only PDF requirements: lines 31-32 hold ADR-154's guards. What it now leaves
out is that `RECOMMEND-FAST-TRACK-ONLY-ALL-CLEAR` (line 29), the definition of "all clear",
does not mention the medical rule. The pull request says so. The alternative, a requirement id `RECOMMEND-MEDICAL-DOCUMENT-NOT-FAST-TRACK`, would
also need a new acceptance test, which means two more protected files (`harness/required.yaml`
and a file under `tests/acceptance/`). Not recommended.

Files that change but are not protected:

- `app/recommendation.py`
- `web/display.py`
- `tests/integration/test_demo_outcomes.py` (line 147, the pinned version)
- `docs/business-rules.md` (R9)
- `docs/demo-script.md` (line 84, the version)
- the evidence, weaknesses and release notes

### Also in this pull request, inside ADR-181's approved scope (no new decision)

The registration recogniser treats "Reg. No." followed by 2 to 6 letters, "/" and 4 to 7
digits as a doctor's registration even with no doctor nearby. On plan B's L2 scans the OCR
drops the "Dr." line entirely, and widening the window to 3, 4 or 6 lines catches nothing.
Measured before this ADR on main after #159:

- it catches exactly the 3 registrations still in clear;
- it changes 0 spans on the gate set (165 texts), the demo (143 texts) and plan B's other
  texts.

It goes in its own commit and is re-measured in this pull request.

## Consequences

- **What it closes.** Planting hospital words, or declaring a document medical, no longer
  helps a claim to fast_track: the claim goes to a person. A false positive such as W402
  costs review time only, never a payout or a rejection. Payouts still need the same
  approvals (red line 3).
- **Demo.** Measured with a prototype of B; the pull request measures again on its own code.
  With the prototype, `make demo-check` stays 103/103, and no demo claim's
  outcome value changes:
  - the only demo claim with a medical report, CL-29915, is already standard_review for
    `document_unread`; it gains a second reason;
  - the fast-track claim CL-60101 has no medical document;
  - the demo fixtures give no detection (ADR-181: 0 false positives on 143 texts).
- **Eval set.** It has no medical document, and the eval gate computes no recommendation,
  so its numbers cannot move.
- **What it leaves open.**
  - The document stays hidden from the investigator (ADR-072). A planted FIR that is
    adverse is now seen by a person only through the injury handler (W401, partly resolved).
    A mitigation for later: the reviewer asks the injury handler to confirm or clear the
    detection, which is the correction route W391 already lacks.
  - The detector's weak cues are not tuned (W402).
  - **A stale fast_track can still be shown.** `latest()` returns the stored body with no
    freshness check (`app/recommendation.py` `latest`), and the fast-track list in
    `web/other_screens.py` is built from stored bodies. A fast_track stored before a medical
    report arrived is shown until someone computes the recommendation again. Recorded as an
    open weakness (W403+).
  - **Unmeasured cost.** Every injury claim now goes to review. How many claims that is was
    not measured; "usually a third party" above is an assertion, not a measurement.
- **Rejected options' risk.** With A, an insider's declaration remains a route. With C,
  reviewers chase a non-existent OCR failure.
