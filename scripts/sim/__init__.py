"""Failure simulations for M3 (PLAN.md 5, Day 3): LLM outage, OCR outage, intake surge.

Run all three: `make sim` (or `uv run python -m scripts.sim all`); one: `uv run python -m
scripts.sim llm|ocr|surge`. Results: evidence/failure-sims.md. No simulation reaches a real
model: the LLM transport is a stand-in that fails, or the real OpenAI client pointed at a
local stub server.
"""
