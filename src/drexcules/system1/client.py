"""System 1 as the runtime uses it: one ask, timed and counted. An ask that fails returns no answers, and the
decision falls back to what a plain agent loop would do; Drexcules degrades, it does not stop."""

from __future__ import annotations

import asyncio
import math
import os
import time
from collections.abc import Mapping
from dataclasses import dataclass, field

from pydantic import SecretStr, TypeAdapter

from drexcules.llm.registry import ConfigError, checked_url
from drexcules.names import setting
from drexcules.system1.protocol import (
    CONSOLE_URL,
    Answer,
    Answers,
    ChoiceAnswer,
    ChoiceQuestion,
    DecisionBackend,
    DecisionRejected,
    DecisionsApiBackend,
    Question,
)
from drexcules.system1.usage import DREX_USD_PER_MILLION, System1Usage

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


async def metered(backend: DecisionBackend, state: str, questions: dict[str, Question], usage: System1Usage) -> Answers:
    """Record work as replies arrive, even when an attempt loses the race or validation fails."""
    if isinstance(backend, DecisionsApiBackend):
        return await backend.decide(state, questions, meter=usage)
    usage.sent(len(questions))
    result = await backend.decide(state, questions)
    usage.add(result.input_tokens, result.output_tokens, result.cost_usd)
    return result


@dataclass
class Asked:
    answers: dict[str, Answer]
    latency_ms: float
    error: str | None = None


@dataclass
class System1:
    """Asks are hedged: when an answer is slow (the console usually takes 0.3-0.5 s), a second identical request goes
    out and the first answer wins. A busy endpoint manages its own backoff without additional hedges."""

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

        def can_hedge() -> bool:
            # A speculative duplicate can consume the last slot needed for an answer.
            if self.usage.before_request is not None:
                return False
            return not isinstance(self.backend, DecisionsApiBackend) or not self.backend.pacing

        running = {asyncio.create_task(metered(self.backend, state, questions, self.usage))}
        launched, error = 1, "no answer"
        try:
            while running:
                next_hedge = started + self.hedge_s * launched if launched < self.attempts and can_hedge() else deadline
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
                if launched < self.attempts and (not running or (now >= next_hedge and can_hedge())):
                    running.add(asyncio.create_task(metered(self.backend, state, questions, self.usage)))
                    launched += 1
        finally:
            for task in running:
                task.cancel()
            if running:
                await asyncio.gather(*running, return_exceptions=True)
        self.usage.failed += 1
        if error == "no answer" and isinstance(self.backend, DecisionsApiBackend) and self.backend.backoff_s:
            error = "Decision API is busy. Its retry window exceeds this decision's deadline."
        return Asked({}, (time.monotonic() - started) * 1000, error)


def from_env(model: str | None = None, env: dict[str, str] | None = None) -> System1:
    """The console's drex models (`$DREX_API_KEY`, `$DREX_BASE_URL`), or OpenRouter's Decisions API when the model
    is written `decisions:<model>` (`$OPENROUTER_API_KEY`)."""
    env = dict(os.environ if env is None else env)
    model = model or setting("SYSTEM1", env) or DEFAULT_MODEL
    router = model.startswith("decisions:")
    price = None if router else DREX_USD_PER_MILLION
    if custom := setting("S1_PRICE", env).strip():
        try:
            price = float(custom)
            if not math.isfinite(price) or price < 0:
                raise ValueError
        except ValueError:
            raise ConfigError("Set DREXCULES_S1_PRICE to a nonnegative USD rate per million input tokens.") from None
    if router:
        key = env.get("OPENROUTER_API_KEY")
        if not model.removeprefix("decisions:").strip():
            raise ConfigError("Use decisions:MODEL for the OpenRouter Decisions API.")
        if not (key or "").strip():
            raise ConfigError("Set OPENROUTER_API_KEY for the OpenRouter Decisions API.")
        return System1(
            DecisionsApiBackend(
                "https://openrouter.ai/api/v1", SecretStr(key), [model.split(":", 1)[1]], price_per_million=price
            )
        )
    key = (env.get("DREX_API_KEY") or "").strip() or (env.get("NACE_API_KEY") or "").strip()
    if not key:
        raise ConfigError(
            "Set DREX_API_KEY (or NACE_API_KEY). Sign in at https://console.nace.ai/dashboard "
            "and create a key under API Keys."
        )
    return System1(DecisionsApiBackend(console_url(env), SecretStr(key), [model], price_per_million=price))


def console_url(env: Mapping[str, str]) -> str:
    """The console's API: `$DREX_BASE_URL`'s, else the public one."""
    base = checked_url(env.get("DREX_BASE_URL") or CONSOLE_URL, "DREX_BASE_URL")
    return base if base.endswith("/v1") else f"{base}/v1"
