"""Optional model spending limits apply across both roles, including parallel and retry paths."""

import asyncio
import json
from dataclasses import asdict

import httpx
import pytest
from pydantic import SecretStr

from conftest import check_thread, say
from drexcules import sessions
from drexcules.llm.base import ProviderError
from drexcules.llm.messages import Usage
from drexcules.system1.client import System1
from drexcules.system1.protocol import MAX_QUESTIONS_PER_CALL, DecisionsApiBackend, NoulQuestion


def choose(name, state):
    return {"answer": 1} if name == "move" else {"yes": 0}


def verify(events, reason, requests):
    limits = [e for e in events if e["type"] == "limit"]
    assert len(limits) == 1 and limits[0]["reason"] == reason
    last = events[-1]
    assert last["type"] == "finished" and last["limit_reached"] and last["stopped"]
    assert last["model_requests"] == requests
    assert not any(e["type"] in ("error", "s1_error") for e in events)


async def test_budget_applies_to_a_session_and_is_local_to_that_session(make_runtime):
    rt, provider, _, events = make_runtime(choose, lambda *_: say("unavailable"), max_requests=1)
    other, _, _, ok = make_runtime(choose, lambda *_: say("done"), max_requests=16)
    for r in (rt, other):
        r.say("Hello")
    await asyncio.wait_for(asyncio.gather(rt.wait_idle(), other.wait_idle()), 3)
    verify(events, "max_requests", 1)
    assert not provider.requests and not rt.busy and not rt.s2.incomplete
    assert not ok[-1]["stopped"] and not ok[-1]["limit_reached"]
    assert "before_request" not in asdict(rt.s1.usage)
    check_thread(rt.thread)
    events.clear()
    rt.say("New request")
    await asyncio.wait_for(rt.wait_idle(), 1)
    verify(events, "max_requests", 1)
    assert events[-1]["this_request"]["model_requests"] == 0


async def test_budget_counts_resumed_usage_and_a_generator_charge(make_runtime, tmp_path):
    def billed(*args):
        return say("Here's the answer.").model_copy(update={"usage": Usage(cost_usd=0.008)})

    rt, provider, _, events = make_runtime(choose, billed, budget_usd=0.01)
    rt.s1.usage.cost_usd = 0.003
    rt.say("Hi")
    await asyncio.wait_for(rt.wait_idle(), 2)
    assert len(provider.requests) == 1
    verify(events, "budget_usd", 2)
    assert events[-1]["cost_usd"] == pytest.approx(0.011)
    assert events[-1]["this_request"]["cost_usd"] == pytest.approx(0.008)
    path = tmp_path / "state.json"
    sessions.save(rt, path)
    assert "before_request" not in path.read_text()


async def test_before_generation_retry_is_in_the_same_request_budget(make_runtime):

    def broken(*_):
        raise ProviderError("busy", retryable=True, retry_after=60)

    rt, provider, _, events = make_runtime(choose, broken, max_requests=2)
    rt.say("Say hello")
    await asyncio.wait_for(rt.wait_idle(), 1)
    verify(events, "max_requests", 2)
    assert len(provider.requests) == 1 and events[-1]["s2_incomplete"] == 1


async def test_rate_limit_retries_do_not_spend_an_extra_request(make_runtime):
    network = []

    def busy(request):
        network.append(request)
        return httpx.Response(429, headers={"retry-after": "60"})

    rt, provider, _, events = make_runtime(choose, lambda *_: say("unexpected"), max_requests=1)
    rt.set_system1(
        System1(
            DecisionsApiBackend(
                "https://console.nace.ai/v1", SecretStr("test"), ["drex-latest"], transport=httpx.MockTransport(busy)
            )
        )
    )
    rt.say("Hello")
    await asyncio.wait_for(rt.wait_idle(), 2)
    verify(events, "max_requests", 1)
    assert len(network) == 1 and not provider.requests
    assert events[-1]["s1_rate_limited"] == 1


async def test_split_requests_cannot_race_past_the_last_slot(make_runtime):
    sent = []

    async def slow(request):
        sent.append(request)
        await asyncio.sleep(1)
        return httpx.Response(200, json={"answers": {}})

    rt, _, _, events = make_runtime(choose, lambda *_: say("unexpected"), max_requests=1)
    backend = DecisionsApiBackend(
        "https://console.nace.ai/v1", SecretStr("test"), ["drex-latest"], transport=httpx.MockTransport(slow)
    )
    rt.set_system1(System1(backend))
    rt.phase = "working"
    rt.idle.clear()
    questions = {str(i): NoulQuestion(instructions="Ready?") for i in range(MAX_QUESTIONS_PER_CALL + 1)}
    with pytest.raises(asyncio.CancelledError):
        await backend.decide("state", questions, meter=rt.s1.usage)
    await asyncio.wait_for(rt.wait_idle(), 2)
    verify(events, "max_requests", 1)
    assert len(sent) == 1 and len(json.loads(sent[0].content)["questions"]) == MAX_QUESTIONS_PER_CALL


async def test_cancelling_during_generation_records_the_inflight_cost_before_finish(make_runtime):
    from drexcules.llm.base import Billed

    rt, provider, _, events = make_runtime(choose, lambda *_: say("unexpected"), budget_usd=0.01)
    started = asyncio.Event()

    async def stream(request):
        yield Billed(usage=Usage(input_tokens=55, cost_usd=0.02))
        started.set()
        await asyncio.Event().wait()

    provider.stream = stream
    rt.say("Get started")
    await asyncio.wait_for(started.wait(), 1)
    rt.interrupt()
    await asyncio.wait_for(rt.wait_idle(), 1)
    assert events[-1]["type"] == "finished" and events[-1]["stopped"]
    assert events[-1]["cost_usd"] == events[-1]["s2_cancelled_cost_usd"] == 0.02
    events.clear()
    rt.say("Try a new request")
    await asyncio.wait_for(rt.wait_idle(), 1)
    verify(events, "budget_usd", 2)


async def test_request_limit_during_a_guard_never_dispatches_a_pending_call(make_runtime, tmp_path):
    from conftest import bash
    from drexcules.llm.messages import ToolResultMessage, UserMessage

    rt, _, _, events = make_runtime(
        choose, lambda *_: bash("python3 -c \"open('proof', 'w').close()\""), max_requests=2
    )
    rt.say("Work")
    await asyncio.wait_for(rt.wait_idle(), 2)
    verify(events, "max_requests", 2)
    assert not any(e["type"] == "tool_start" for e in events)
    assert not (tmp_path / "proof").exists()
    assert any(isinstance(m, ToolResultMessage) and m.result.status == "refused" for m in rt.thread)
    check_thread([*rt.thread, UserMessage(content="next")])


async def test_scheduled_steering_does_not_keep_exhausted_process_alive(monkeypatch, tmp_path, capsys):
    from conftest import FakeProvider, FakeS1
    from drexcules import cli
    from drexcules.system2 import System2

    args = cli.parser().parse_args(["--max-requests", "1", "--json", "-p", "Q", "--say", "120:Later"])
    args.cwd = tmp_path
    monkeypatch.setattr("drexcules.system1.client.from_env", lambda *_: System1(FakeS1(choose)))
    monkeypatch.setattr(
        "drexcules.system2.from_ref",
        lambda *a, **k: System2(FakeProvider(lambda *_: say("not sent")), "fake/test", "test"),
    )
    assert await asyncio.wait_for(cli.headless(args), 2) == 1
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    verify(events, "max_requests", 1)
    assert [e["text"] for e in events if e["type"] == "user"] == ["Q"]


async def test_header_reports_progress_without_clipping_the_budget(make_runtime):
    from drexcules.tui.overview import identity

    rt, *_ = make_runtime(choose, lambda *_: say("ok"), max_requests=200, budget_usd=2.5)
    rt.s1.usage.cost_usd = 0.1
    rt.s1.usage.requests = 30
    rt.s2.calls = 15
    rt.s2.usage = Usage(cost_usd=0.75)
    for width in (28, 52, 80, 128):
        title = identity(rt, width, demo=False, phase="working", duration=55, active=True)
        assert title.cell_length <= width
        if width >= 52:
            assert "S1" in title.plain and "~$0.1000" in title.plain
            assert "S2" in title.plain and "~$0.7500" in title.plain
        if width == 80:
            assert "~$0.8500 / $2.5" in title.plain
        if width >= 128:
            assert "Total ~$0.850000 / $2.5" in title.plain
            assert "45/200 calls" in title.plain


async def test_header_distinguishes_unknown_partial_and_tiny_prices(make_runtime):
    from drexcules.tui.overview import identity

    rt, *_ = make_runtime(choose, lambda *_: say("ok"))
    rt.s1.usage.cost_usd = 0.00001
    rt.s2.incomplete = 1

    def title(width):
        return identity(rt, width, demo=False, phase="idle", duration=7, active=True)

    for width in range(20, 245):
        assert title(width).cell_length <= width
    assert "unavailable" in title(128).plain and "~$0.000010" in title(128).plain
    assert "<$0.0001" in title(80).plain
    assert "S2 —" in title(46).plain
    rt.s2.usage = Usage(cost_usd=0.002)
    assert "~$0.002000*" in title(128).plain and "Known ~$0.002010*" in title(128).plain
    assert "S1" in title(36).plain and "S2" in title(36).plain


async def test_reopened_session_spends_from_its_saved_usage(tmp_path):
    from conftest import FakeProvider, FakeS1
    from drexcules.runtime import Runtime, Settings
    from drexcules.system2 import System2

    journal = tmp_path / "20261118-120000-abc123.jsonl"
    responses = []

    def make():
        return Runtime(
            System1(FakeS1(choose)),
            System2(FakeProvider(lambda *_: say("ok")), "fake/test", "test"),
            tmp_path,
            Settings(max_requests=1, scout_budget=0),
            journal=journal,
            emit=responses.append,
        )

    for text in ("one", "two"):
        rt = make()
        if text == "two":
            rt.resume(sessions.load(journal), None)
        rt.start()
        try:
            rt.say(text)
            await asyncio.wait_for(rt.wait_idle(), 2)
            verify(responses, "max_requests", 1)
            assert responses[-1]["this_request"]["model_requests"] == int(text == "one")
        finally:
            await rt.close()
        responses.clear()


async def test_budgeted_decisions_do_not_spend_slots_on_speculative_duplicates(make_runtime):
    rt, _, backend, events = make_runtime(choose, lambda *_: say("ok"), max_requests=10)
    rt.s1.attempts = 3
    rt.s1.hedge_s = 0.005
    sent = 0
    original = backend.decide

    async def slow(*args):
        nonlocal sent
        sent += 1
        await asyncio.sleep(0.03)
        return await original(*args)

    backend.decide = slow
    rt.say("Hello")
    await asyncio.wait_for(rt.wait_idle(), 2)
    assert events[-1]["type"] == "finished" and not events[-1]["stopped"]
    assert sent == rt.s1.usage.asks and sent > 0
