"""System 2's cost counts what the provider bills, including generations Callosum cancels (dropped speculations,
steps stopped by the user): their input is billed even though no reply comes back."""

import asyncio

from callosum.llm.anthropic import mark_cache, wire_messages
from callosum.llm.base import Billed, Completed
from callosum.llm.messages import AssistantMessage, Usage, UserMessage
from callosum.system2 import System2


class SlowProvider:
    async def stream(self, request):
        yield Billed(usage=Usage(input_tokens=10_000, cost_usd=0.03))
        await asyncio.sleep(30)
        yield Completed(message=AssistantMessage(text="never"))


async def test_a_cancelled_generation_is_still_counted():
    s2 = System2(provider=SlowProvider(), ref="fake/s2", model="s2")
    task = asyncio.create_task(s2.generate([], [], "auto"))
    await asyncio.sleep(0.05)
    task.cancel()
    await asyncio.gather(task, return_exceptions=True)
    assert s2.usage.cost_usd == 0.03 and s2.cancelled.cost_usd == 0.03


class IgnoresNone:
    """A provider that answers with a tool call whatever tool_choice says."""

    def __init__(self):
        self.calls = 0

    async def stream(self, request):
        from callosum.llm.messages import ToolCall

        self.calls += 1
        yield Completed(
            message=AssistantMessage(text="Done: fixed.", tool_calls=[ToolCall(id="x", name="bash", arguments={})])
        )


async def test_tool_choice_none_holds_even_when_the_provider_ignores_it():
    """A no-tools request (a final answer, a reply on the side) never comes back with calls the runtime would run."""
    provider = IgnoresNone()
    s2 = System2(provider=provider, ref="fake/s2", model="s2")
    message = await s2.generate([], [], "none")
    assert message.tool_calls == [] and message.text == "Done: fixed."
    assert provider.calls == 3  # asked, then asked again twice


def test_no_cache_mark_lands_on_a_thinking_block():
    """A reply of thinking alone (cut off mid-call, or ending without a word) last in a request: Anthropic refused the
    whole request (HTTP 400, 14 Nov 2026), and the run died."""
    thinking = {"type": "thinking", "thinking": "Let me write the whole file.", "signature": "sig"}
    messages = [
        UserMessage(content="write the report"),
        AssistantMessage(model="anthropic/m", reasoning_blocks=[thinking]),
    ]
    system, wire = wire_messages(messages, "anthropic/m")
    mark_cache(system, wire)
    assert wire[-1]["content"] == [thinking] and "cache_control" in wire[0]["content"][-1]
