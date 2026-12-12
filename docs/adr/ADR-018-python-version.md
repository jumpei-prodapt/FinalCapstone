---
id: ADR-018
title: Python 3.13 for the application
importance: high
criteria: [spec_change]
decided_by: human
status: accepted
date: 2026-12-12
approved_in: Owner in chat on 2026-12-12; applied in commit ee4b504
sources:
  - https://endoflife.date/python (checked 2026-12-12)
  - https://pypi.org/pypi/paddlepaddle/json (3.3.1 wheels cp39 to cp313, checked 2026-12-12)
  - https://pypi.org/pypi/egoblur/json (requires-python <3.13,>=3.10, checked 2026-12-12)
  - "command: uv pip compile - --only-binary :all: --python-version 3.13 --python-platform x86_64-manylinux_2_28"
revisit_when: paddlepaddle ships cp314 wheels, or OCR moves to a managed service
---

## Context

Python 3.12 is security-only and reaches end of life in 2028-10. The version is cheapest
to change now.

## Options

- 3.13: supported to 2029-10; every planned library, PaddleOCR included, has wheels.
- 3.14: supported to 2030-10; PaddleOCR (the fallback OCR engine) has no 3.14 build.
- 3.15: some planned libraries do not resolve on macOS yet.

## Decision

Python 3.13. Before the switch, `make check` passed unchanged on 3.13 and 3.14, and all
planned libraries ship wheels for 3.13 on Linux x86_64 and macOS arm64.

## Consequences

EgoBlur requires Python below 3.13, so it can only run in a separate worker.
