"""System 2's cost counts what the provider bills, including generations Callosum cancels (dropped speculations,
steps stopped by the user): their input is billed even though no reply comes back."""

import asyncio

from callosum.llm.base import Billed, Completed
from callosum.llm.messages import AssistantMessage, Usage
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
