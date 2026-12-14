"""The catastrophe-surge load test (PDF non-functional requirements, PLAN.md section 9).

    uv run python -m loadtest.run            rehearsal: a latency-only fake model
    uv run python -m loadtest.run --real     the measurement, against the OpenAI API

`evidence/load-test.md` is the report it writes; the runbook at its top says how to run it.
"""
