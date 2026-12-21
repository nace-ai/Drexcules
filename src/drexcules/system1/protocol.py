"""System 1's wire protocol: typed questions (choice, score, noul) answered with calibrated probabilities by a
decision model behind `POST {base_url}/systemone` (the Nace console's drex models, OpenRouter's Decisions API).
Types and backend borrowed from intern's decisions.py."""

from __future__ import annotations

import asyncio
import re
import time
from typing import Annotated, Literal, Protocol

import httpx
from pydantic import BaseModel, Field, SecretStr

from drexcules.llm.base import retry_after
from drexcules.names import USER_AGENT
from drexcules.system1.usage import DREX_USD_PER_MILLION, System1Usage

CONSOLE_URL = "https://console.nace.ai/v1"


class ChoiceQuestion(BaseModel):
    type: Literal["choice"] = "choice"
    instructions: str
    criteria: dict[str, str] = Field(description="Option name to what it means.", min_length=2)


class ScoreQuestion(BaseModel):
    type: Literal["score"] = "score"
    instructions: str
    criteria: list[str] = Field(description="Scale anchors, low first.", min_length=2)


class NoulQuestion(BaseModel):
    type: Literal["noul"] = "noul"
    instructions: str


Question = Annotated[ChoiceQuestion | ScoreQuestion | NoulQuestion, Field(discriminator="type")]


class ChoiceAnswer(BaseModel):
    type: Literal["choice"] = "choice"
    choice: str
    probabilities: dict[str, float] = Field(default_factory=dict)
    confidence: float | None = None


class ScoreAnswer(BaseModel):
    type: Literal["score"] = "score"
    score: float = Field(ge=0, le=1, description="Expected position on the scale: 0 is the first level, 1 the last.")
    probabilities: list[float] = Field(
        default_factory=list, description="Each level's probability, lowest first; empty when the backend gives none."
    )
    legend: list[str] = Field(default_factory=list, description="The question's levels, lowest first.")
    confidence: float | None = None


class NoulAnswer(BaseModel):
    type: Literal["noul"] = "noul"
    noul: float = Field(ge=0, le=1)


Answer = Annotated[ChoiceAnswer | ScoreAnswer | NoulAnswer, Field(discriminator="type")]


class Answers(BaseModel):
    answers: dict[str, Answer]
    cost_usd: float = 0.0
    input_tokens: int = 0
    output_tokens: int = 0


# OpenRouter's systemone answers at most 16 questions per request (422 otherwise).
MAX_QUESTIONS_PER_CALL = 16
# A 429 from a burst of parallel asks (several sessions, or one large batch) clears in well under a second;
# an overloaded backend (529) takes longer, so each retry waits twice as long as the one before. Any other
# error, such as a 503, fails over to the next model.
RATE_LIMIT_RETRY_S = 1.5
RETRY_STATUSES = (429, 529)
MAX_RETRIES = 2
# Asks in flight at once by default. A code search sends about 140 asks in a few waves, 70 at once at its peak
# (median of a 24-question SWE-bench sample), which queued behind 16 slots; 64 drew no 429s there.
MAX_CONCURRENCY = 64
# The console refuses requests that arrive together, however few it had that minute: of 10 sent at once it answered
# 8, of 60, 21; sent 70 ms apart, all 210, and 50 ms apart, 194 of 200 (intern, 2026-11-17). A code search sends its
# asks in waves, and the loop's own asks then drew 429s too (drexcules, 18 Nov 2026: 9 failed asks in 11 runs). Once
# an endpoint has refused a request, requests leave PACE_S apart until it has refused none for PACED_S; an endpoint
# that refuses nothing is sent whole waves, as before.
PACE_S = 1 / 15
PACED_S = 300.0
RETRY_LONGEST_S = 30.0
# The console refuses (422) a state holding a base64 data URL of any type but text/*, with parameters
# (`;charset=utf-8`) or not, payload or not, as media sent in the text; a page, stylesheet or notebook the agent
# writes often has one. The payload means nothing to System 1, so the type and size stand in for it.
MEDIA_DATA_URL = re.compile(
    r"data:(?!text/)([\w.+-]+/[\w.+-]+)(?:;[\w.+-]+=[^;,\s]*)*;base64,([A-Za-z0-9+/=_-]*)", re.IGNORECASE
)


def _without_media(text: str) -> str:
    return MEDIA_DATA_URL.sub(lambda m: f"[base64 data URL of type {m[1]}, {len(m[2])} characters]", text)


class DecisionRejected(RuntimeError):
    """No more attempts for this ask. Credentials failed or the endpoint exhausted its retry budget."""


class DecisionBackend(Protocol):
    name: str

    async def decide(self, state: str, questions: dict[str, Question]) -> Answers: ...


class DecisionsApiBackend:
    """A `POST {base_url}/systemone` endpoint, as served by OpenRouter's Decisions API (Jev, `nace-ai/drex-*`)
    and the console (`https://console.nace.ai/v1`). `models` is a failover list tried in order."""

    def __init__(
        self,
        base_url: str,
        api_key: SecretStr,
        models: list[str],
        *,
        timeout_s: float = 10.0,
        price_per_million: float | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.name = f"decisions-api:{models[0]}"
        self._url = f"{base_url.rstrip('/')}/systemone"
        self._key = api_key
        self._models = models
        self._timeout_s = timeout_s
        if price_per_million is None and base_url.rstrip("/") == CONSOLE_URL:
            price_per_million = DREX_USD_PER_MILLION
        self._price_per_million = price_per_million
        self._transport = transport
        self._http: httpx.AsyncClient | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._paced_until = 0.0
        self._next_request = 0.0
        self._retry_at = 0.0

    @property
    def pacing(self) -> bool:
        return time.monotonic() < self._paced_until

    @property
    def backoff_s(self) -> float:
        return max(0.0, self._retry_at - time.monotonic())

    async def pace(self) -> None:
        """Respect the shared Retry-After window, then space requests out during recovery."""
        while self.pacing:
            # Cap this attempt's wait, never the server's cooldown. An ask can time out first.
            # Reserve a send slot only once the endpoint can receive requests. Otherwise even
            # cancelled searches can queue seconds of unused slots ahead of the next move.
            if delay := self.backoff_s:
                await asyncio.sleep(min(delay, RETRY_LONGEST_S))
                if delay > RETRY_LONGEST_S:
                    raise DecisionRejected("Decision API retry window exceeds the available wait.")
                continue
            now = time.monotonic()
            at = max(self._next_request, now)
            self._next_request = at + PACE_S
            await asyncio.sleep(at - now)
            if at >= self._retry_at:  # another request may have extended Retry-After while we slept
                return

    def _client(self) -> httpx.AsyncClient:
        """One pooled client per event loop: an ask reuses a kept-alive connection instead of paying for a new
        client, TCP and TLS handshake."""
        loop = asyncio.get_running_loop()
        if self._http is None or self._loop is not loop:
            limits = httpx.Limits(max_connections=None, max_keepalive_connections=MAX_CONCURRENCY)
            # timeout_s bounds connecting only: how long an answer may take is the ask's own limit (DecisionClient
            # wraps every decide in it), which an ask may raise; a read timeout here would cut it at timeout_s.
            timeout = httpx.Timeout(None, connect=self._timeout_s)
            self._http = httpx.AsyncClient(timeout=timeout, transport=self._transport, limits=limits)
            self._loop = loop
        return self._http

    async def aclose(self) -> None:
        client, self._http = self._http, None
        if client is not None:
            await client.aclose()

    async def decide(self, state: str, questions: dict[str, Question], *, meter: System1Usage | None = None) -> Answers:
        items = list(questions.items())
        if len(items) <= MAX_QUESTIONS_PER_CALL:
            return await self._decide(state, questions, meter)
        batches = [dict(items[i : i + MAX_QUESTIONS_PER_CALL]) for i in range(0, len(items), MAX_QUESTIONS_PER_CALL)]
        tasks = [asyncio.create_task(self._decide(state, batch, meter)) for batch in batches]
        try:
            results = await asyncio.gather(*tasks)
        finally:
            # An unsuccessful batch invalidates the ask. Do not keep spending on its siblings.
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        return Answers(
            answers={name: answer for r in results for name, answer in r.answers.items()},
            cost_usd=sum(r.cost_usd for r in results),
            input_tokens=sum(r.input_tokens for r in results),
            output_tokens=sum(r.output_tokens for r in results),
        )

    async def _decide(self, state: str, questions: dict[str, Question], meter: System1Usage | None) -> Answers:
        payload = {
            name: q.model_copy(update={"instructions": _without_media(q.instructions)}).model_dump()
            for name, q in questions.items()
        }
        state = _without_media(state)
        last_error: Exception | None = None
        client = self._client()
        for n, model in enumerate(self._models):
            # A model with another after it keeps timeout_s for its answer, so one that hangs fails over within the
            # attempt; the last has the attempt's own limit.
            last = n == len(self._models) - 1
            timeout = httpx.USE_CLIENT_DEFAULT if last else httpx.Timeout(self._timeout_s)
            try:
                request = {"model": model, "state": state, "questions": payload}
                headers = {
                    "Authorization": f"Bearer {self._key.get_secret_value()}",
                    "X-Nace-Client": USER_AGENT,
                    "User-Agent": USER_AGENT,
                }
                for attempt in range(MAX_RETRIES + 1):
                    await self.pace()
                    if meter:
                        meter.sent(len(questions))
                    try:
                        response = await client.post(self._url, headers=headers, json=request, timeout=timeout)
                    except (asyncio.CancelledError, httpx.HTTPError):
                        # The provider may bill an abandoned request even if the client never sees its usage.
                        if meter:
                            meter.unreported += 1
                        raise
                    if response.status_code not in RETRY_STATUSES:
                        break
                    if meter:
                        meter.rate_limited += 1
                    now = time.monotonic()
                    delay = retry_after(response.headers.get("retry-after"))
                    if delay is not None:
                        self._retry_at = max(self._retry_at, now + delay)
                    self._paced_until = max(now, self._retry_at) + PACED_S
                    if attempt < MAX_RETRIES:
                        if meter and meter.before_request:
                            meter.before_request()  # Avoid sleeping for a retry outside the session budget.
                        if delay is None:  # pace() handles explicit Retry-After for all callers.
                            await asyncio.sleep(RATE_LIMIT_RETRY_S * 2**attempt)
                status = response.status_code
                if last and status in RETRY_STATUSES:
                    raise DecisionRejected(f"Decision API still busy after retries (HTTP {status}).")
                if status in (401, 402, 403) or (last and 400 <= status < 500 and status not in (408, 409, 429)):
                    hint = " Check your API key and account access." if status in (401, 402, 403) else ""
                    raise DecisionRejected(f"Decision API rejected the request (HTTP {status}).{hint}")
                response.raise_for_status()
                try:
                    body = response.json()
                    usage = body.get("usage") or {}
                    cost = float(usage.get("cost") or 0)
                    tokens_in = int(usage.get("input_tokens") or 0)
                    tokens_out = int(usage.get("output_tokens") or 0)
                except (ValueError, TypeError, AttributeError, OverflowError):
                    if meter:
                        meter.unreported += 1
                    raise
                if meter:
                    if not tokens_in and not cost:
                        meter.unreported += 1
                    else:
                        meter.add(tokens_in, tokens_out, cost, rate=self._price_per_million)
                raw = body["answers"]
                if not isinstance(raw, dict):
                    raise ValueError("malformed decision response")
                for name, q in questions.items():
                    # The protocol scores as the expected level index, 0..n-1; the harness scale is 0..1.
                    if isinstance(q, ScoreQuestion) and isinstance(a := raw.get(name), dict) and "score" in a:
                        a["score"] = min(max(float(a["score"]) / (len(q.criteria) - 1), 0.0), 1.0)
                        # Keyed by level index on the wire; a list in level order lines up with q.criteria.
                        p = a.get("probabilities")
                        levels = range(len(q.criteria))
                        a["probabilities"] = [float(p.get(str(i), 0.0)) for i in levels] if isinstance(p, dict) else []
                        a["legend"] = q.criteria  # the servers echo the levels, as a dict or a list
                return Answers(answers=raw, cost_usd=cost, input_tokens=tokens_in, output_tokens=tokens_out)
            except httpx.HTTPStatusError as e:
                last_error = RuntimeError(f"HTTP {e.response.status_code}")
            except (httpx.HTTPError, KeyError, ValueError, TypeError, AttributeError, OverflowError) as e:
                # Validation errors can quote request data. Keep raw bodies and credentials out of the journal.
                last_error = RuntimeError(type(e).__name__)
        raise RuntimeError(f"every decision model failed: {last_error}")
