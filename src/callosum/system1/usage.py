"""Separate logical decisions from the requests and tokens spent obtaining them."""

from __future__ import annotations

import math
import os
from dataclasses import dataclass

# The console reports tokens and no price. A reported charge takes priority.
PRICE_PER_M_INPUT = float(os.environ.get("CALLOSUM_S1_PRICE") or 0.06)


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

    def sent(self, questions: int) -> None:
        self.requests += 1
        self.questions += questions

    def add(self, tokens_in: int, tokens_out: int, cost: float) -> None:
        if tokens_in < 0 or tokens_out < 0 or not math.isfinite(cost) or cost < 0:
            self.unreported += 1
            return
        self.input_tokens += tokens_in
        self.output_tokens += tokens_out
        self.cost_usd += cost or tokens_in * PRICE_PER_M_INPUT / 1e6
