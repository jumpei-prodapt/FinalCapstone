---
id: ADR-NNN
title: One line that states the decision
importance: low        # high if any criterion in harness/adr.py applies, or if unsure
criteria: []           # red_line_loosened, external_commitment, hard_to_reverse,
                       # spec_change, presented_claim, narrows_high_decision
decided_by: ai         # human for every accepted high decision
status: proposed       # proposed | accepted | superseded
date: 2026-12-12
sources:
  - https://example.org/page (checked 2026-12-12)
  - "command: the command that shows the fact, re-runnable by anyone"
revisit_when: The event that should reopen this decision
reviewed: false        # agent decisions only: true once a human has skimmed it
# approved_in: where the human approved it (accepted high decisions)
# superseded_by: ADR-NNN
---

## Context

What forces a decision, in two or three sentences.

## Options

At least two, each with what it costs and what it buys.

## Decision

What we do, and the one reason that decided it.

## Consequences

What gets easier, what gets harder, what is left open.
