"""System 1 as the runtime uses it: one ask, timed and counted. An ask that fails returns no answers, and the
decision falls back to what a plain agent loop would do; Callosum degrades, it does not stop."""

from __future__ import annotations

import asyncio
import os
import time
from collections.abc import Mapping
from dataclasses import dataclass, field

from pydantic import SecretStr, TypeAdapter

from callosum.llm.registry import ConfigError, checked_url
from callosum.system1.protocol import (
    Answer,
    ChoiceAnswer,
    ChoiceQuestion,
    DecisionBackend,
    DecisionRejected,
    DecisionsApiBackend,
    Question,
)

CONSOLE_URL = "https://console.nace.ai/v1"
# The console reports tokens and no cost. OpenRouter's Decisions API billed nace-ai/drex-max $0.001982 for 33,039
# input tokens on 15 Nov 2026 ($0.06 a million): an ask without a reported cost is counted at that price.
PRICE_PER_M_INPUT = float(os.environ.get("CALLOSUM_S1_PRICE") or 0.06)  # dollars a million input tokens
DEFAULT_MODEL = "drex-latest"
_answer = TypeAdapter(Answer)


def checked_answers(questions: dict[str, Question], raw: dict[str, Answer]) -> dict[str, Answer]:
    """Validate the whole ask. A missing answer must never count as a negative decision."""
    answers: dict[str, Answer] = {}
    for name, question in questions.items():
        try:
            answer = _answer.validate_python(raw.get(name))
        except ValueError:
            raise ValueError(f"no usable answer for {name}") from None
        valid = question.type == answer.type
        if isinstance(question, ChoiceQuestion) and isinstance(answer, ChoiceAnswer):
            probs = answer.probabilities
            valid = (
                answer.choice in question.criteria
                and all(k in question.criteria and 0 <= p <= 1 for k, p in probs.items())
                and (not probs or 0 < sum(probs.values()) <= 1 + 1e-6)
            )
        if not valid:
            raise ValueError(f"no usable answer for {name}")
        answers[name] = answer
    return answers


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

    async def aclose(self) -> None:
        if close := getattr(self.backend, "aclose", None):
            await close()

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
                # Retrieve every completion even if more than one hedge finished on the same tick.
                completed = await asyncio.gather(*done, return_exceptions=True) if done else []
                rejected = False
                for result in completed:
                    if isinstance(result, BaseException):
                        error = f"{type(result).__name__}: {result}"[:300]
                        rejected |= isinstance(result, DecisionRejected)
                        continue
                    self.usage.input_tokens += result.input_tokens
                    self.usage.output_tokens += result.output_tokens
                    self.usage.cost_usd += result.cost_usd or result.input_tokens * PRICE_PER_M_INPUT / 1e6
                    try:
                        answers = checked_answers(questions, result.answers)
                    except ValueError as exc:
                        error = str(exc)
                        continue
                    ms = (time.monotonic() - started) * 1000
                    self.usage.asks += 1
                    self.usage.total_ms += ms
                    return Asked(answers, ms)
                if rejected:
                    break
                now = time.monotonic()
                if now >= deadline:
                    break
                if launched < self.attempts and (not running or now >= next_hedge):
                    running.add(asyncio.create_task(self.backend.decide(state, questions)))
                    launched += 1
        finally:
            for task in running:
                task.cancel()
            if running:
                await asyncio.gather(*running, return_exceptions=True)
        self.usage.failed += 1
        return Asked({}, (time.monotonic() - started) * 1000, error)


def from_env(model: str | None = None, env: dict[str, str] | None = None) -> System1:
    """The console's drex models (`$DREX_API_KEY`, `$DREX_BASE_URL`), or OpenRouter's Decisions API when the model
    is written `decisions:<model>` (`$OPENROUTER_API_KEY`)."""
    env = dict(os.environ if env is None else env)
    model = model or env.get("CALLOSUM_SYSTEM1") or DEFAULT_MODEL
    if model.startswith("decisions:"):
        key = env.get("OPENROUTER_API_KEY")
        if not model.removeprefix("decisions:").strip():
            raise ConfigError("Use decisions:MODEL for the OpenRouter Decisions API.")
        if not (key or "").strip():
            raise ConfigError("Set OPENROUTER_API_KEY for the OpenRouter Decisions API.")
        return System1(DecisionsApiBackend("https://openrouter.ai/api/v1", SecretStr(key), [model.split(":", 1)[1]]))
    key = (env.get("DREX_API_KEY") or "").strip() or (env.get("NACE_API_KEY") or "").strip()
    if not key:
        raise ConfigError(
            "Set DREX_API_KEY (or NACE_API_KEY). Sign in at https://console.nace.ai/dashboard "
            "and create a key under API Keys."
        )
    return System1(DecisionsApiBackend(console_url(env), SecretStr(key), [model]))


def console_url(env: Mapping[str, str]) -> str:
    """The console's API: `$DREX_BASE_URL`'s, else the public one."""
    base = checked_url(env.get("DREX_BASE_URL") or CONSOLE_URL, "DREX_BASE_URL")
    return base if base.endswith("/v1") else f"{base}/v1"
