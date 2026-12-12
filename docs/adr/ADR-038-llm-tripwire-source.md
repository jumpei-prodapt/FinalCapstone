---
id: ADR-038
title: The gateway's canary tripwire reads LLM_TRIPWIRE_FILE, else the repository's test canaries, else is off and says so; a named file that cannot be used stops the start
importance: high
criteria: [red_line_control]
decided_by: human
status: accepted
approved_in: Owner in chat in the I3 llm-gateway session on 2026-12-12 ("環境変数 + リポジトリ", as recommended)
date: 2026-12-12
sources:
  - docs/adr/ADR-003-llm-gateway-boundary.md (checks are the recognisers and the canary tripwire)
  - tests/leakage/test_undeclared_free_text.py::test_the_app_holds_no_canary_value (only app/llm/ may read the canaries)
  - "command: uv run pytest tests/unit/test_llm_gateway.py -k 'tripwire or recognisers_hold' (configured file used; unusable file refused; off is logged; without the tripwire the recognisers hold 16 of the 17 canaries in the probe sentence, the cue-less engine number is the one left)"
revisit_when: A production deployment is planned (decide who plants and rotates the honeytokens), or the recognisers catch cue-less engine numbers so the tripwire stops being the only line for one class
---

## Context

ADR-003 puts a canary tripwire behind the recognisers but left open where its values come
from. The repository's canaries (`eval/canaries.json`) are test data: they are not shipped
with the product and must not be read anywhere else in `app/`. Measured on the gateway's
own probe sentence ("Note on file: <value>."), the recognisers alone hold 16 of the 17
canary values; the engine number without the word "engine" passes them and only the
tripwire stops it (W24).

## Options

1. **A file named by `LLM_TRIPWIRE_FILE`, else the repository's canaries, else off with a
   log event (recommended).** Production plants its own honeytokens in a file of the same
   format; development, tests and the evaluation use the test canaries without setup. A
   named file that is missing, unreadable or empty stops the app, so a typo cannot switch
   the tripwire off silently.
2. Option 1, but refuse to start without any tripwire file. Strictest; every deployment
   must provide honeytokens before it can run.
3. Only the repository's canaries. Simple, but production has no tripwire at all.

## Decision

Option 1, as the owner approved. `app/llm/tripwire.py` holds it; matches report the data
class only. Matching folds case and width, ignores separators, and matches phone and
account numbers by their digits, like the leak scanner.

## Consequences

- Tests exercise the tripwire with the same values the leak scanner uses, so the gateway's
  refusal tests prove the tripwire and the recognisers together; the unit tests also run
  the recognisers alone so the gap (cue-less engine numbers) stays visible.
- A deployment without a tripwire file runs with the tripwire off; the `llm.tripwire_off`
  event is the only signal. Who plants and rotates production honeytokens is open.
- The tripwire is not recall: a real value that is not planted passes it.
