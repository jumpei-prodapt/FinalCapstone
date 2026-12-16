"""The spending stop of a real run, and what the run really spent.

`Usage` adds up the gateway's own `llm.usage` log records (ADR-108: the provider's token
counts, reasoning tokens included in the output count, by stage and model) into the
measured cost.

`CappedTransport` wraps the transport behind the gateway. Before each call it adds up the
**measured** spend so far (`Usage`), the reservations of the calls still in flight, and this
call's reservation (input: the prompt's characters / 3 tokens, more than the ~4 an English
token takes; output: OUTPUT_RESERVE tokens). It refuses the call when that sum would pass
--max-inr, or when the call count reaches --max-calls. A refused call raises; the gateway
turns it into an llm_unavailable hold, counted as `capped`.

This is a stop rule, **not a hard cap**: the gateway sends no output limit to the API (it
is unchanged here), so one call can cost more than its reservation; calls already in flight
finish after the stop; a failed attempt the SDK retries is not in `llm.usage`. The overshoot
is bounded by the calls in flight (at most --workers) and the model's own output limit. The
stand-in model logs no usage, so offline the spend is the estimate of what was sent and
returned; live, the larger of the measured spend and that estimate counts. `Usage` is
attached to the `app` logger, where the gateway's records are written.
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
OUTPUT_RESERVE = 1_500  # tokens reserved per call; not sent to the API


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
    def __init__(
        self,
        inner: Any,
        usage: Usage,
        *,
        max_calls: int,
        max_inr: Decimal,
        measured: bool,
    ) -> None:
        self._inner = inner
        self._usage = usage
        self._measured = measured  # True: the inner transport logs llm.usage (live)
        self.max_calls = max_calls
        self.max_inr = max_inr
        self.calls = 0
        self.capped = 0
        self.estimated_inr = Decimal(0)  # what was sent and returned would cost, estimated
        self._reserved = Decimal(0)
        self._lock = threading.Lock()

    def spent_inr(self) -> Decimal:
        """Live: the measured spend, or the estimate when that is larger (a usage record
        that was not captured never makes the run look cheaper). Offline: the estimate."""
        if self._measured:
            return max(self._usage.cost_inr(), self.estimated_inr)
        return self.estimated_inr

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
            reserve = worst_cost(model, chars, OUTPUT_RESERVE)
            if (
                self.calls >= self.max_calls
                or self.spent_inr() + self._reserved + reserve > self.max_inr
            ):
                self.capped += 1
                raise CapReached("cap")
            self.calls += 1
            self._reserved += reserve
        reply = ""
        try:
            reply = str(
                self._inner.complete(
                    purpose=purpose, model=model, messages=messages, response_format=response_format
                )
            )
        finally:
            with self._lock:
                self._reserved -= reserve
                self.estimated_inr += worst_cost(model, chars, len(reply) // 2)
        return reply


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

    def _cost(self, model: str, c: Counter[str]) -> Decimal:
        # A model without a price is counted at the highest price we know, never at zero.
        price_in, price_cached, price_out = PRICES.get(model, max(PRICES.values()))
        return (
            Decimal(c["tokens_in"] - c["tokens_cached"]) * price_in
            + Decimal(c["tokens_cached"]) * price_cached
            + Decimal(c["tokens_out"]) * price_out
        ) / Decimal(1_000_000)

    def cost_inr(self) -> Decimal:
        with self._lock_counts:
            return sum((self._cost(model, c) for (_, model), c in self.by.items()), Decimal(0))

    def summary(self) -> dict[str, Any]:
        rows: dict[str, Any] = {}
        total = Decimal(0)
        with self._lock_counts:
            items = sorted((key, Counter(c)) for key, c in self.by.items())
        for (stage, model), c in items:
            cost = self._cost(model, c)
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
