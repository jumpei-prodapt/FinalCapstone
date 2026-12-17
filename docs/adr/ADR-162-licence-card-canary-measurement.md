---
id: ADR-162
title: Measure OCR and recognisers on canary licence cards, with five more canaries per identity class
importance: high
criteria: [spec_change, presented_claim]
decided_by: human
status: accepted
date: 2026-12-17
sources:
  - "command: uv run python -m scripts.datagen.licence_cards.generate --values canary --count 6 --out data/licence_cards/canary"
  - "command: uv run python -m scripts.datagen.licence_cards.measure --cards data/licence_cards/canary"
  - "command: uv run pytest tests/unit/test_licence_cards.py"
revisit_when: Real or partner licence scans become available, or the card layout moves to Sarathi (W306)
reviewed: false
approved_in: owner in chat, 2026-12-17 (session licence-card-canary, PR #111)
---

## Context

The licence-card generator from the owner's synthetic OCR pack (PR #107) printed one
canary per class on every card (W307), so a measurement on it would test one value per
class, and the card dates did not agree with the year inside the licence number. The owner
asked to add canaries, generate cards and measure the app's OCR and recognisers on them.

## Options

1. Add five canaries each to personal.name, personal.phone, personal.address and
   personal.licence (Spec-Change to `eval/canaries.json`), one card per canary set, issue
   dates derived from the licence year; measure 6 cases x 2 sides x 4 renders = 48 images.
   Costs a protected-file change (the leak scanner then knows 20 more values; the first
   canary of each class, which every other consumer uses, is unchanged). Buys six distinct
   values per class and consistent dates.
2. Keep one canary per class and measure 4 renders of one value. No spec change, but the
   number says little (one value per class) and the dates stay inconsistent.
3. Generate non-canary random values (nearreal `values.py`) for the cards. More variety,
   but printed values the leak scanner does not know, against AGENTS.md ("use the canaries
   as the sensitive data").

## Decision

Option 1. Measured on 2026-12-17 (local Tesseract, `evidence/licence-cards/measure.json`):
144 printed sensitive values; read exactly 107/144 (licence numbers 16/48, the "0" of the
RTO code read as "O"); seen including misreads 144/144; left in clear after tokenisation
0/144, with the recognisers alone and with declared values; the licence number tokenised
as a licence 39/48 with the recognisers alone (the rest hidden as another class).
Presented as: synthetic cards, six values per class, not real licences.

## Consequences

- `eval/canaries.json` gains 20 values (Spec-Change). The first canary per class is unchanged.
- Small sample (6 cases): a rate on 24-48 values; no confidence interval is claimed.
- W307 is narrowed: values differ per card, dates agree; layout still not Sarathi (W306).
