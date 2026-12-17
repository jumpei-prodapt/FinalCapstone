---
id: ADR-175
title: The claim screen's Evidence tab takes a PDF or JPG document for the claim and passes it, in memory and under a 10 MB cap, to the API's existing intake as the signed-in user; intake tokenises it and nothing else changes in the API
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: 'Owner in chat in the ui-doc-upload session on 2026-12-18 (~05:20 IST): asked to choose between option 1 (pass-through to the existing intake, in memory, 10 MB, no API change), option 2 (a declared kind, an API change) and option 3 (a script, no screen), answered "案1 既存intakeへ中継 (推奨)"'
date: 2026-12-18
sources:
  - "app/main.py upload_document (POST /intake/documents: INTAKE_ROLES = intake_agent, adjuster, senior_adjuster, claims_manager; the body is read only after the role and the Idempotency-Key are checked, in memory, ADR-037)"
  - "app/intake/readers.py _read (kind=document: a PDF's text layer, or local OCR of a JPEG or PNG; MAX_UPLOAD_BYTES 20 MB)"
  - "app/domain.py INTAKE_KIND_DOCUMENT_KIND (an undeclared document is kind other; ADR-072 lets a sender declare medical_report only)"
  - "app/coverage.py _store and _valid_evidence (a condition is met only on a page of a document attached to the claim; an unclear one lists the evidence kinds the claim has no document of)"
  - "command: .venv/bin/python -c \"import starlette.formparsers as f; print(f.MultiPartParser.spool_max_size)\" (1048576: Starlette writes a form file above 1 MB to a temporary file on disk)"
  - docs/adr/ADR-151 (the web UI is a thin client; the API decides on every request)
  - "command: .venv/bin/python -m pytest -q tests/integration/test_web_document_upload.py (stand-in model: no canary in the screen, logs, audit rows or prompts; refused role; held re-run; coverage met over the new page)"
  - "Browser walk on an isolated demo (DEMO_DIR=data/upload-walk, no key), 2026-12-18: adjuster_a added a licence PDF to CL-30418, saw its text with name and licence number as tokens; extraction and coverage held llm_unavailable; investigator refused role (HTTP 403); a LeakScanner pass over 7 rendered pages, the server log and 99 audit rows found no canary"
revisit_when: Uploads come from outside the demo (a real claimant portal or e-mail ingestion), a document kind must be declared by the uploader, or the web UI is served by more than one process
reviewed: true
---

## Context

The owner wants a scene on presentation day (2026-12-18): a claim waits with coverage
unclear and a missing document (for example `driving_licence`); the adjuster adds the
document from the claim screen; it is masked on the spot; extraction and coverage run
again and the claim goes on to a payout through the normal approvals. Until now documents
reach a claim only through the API (`POST /intake/documents`) from the seed or a script.
A new screen that takes files is a new input path for sensitive data (red line 1), so the
decision is high.

## Options

1. **Upload on the Evidence tab, passed through to the existing intake (recommended).**
   A file field and a button (PDF or JPG). The web process checks the CSRF token, the claim
   id and the declared length (at most 10 MB, refused before reading), reads the file in
   memory only (the form parser's spool limit is raised to the cap, so a file never rolls
   to a temporary file on disk) and posts it to `POST /intake/documents` with
   `kind=document`, the claim id and a fresh idempotency key, under the signed-in user's
   token. The API decides who may upload (a role outside intake's gets `role`), tokenises
   the text, keeps the original encrypted and audits the upload. The tab is drawn again
   with the API's answer; the new document's text is read through the existing
   `GET /documents/{id}`, which shows tokens only. No API change. Costs: a JPG goes in as a
   scanned page (local OCR), not as a damage photo; the document is stored as kind `other`
   (listed as `document`), so only the model's reading of the page can meet a condition.
2. **Upload with a declared kind** (`driving_licence`, `policy_schedule`). The missing-kind
   list would clear at once, but it needs an API change that widens ADR-072 on the day of
   the presentation, and the adjuster's label would count as evidence without anyone
   reading the page.
3. **No screen; upload from a script during the demo.** Nothing new to secure, but it does
   not show what the owner wants (a person adding a document and seeing it masked).
4. **The web process masks the file itself before sending it.** Breaks ADR-151 (the web UI
   decides nothing) and duplicates the recognisers outside the tested intake.

## Decision

Option 1: the screen is a thin pass-through to the intake that already tokenises every
upload and is already covered by the leak tests, so the new path adds a form, not a second
place where sensitive text is handled.

## Consequences

- Red line 1: the clear file exists only in the web process's memory for one request and
  in the API's encrypted vault; the web layer logs nothing about it and shows only the
  API's code on a refusal. The browser's file name is not passed on (it can hold a
  person's name): the API gets `added-document.pdf` or `.jpg`, chosen by the file's first
  bytes. The screen says that the original is kept encrypted and only an
  entitled role can reveal it, audited.
- Red lines 2 and 3 are untouched: the upload only adds evidence; the re-runs and the
  recommendation are the existing API calls, and a payout still needs its approvals.
- Without a model key (demo pattern B) the re-run of extraction and coverage is held
  `llm_unavailable`: an uploaded document has no recorded reply (ADR-172), so the hold is
  the fail-closed design, not an error.
- Left open: no virus scan or content-type sniffing beyond intake's checks (W390); the kind
  stays `other` until a later classification step (W391); the web cap is lower than the
  API's (10 MB against 20 MB) on purpose.
