"""System 1 as the runtime uses it: one ask, timed and counted. An ask that fails returns no answers, and the
decision falls back to what a plain agent loop would do; Callosum degrades, it does not stop."""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Mapping
from dataclasses import dataclass, field

from pydantic import SecretStr, TypeAdapter

from callosum.system1.protocol import Answer, DecisionBackend, DecisionsApiBackend, Question

CONSOLE_URL = "https://console.nace.ai/v1"
# The console reports tokens and no cost. OpenRouter's Decisions API billed nace-ai/drex-max $0.001982 for 33,039
# input tokens on 15 Nov 2026 ($0.06 a million): an ask without a reported cost is counted at that price.
PRICE_PER_M_INPUT = float(os.environ.get("CALLOSUM_S1_PRICE") or 0.06)  # dollars a million input tokens
DEFAULT_MODEL = "drex-latest"
_answer = TypeAdapter(Answer)


@dataclass
class System1Usage:
    asks: int = 0
    failed: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_ms: float = 0.0
    cost_usd: float = 0.0


@dataclass
class Asked:
    answers: dict[str, Answer]
    latency_ms: float
    error: str | None = None


@dataclass
class System1:
    """Asks are hedged: when an answer is slow (the console usually takes 0.3-0.5 s), a second identical request goes
    out and the first answer wins, so one slow request does not hold the loop. A failed request is retried at once."""

    backend: DecisionBackend
    timeout_s: float = 6.0
    attempts: int = 3
    hedge_s: float = 1.2
    usage: System1Usage = field(default_factory=System1Usage)

    @property
    def name(self) -> str:
        return self.backend.name.split(":", 1)[-1]

    async def ask(self, state: str, questions: dict[str, Question]) -> Asked:
        started = time.monotonic()
        deadline = started + self.timeout_s
        running = {asyncio.create_task(self.backend.decide(state, questions))}
        launched, error = 1, "no answer"
        try:
            while running:
                next_hedge = started + self.hedge_s * launched if launched < self.attempts else deadline
                timeout = max(0.0, min(deadline, next_hedge) - time.monotonic())
                done, running = await asyncio.wait(running, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    if task.exception() is None:
                        result = task.result()
                        answers = {
                            k: _answer.validate_python(v) if isinstance(v, dict) else v
                            for k, v in result.answers.items()
                        }
                        ms = (time.monotonic() - started) * 1000
                        self.usage.asks += 1
                        self.usage.input_tokens += result.input_tokens
                        self.usage.output_tokens += result.output_tokens
                        self.usage.cost_usd += result.cost_usd or result.input_tokens * PRICE_PER_M_INPUT / 1e6
                        self.usage.total_ms += ms
                        return Asked(answers, ms)
                    error = f"{type(task.exception()).__name__}: {task.exception()}"[:300]
                now = time.monotonic()
                if now >= deadline:
                    break
                if launched < self.attempts and (not running or now >= next_hedge):
                    running.add(asyncio.create_task(self.backend.decide(state, questions)))
                    launched += 1
        finally:
            for task in running:
                task.cancel()
        self.usage.failed += 1
        return Asked({}, (time.monotonic() - started) * 1000, error)


def from_env(model: str | None = None, env: dict[str, str] | None = None) -> System1:
    """The console's drex models (`$DREX_API_KEY`, `$DREX_BASE_URL`), or OpenRouter's Decisions API when the model
    is written `decisions:<model>` (`$OPENROUTER_API_KEY`)."""
    env = dict(os.environ if env is None else env)
    model = model or env.get("CALLOSUM_SYSTEM1") or DEFAULT_MODEL
    if model.startswith("decisions:"):
        key = env.get("OPENROUTER_API_KEY")
        if not key:
            raise SystemExit("System 1 on OpenRouter's Decisions API needs $OPENROUTER_API_KEY")
        return System1(DecisionsApiBackend("https://openrouter.ai/api/v1", SecretStr(key), [model.split(":", 1)[1]]))
    key = env.get("DREX_API_KEY") or env.get("NACE_API_KEY")
    if not key:
        raise SystemExit("System 1 needs a key for the Nace console in $DREX_API_KEY (or $NACE_API_KEY)")
    return System1(DecisionsApiBackend(console_url(env), SecretStr(key), [model]))


def console_url(env: Mapping[str, str]) -> str:
    """The console's API: `$DREX_BASE_URL`'s, else the public one."""
    base = env.get("DREX_BASE_URL")
    return f"{base.rstrip('/')}/v1" if base else CONSOLE_URL
