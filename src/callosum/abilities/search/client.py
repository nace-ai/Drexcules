"""System 1 as the walk asks it: `ask(purpose, state, questions)`, answered or not at all.

The walk (`locate/search.py`) is intern's, and so is what it expects of its client: every question of an ask comes
back with an answer of its type, or the ask raises. Nothing stands in for an answer (a walk that read a failed ask as
"no" pruned the folder the answer was in). What differs here is how long a down System 1 is waited for: intern
retries for half an hour, since nothing there may answer in System 1's place; in Callosum a search that cannot be
asked is given up within seconds and the keyword search runs instead (`abilities/search/__init__.py`), as System 1
may never wedge a session.

Asks are not hedged, unlike the loop's own (`system1/client.py`): a walk sends about a hundred in waves, and a second
copy of each slow one is what the console refuses. They share the session's usage, so a search's cost is counted.

An ask already answered is answered from a cache, as in intern's client: a walk judges some cards twice (a group its
words steered it to, reached again by the tree), and the second judgment must be the first. Without the cache the
same 60 searches, with a scripted System 1, gave the same places as intern's engine in 7,483 requests against
intern's 7,215 (18 Nov 2026); with it, the same count.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections import OrderedDict
from collections.abc import Callable

from pydantic import TypeAdapter

from callosum.system1.client import PRICE_PER_M_INPUT, System1Usage
from callosum.system1.protocol import Answer, ChoiceAnswer, ChoiceQuestion, DecisionBackend, Question

#: Asks in flight at once (intern's MAX_CONCURRENCY): a walk's peak is about 70.
MAX_CONCURRENCY = 64
#: One attempt's time limit, the attempts an ask gets, and the first wait between them (doubling).
TIMEOUT_S = 10.0
ATTEMPTS = 3
RETRY_FIRST_S = 1.0
#: Answers kept, by the whole ask (intern's CACHE_SIZE).
CACHE_SIZE = 500
_answer = TypeAdapter(Answer)


class System1Unavailable(Exception):
    """System 1 did not answer an ask after every attempt."""


def _fits(question: Question, answer: Answer) -> bool:
    if isinstance(question, ChoiceQuestion):
        return isinstance(answer, ChoiceAnswer) and answer.choice in question.criteria
    return answer.type == question.type


class DecisionClient:
    """Asks the backend, a few attempts each; `System1Unavailable` when an ask stays unanswered.

    Args:
        backend: The System 1 every ask goes to.
        emit: Unused; kept so the walk's tests construct it as they do intern's client.
        usage: Where asks are counted: the session's, so a search's asks and cost are in its totals.
    """

    def __init__(
        self,
        backend: DecisionBackend,
        emit: Callable[[object], None] | None = None,
        *,
        usage: System1Usage | None = None,
        timeout_s: float = TIMEOUT_S,
        attempts: int = ATTEMPTS,
        retry_first_s: float = RETRY_FIRST_S,
    ) -> None:
        self.backend = backend
        self.usage = usage if usage is not None else System1Usage()
        self._timeout_s = timeout_s
        self._attempts = attempts
        self._retry_first_s = retry_first_s
        self._slots = asyncio.Semaphore(MAX_CONCURRENCY)
        self._cache: OrderedDict[str, dict[str, Answer]] = OrderedDict()

    async def ask(self, purpose: str, state: str, questions: dict[str, Question]) -> dict[str, Answer]:
        key = hashlib.sha256(
            json.dumps([self.backend.name, state, {k: q.model_dump() for k, q in questions.items()}]).encode()
        ).hexdigest()
        if key in self._cache:
            self._cache.move_to_end(key)
            return self._cache[key]
        started, delay, error = time.monotonic(), self._retry_first_s, "no answer"
        for attempt in range(self._attempts):
            if attempt:
                await asyncio.sleep(delay)
                delay *= 2
            try:
                async with self._slots:  # the time limit starts once a slot is held
                    result = await asyncio.wait_for(self.backend.decide(state, questions), self._timeout_s)
                self.usage.input_tokens += result.input_tokens
                self.usage.output_tokens += result.output_tokens
                self.usage.cost_usd += result.cost_usd or result.input_tokens * PRICE_PER_M_INPUT / 1e6
                answers = {
                    name: _answer.validate_python(a) if isinstance(a, dict) else a
                    for name, a in result.answers.items()
                    if name in questions
                }
                # A wrong-type answer, or a choice that is not an option, counts as missing; the ask is retried.
                answers = {name: a for name, a in answers.items() if _fits(questions[name], a)}
                if missing := sorted(set(questions) - set(answers)):
                    raise ValueError(f"no usable answer for {', '.join(missing)}")
            except Exception as e:
                error = f"{type(e).__name__}: {e}"[:300]
                continue
            self.usage.asks += 1
            self.usage.total_ms += (time.monotonic() - started) * 1000
            self._cache[key] = answers
            if len(self._cache) > CACHE_SIZE:
                self._cache.popitem(last=False)
            return answers
        self.usage.failed += 1
        waited = time.monotonic() - started
        raise System1Unavailable(f"System 1 ({self.backend.name}) did not answer {purpose} in {waited:.0f}s: {error}")
