---
id: ADR-174
title: Give masked photos a viewer and order the monitoring report by action
importance: low
criteria: []
decided_by: ai
status: accepted
date: 2026-12-17
sources:
  - ADR-151 (thin Web client and HTMX)
  - ADR-146 (damage and estimate evidence)
  - docs/ai-monitoring-alerts.md (owners and response guidance)
  - "command: uv run --frozen pytest tests/integration/test_web_evidence_ops.py tests/integration/test_web_replaces_workbench.py"
  - "command: uv run --frozen --group browser pytest web/browser_tests/test_evidence_ops.py"
revisit_when: The API offers a read of a prior damage run or the monitoring runbook changes.
reviewed: false
---

## Context

A single list offered text actions on photos. The masked previews were below the coverage
forms. Operations staff saw threshold codes before the step that was held. A small
sample can leave a check unrated even when a real hold needs attention.

## Options

1. Rename the actions in the existing list and add a glossary above the metrics.
   This keeps the templates small but leaves both tasks spread across long tables.
2. Split Evidence into two views and group the API's existing monitoring report by
   response priority. This adds a viewer and presentation labels to maintain.

## Decision

Use option 2. Keep document text, summaries and coverage together. Offer a separate
photo view with a masked preview, enlargement and estimate lines. Use native controls
and the existing HTMX client. To move through the enlarged images, the Web client
rereads the claim's visible document list. An explicit request runs analysis. Pair each
finding with its document id. Link a matching estimate line to the photos where the
API reported the same part. Keep access to originals in the existing audited action.

Show red checks first and amber checks next, with their values, thresholds and the
first action from the runbook. Keep insufficient samples and missing data distinct.
Show held steps and model calls separately even when no check has crossed a threshold.

## Consequences

The Web layer adds a read for the enlarged view. It stores no damage result or photo.
The detailed comparison lasts for the current Evidence view (W362). The API still
decides access, masking, payment approvals and alert levels. Response guidance on
the screen must follow the runbook. The screen sends no notification.
