"""System 2's cost counts what the provider bills, including generations Drexcules cancels (steps stopped by the
user): their input is billed even though no reply comes back."""

import asyncio

from drexcules.llm.anthropic import mark_cache, wire_messages
from drexcules.llm.base import Billed, Completed
from drexcules.llm.messages import (
    AssistantMessage,
    SystemMessage,
    ToolCall,
    ToolResult,
    ToolResultMessage,
    Usage,
    UserMessage,
)
from drexcules.system2 import System2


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
        from drexcules.llm.messages import ToolCall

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


class BreaksOnce:
    """A provider whose first stream breaks after some text, as Fireworks' did 154 s into a DeepSeek step."""

    def __init__(self):
        self.calls = 0

    async def stream(self, request):
        from drexcules.llm.base import ProviderError, TextChunk

        self.calls += 1
        yield TextChunk(text="Let me ")
        if self.calls == 1:
            raise ProviderError("RemoteProtocolError from fireworks: peer closed connection", retryable=True)
        yield Completed(message=AssistantMessage(text="Let me run the tests."))


async def test_a_stream_that_breaks_mid_reply_is_asked_again(monkeypatch):
    """A broken stream is not System 2's step: the run ended on it; the same request goes again instead."""
    monkeypatch.setattr("drexcules.system2.RETRY_PAUSE_S", 0)
    provider = BreaksOnce()
    s2 = System2(provider=provider, ref="fake/s2", model="s2")
    message = await s2.generate([], [], "auto")
    assert message.error is None and message.text == "Let me run the tests." and provider.calls == 2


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


def test_sessions_share_the_cache_as_far_as_they_are_the_same(tmp_path):
    """Anthropic reads a prompt from its cache only up to a mark, and only when all before it is the same. The rules
    come first and are the same in every folder (in `main` the folder and the date came first: no session read
    another's prefix, and a short Sonnet run cost a third more than pi's). A session's first request marks the rules,
    for sessions anywhere, and the end of the system prompt, for the next session in this folder: its facts and its
    AGENTS.md are then read, not written again. No request carries more than the four marks the API takes."""
    from drexcules import prompts

    (tmp_path / "AGENTS.md").write_text("Run the tests with uv.")
    here, there = prompts.system_prompt(tmp_path), prompts.system_prompt(tmp_path.parent)
    assert here[0] == there[0] and str(tmp_path) not in here[0] and "AGENTS.md" in here[1] and here[1] != there[1]

    first = [*(SystemMessage(content=part) for part in here), UserMessage(content="fix the bug")]
    system, wire = wire_messages(first, "anthropic/m")
    mark_cache(system, wire)
    assert all("cache_control" in block for block in system) and "cache_control" in wire[-1]["content"][-1]

    step = [
        AssistantMessage(model="anthropic/m", tool_calls=[ToolCall(id="c1", name="bash", arguments={"command": "ls"})]),
        ToolResultMessage(result=ToolResult(call_id="c1", tool_name="bash", status="ok", content="a.py")),
        UserMessage(content="[callosum] The user wrote while you were working", source="harness"),
    ]
    system, wire = wire_messages([*first, *step], "anthropic/m")
    mark_cache(system, wire)
    marks = sum("cache_control" in b for b in system) + sum("cache_control" in b for m in wire for b in m["content"])
    assert marks == 4 and "cache_control" in system[0] and "cache_control" not in system[-1]


def test_the_catalog_keeps_models_that_work_through_tools_and_drops_retired_decision_models():
    from drexcules.llm import catalog
    from drexcules.llm.registry import resolve_endpoint

    router = resolve_endpoint("openrouter/-", {"OPENROUTER_API_KEY": "k"})
    body = {
        "data": [
            {"id": "qwen/qwen3.8-27b", "name": "Qwen3.8 27B", "supported_parameters": ["tools", "tool_choice"]},
            {"id": "some/chat-only", "name": "some/chat-only", "supported_parameters": ["max_tokens"]},
            {"id": "openai/text-embedding-3-small", "name": "Embedding"},
        ]
    }
    assert catalog._provider(router, body) == [("openrouter/qwen/qwen3.8-27b", "Qwen3.8 27B")]
    console = {
        "models": [
            {"name": "drex-latest", "description": "Points to drex-max-v1.1", "alias_for": "drex-max-v1.1"},
            {"name": "drex-v1.0", "description": "Retired on 2026-10-21.", "alias_for": "drex-max-v1.1"},
        ]
    }
    assert catalog._console(console) == [("drex-latest", "= drex-max-v1.1")]
    assert catalog._decisions({"data": [{"id": "liquid/d1.2", "name": "d1.2"}]}) == [("decisions:liquid/d1.2", "")]


async def test_a_gemini_call_goes_back_with_its_thought_signature():
    """Google refuses a request whose earlier tool call has lost its thought signature (HTTP 400, "Function call is
    missing a thought_signature", 1 Dec 2026), so the run could not take a second step."""
    import json

    import httpx

    from drexcules.llm.base import ProviderRequest
    from drexcules.llm.openai_compat import OpenAICompatProvider
    from drexcules.llm.registry import resolve_endpoint

    call = {
        "index": 0,
        "id": "c1",
        "type": "function",
        "function": {"name": "bash", "arguments": '{"command": "date"}'},
    }
    call["extra_content"] = {"google": {"thought_signature": "sig-1"}}
    chunks = [
        {"choices": [{"delta": {"tool_calls": [call]}}]},
        {"choices": [{"delta": {}, "finish_reason": "tool_calls"}]},
    ]
    stream = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
    sent = []

    def answer(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, text=stream, headers={"content-type": "text/event-stream"})

    endpoint = resolve_endpoint("google/gemini-4-neon", {"GOOGLE_API_KEY": "k"})
    provider = OpenAICompatProvider(endpoint, transport=httpx.MockTransport(answer))
    ask = [UserMessage(content="what year is it?")]
    reply = [item async for item in provider.stream(ProviderRequest(model="m", messages=ask, max_output_tokens=99))]
    message = reply[-1].message
    assert message.tool_calls[0].signature == "sig-1"
    result = ToolResultMessage(
        result=ToolResult(call_id="c1", tool_name="bash", status="ok", content="Tue Dec  1 2026")
    )
    other = message.model_copy(update={"model": "openrouter/some/model"})
    for said in (message, other):
        thread = [*ask, said, result]
        _ = [item async for item in provider.stream(ProviderRequest(model="m", messages=thread, max_output_tokens=99))]
    back, foreign = sent[1]["messages"][1]["tool_calls"][0], sent[2]["messages"][1]["tool_calls"][0]
    assert back["extra_content"] == {"google": {"thought_signature": "sig-1"}} and "extra_content" not in foreign


def test_gemini_thinking_is_billed_as_output():
    """Google's usage leaves the thinking out of completion_tokens, so a step that thought for 4 minutes read as its
    input alone (Terminal-Bench, 1 Dec 2026: 0 output tokens, $0.02 a step)."""
    import pytest

    from drexcules.llm.openai_compat import reply_usage

    usage = reply_usage({"prompt_tokens": 49, "completion_tokens": 4, "total_tokens": 163}, "google/gemini-4-neon")
    assert (usage.output_tokens, usage.reasoning_tokens) == (114, 110)
    assert usage.cost_usd == pytest.approx((49 * 3.0 + 114 * 15.0) / 1e6)


class ThinksOut:
    """A provider whose first replies think to the output limit and show nothing."""

    def __init__(self, bare: int):
        self.bare, self.efforts = bare, []

    async def stream(self, request):
        self.efforts.append(request.reasoning_effort)
        shown = len(self.efforts) > self.bare
        yield Completed(message=AssistantMessage(text="ok" if shown else "", stop="stop" if shown else "length"))


async def test_a_step_that_thinks_itself_out_goes_again_with_less_thinking():
    """The thinking of a cut-off reply is lost, so at the same effort the next request thinks itself out again."""
    provider = ThinksOut(bare=2)
    s2 = System2(provider=provider, ref="fake/s2", model="s2", effort="high")
    for _ in range(4):
        await s2.generate([], [], "auto")
    assert provider.efforts == ["high", "medium", "low", "high"]


async def test_a_failed_last_stream_keeps_already_billed_work():
    from drexcules.llm.base import ProviderError

    class Incomplete:
        async def stream(self, request):
            yield Billed(usage=Usage(input_tokens=2000, cost_usd=0.01))
            raise ProviderError("connection lost", retryable=False)

    s2 = System2(provider=Incomplete(), ref="fake/s2", model="s2")
    result = await s2.generate([], [], "auto")
    assert result.stop == "error"
    assert result.usage.input_tokens == 2000 and s2.usage.cost_usd == 0.01


def test_project_guidance_is_bounded_and_uses_local_aliases(tmp_path):
    from drexcules import prompts

    guide = tmp_path / "contributing.md"
    guide.write_text("ñ" * prompts.RULE_CHARS + "extra")
    (tmp_path / "AGENTS.md").symlink_to(guide)
    (tmp_path / "CLAUDE.md").write_text("fallback")
    read = prompts.instructions(tmp_path)
    assert read.count("ñ") == prompts.RULE_CHARS and "truncated" in read
    assert "fallback" not in read and "extra" not in read
    guide.write_text("line 1\x00line 2")
    assert prompts.instructions(tmp_path).endswith("fallback")


def test_rules_cannot_redirect_the_automatic_read_to_sensitive_or_external_files(tmp_path):
    from drexcules import prompts

    root = tmp_path / "project"
    root.mkdir()
    (root / "CLAUDE.md").write_text("fallback")
    link = root / "AGENTS.md"
    for target in (tmp_path / "elsewhere.md", root / ".env", root / "keys.pem", root / "AGENTS.md"):
        if target != link:
            target.write_text("private contents")
        link.symlink_to(target)
        assert prompts.instructions(root) == "\n# Project instructions (CLAUDE.md)\n\nfallback"
        link.unlink()
