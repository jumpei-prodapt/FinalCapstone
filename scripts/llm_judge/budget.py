"""The hard spending cap of a real run, and what the run really spent.

`CappedTransport` wraps the transport behind the gateway. Before each call it estimates the
call's worst cost (input: the prompt's characters / 3 tokens, more than the ~4 an English
token takes; output: MAX_OUTPUT_TOKENS) and refuses the call when the running estimate plus
that worst case would pass the cap, or when the call count reaches --max-calls. A refused
call raises; the gateway turns it into an llm_unavailable hold, counted as `capped`.
The estimate only ever overstates, so the real spend stays under the cap.

`Usage` adds up the gateway's own `llm.usage` log records (ADR-108: token counts by stage
and model) into the measured cost.
"""

from __future__ import annotations

import logging
import threading
from collections import Counter
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

# ₹ per 1M tokens (input, cached input, output): docs/business-case.md section 4.1, USD
# list prices converted at ₹92.7024 per USD (RBI reference rate of 2026-12-11).
PRICES: dict[str, tuple[Decimal, Decimal, Decimal]] = {
    "gpt-6-luna": (Decimal("9.27"), Decimal("0.93"), Decimal("46.35")),
    "gpt-6.1-terra": (Decimal("92.70"), Decimal("4.63"), Decimal("463.51")),
}
PRICE_SOURCE = "docs/business-case.md 4.1 (OpenAI list prices, ₹92.7024/USD, 2026-12-11)"
CHARS_PER_TOKEN_BOUND = 3
MAX_OUTPUT_TOKENS = 1_500


class CapReached(RuntimeError):
    """The run's call or ₹ cap would be passed. Carries no data."""


def _price(model: str) -> tuple[Decimal, Decimal, Decimal]:
    if model not in PRICES:
        raise CapReached("unpriced_model")  # never spend on a model we cannot price
    return PRICES[model]


def worst_cost(model: str, prompt_chars: int, output_tokens: int) -> Decimal:
    price_in, _, price_out = _price(model)
    tokens_in = Decimal(prompt_chars) / CHARS_PER_TOKEN_BOUND
    return (tokens_in * price_in + Decimal(output_tokens) * price_out) / Decimal(1_000_000)


class CappedTransport:
    def __init__(self, inner: Any, *, max_calls: int, max_inr: Decimal) -> None:
        self._inner = inner
        self.max_calls = max_calls
        self.max_inr = max_inr
        self.calls = 0
        self.capped = 0
        self.estimated_inr = Decimal(0)
        self._lock = threading.Lock()

    def complete(
        self,
        *,
        purpose: str,
        model: str,
        messages: list[dict[str, str]],
        response_format: dict[str, Any] | None,
        images: list[bytes] | None = None,
    ) -> str:
        chars = sum(len(m["content"]) for m in messages) + len(str(response_format or ""))
        with self._lock:
            worst = worst_cost(model, chars, MAX_OUTPUT_TOKENS)
            if self.calls >= self.max_calls or self.estimated_inr + worst > self.max_inr:
                self.capped += 1
                raise CapReached("cap")
            self.calls += 1
            self.estimated_inr += worst
        reply = self._inner.complete(
            purpose=purpose, model=model, messages=messages, response_format=response_format
        )
        with self._lock:  # replace the worst case by the estimate of what came back
            self.estimated_inr += worst_cost(model, 0, len(reply) // 2) - worst_cost(
                model, 0, MAX_OUTPUT_TOKENS
            )
        return str(reply)


class Usage(logging.Handler):
    """Token counts of every `llm.usage` record, by (stage, model). Nothing else is kept."""

    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.by: dict[tuple[str, str], Counter[str]] = {}
        self._lock_counts = threading.Lock()

    def emit(self, record: logging.LogRecord) -> None:
        if record.getMessage() != "llm.usage":
            return
        key = (str(getattr(record, "stage", "")), str(getattr(record, "model", "")))
        with self._lock_counts:
            counts = self.by.setdefault(key, Counter())
            counts["calls"] += 1
            for name in ("tokens_in", "tokens_cached", "tokens_out"):
                value = getattr(record, name, None)
                if isinstance(value, int):
                    counts[name] += value

    def summary(self) -> dict[str, Any]:
        rows: dict[str, Any] = {}
        total = Decimal(0)
        for (stage, model), c in sorted(self.by.items()):
            price_in, price_cached, price_out = PRICES.get(model, (Decimal(0),) * 3)
            cost = (
                Decimal(c["tokens_in"] - c["tokens_cached"]) * price_in
                + Decimal(c["tokens_cached"]) * price_cached
                + Decimal(c["tokens_out"]) * price_out
            ) / Decimal(1_000_000)
            total += cost
            rows[f"{stage}:{model}"] = {
                **{k: c[k] for k in ("calls", "tokens_in", "tokens_cached", "tokens_out")},
                "cost_inr": str(cost.quantize(Decimal("0.0001"), ROUND_HALF_UP)),
            }
        return {
            "by_stage_model": rows,
            "cost_inr": str(total.quantize(Decimal("0.0001"), ROUND_HALF_UP)),
            "prices": PRICE_SOURCE,
        }
