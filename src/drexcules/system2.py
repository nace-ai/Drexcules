"""System 2: the generator. It writes what System 1's move asks for, through intern's provider adapters."""

from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from drexcules.ids import new_id
from drexcules.llm.anthropic import AnthropicProvider
from drexcules.llm.base import (
    Billed,
    Completed,
    ProviderError,
    ProviderRequest,
    ReasoningChunk,
    StreamItem,
    TextChunk,
    ToolSpec,
)
from drexcules.llm.messages import AssistantMessage, Message, Usage
from drexcules.llm.openai_compat import OpenAICompatProvider
from drexcules.llm.openai_responses import OpenAIResponsesProvider
from drexcules.llm.profile import Compat
from drexcules.llm.registry import resolve_endpoint
from drexcules.names import setting

DEFAULT_MODEL = "anthropic/claude-sonnet-5-5"

RETRY_PAUSE_S = 2.0  # before a request whose stream broke goes again
LOWER = {"max": "xhigh", "xhigh": "high", "high": "medium", "medium": "low"}


class Provider(Protocol):
    def stream(self, request: ProviderRequest): ...  # AsyncIterator[StreamItem]


def _tool_choice(api: str, choice: str) -> object:
    if api == "anthropic":
        return {"type": "any" if choice == "required" else choice}
    return choice


@dataclass
class System2:
    provider: Provider
    ref: str
    model: str
    api: str = "openai"
    # Claude Code's default. At 16k, DeepSeek at high effort ran out while still thinking (Terminal-Bench, 14 Nov
    # 2026: 7 of 16 runs, 52-73k characters of reasoning and no step).
    max_output_tokens: int = 32_000
    effort: str | None = None
    thinking: bool = True  # False: no hidden reasoning; System 2 reasons in its visible text when it needs to
    usage: Usage = field(default_factory=Usage)  # everything billed, cancelled generations included
    cancelled: Usage = field(default_factory=Usage)  # the part spent on generations cancelled before they ended
    calls: int = 0
    thought_out: int = 0  # replies in a row that thought to the output limit and showed nothing
    session_id: str = field(default_factory=new_id)  # prompt-cache affinity where a provider routes on it (Fireworks)
    incomplete: int = 0  # a stream ended early, or no price was available
    unbilled: bool = False  # a known free backend

    def _extra(self, tool_choice: str) -> dict:
        extra: dict = {"tool_choice": _tool_choice(self.api, tool_choice)}
        if not self.thinking and self.api == "anthropic":
            extra["thinking"] = {"type": "disabled"}  # the same for every request: the prompt cache keeps working
        return extra

    async def generate(
        self,
        messages: list[Message],
        tools: list[ToolSpec],
        tool_choice: str,
        on_text: Callable[[str], None] | None = None,
        on_reasoning: Callable[[str], None] | None = None,
        retries: int = 2,
        *,
        before_request: Callable[[], None] | None = None,
    ) -> AssistantMessage:
        """Share a finite request budget across HTTP failures, interrupted streams and unusable replies."""
        remaining = max(0, retries)
        pause = RETRY_PAUSE_S
        while True:
            if before_request is not None:
                before_request()
            try:
                message = await self._once(messages, tools, tool_choice, on_text, on_reasoning, remaining > 0)
            except ProviderError as error:
                # No tool or message has reached the thread. The partial bill is already recorded.
                remaining -= 1
                if before_request is not None:
                    before_request()  # The failed attempt itself can exhaust the budget.
                await asyncio.sleep(error.retry_after if error.retry_after is not None else pause)
                pause = min(pause * 4, 20.0)
                continue
            if tool_choice != "none":
                return message
            # Some providers return an empty turn or a tool call even when only text was requested.
            wrong_shape = message.tool_calls or (not message.text.strip() and not message.error)
            if wrong_shape and remaining:
                remaining -= 1
                continue
            if message.tool_calls:
                message = message.model_copy(update={"tool_calls": [], "invalid_tool_calls": []})
            return message

    async def _once(
        self,
        messages: list[Message],
        tools: list[ToolSpec],
        tool_choice: str,
        on_text: Callable[[str], None] | None,
        on_reasoning: Callable[[str], None] | None,
        can_retry: bool,
    ) -> AssistantMessage:
        effort = self.effort
        for _ in range(self.thought_out):
            # The thinking is not kept, so the same request at the same effort thinks itself out again (Gemini 4
            # Neon, Terminal-Bench, 1 Dec 2026: 14 steps in a row of 32,000 tokens and 4 minutes each, to the limit).
            effort = LOWER.get(effort or "", effort)
        request = ProviderRequest(
            model=self.model,
            messages=messages,
            tools=tools,
            max_output_tokens=self.max_output_tokens,
            reasoning_effort=effort,
            reasoning_replay=True,
            compat=Compat(extra_body=self._extra(tool_choice)),
            session_id=self.session_id,
        )
        self.calls += 1
        message: AssistantMessage | None = None
        billed = Usage()
        try:
            item: StreamItem
            async for item in self.provider.stream(request):
                if isinstance(item, TextChunk) and on_text:
                    on_text(item.text)
                elif isinstance(item, ReasoningChunk) and on_reasoning:
                    on_reasoning(item.text)
                elif isinstance(item, Billed):
                    billed = item.usage
                elif isinstance(item, Completed):
                    message = item.message
        except asyncio.CancelledError:  # a stopped step: its input is billed all the same
            self.usage = self.usage + billed
            self.cancelled = self.cancelled + billed
            self.incomplete += 1
            raise
        except ProviderError as e:
            if e.retryable and can_retry:
                self.usage = self.usage + billed
                self.incomplete += 1
                raise
            message = AssistantMessage(stop="error", error=str(e), model=self.ref, usage=billed)
        message = message or AssistantMessage(
            stop="error", error="the stream ended without a reply", model=self.ref, usage=billed
        )
        if message.stop == "length" and (message.tool_calls or message.invalid_tool_calls):
            # A truncated tool batch may contain parseable fragments. System 1 will request
            # a shorter step. Running those fragments first could apply the same edit twice.
            message = message.model_copy(update={"tool_calls": [], "invalid_tool_calls": []})
        self.usage = self.usage + message.usage
        complete = message.usage.cost_complete
        if complete is None:
            complete = bool(message.usage.cost_usd) or self.unbilled
        if message.stop == "error" or not complete:
            self.incomplete += 1
        shown = message.tool_calls or message.invalid_tool_calls or message.text.strip()
        self.thought_out = self.thought_out + 1 if message.stop == "length" and not shown else 0
        return message


def from_ref(
    ref: str | None = None, env: dict[str, str] | None = None, effort: str | None = None, thinking: bool = True
) -> System2:
    env = dict(os.environ if env is None else env)
    ref = ref or setting("SYSTEM2", env) or DEFAULT_MODEL
    endpoint = resolve_endpoint(ref, env)
    provider: Provider
    if endpoint.api == "anthropic":
        provider = AnthropicProvider(endpoint)
    elif endpoint.api == "responses":
        provider = OpenAIResponsesProvider(endpoint)
    else:
        provider = OpenAICompatProvider(endpoint)
    return System2(
        provider=provider, ref=endpoint.ref, model=endpoint.model, api=endpoint.api, effort=effort, thinking=thinking
    )
