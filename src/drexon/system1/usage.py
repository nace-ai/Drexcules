"""Separate logical decisions from the requests and tokens spent obtaining them."""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass

# https://console.nace.ai/docs/drex/reference/pricing, checked 14 Dec 2026.
# The console bills input only. Never apply this estimate to other providers.
DREX_USD_PER_MILLION = 0.04


@dataclass
class System1Usage:
    asks: int = 0
    failed: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_ms: float = 0.0
    cost_usd: float = 0.0
    requests: int = 0
    questions: int = 0
    rate_limited: int = 0
    unreported: int = 0

    def __post_init__(self) -> None:
        # Transient hook, deliberately outside the dataclass fields saved to the journal.
        self.before_request: Callable[[], None] | None = None

    def sent(self, questions: int) -> None:
        if self.before_request is not None:
            self.before_request()
        self.requests += 1
        self.questions += questions

    def add(self, tokens_in: int, tokens_out: int, cost: float, *, rate: float | None = None) -> None:
        if tokens_in < 0 or tokens_out < 0 or not math.isfinite(cost) or cost < 0:
            self.unreported += 1
            return
        self.input_tokens += tokens_in
        self.output_tokens += tokens_out
        if not cost and tokens_in:
            if rate is None:
                self.unreported += 1
                return
            cost = tokens_in / 1e6 * rate
        self.cost_usd += cost
