"""The actual decision transport, with no network or credentials."""

import asyncio
import json
import tomllib
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from conftest import bash, check_thread, say
from drexcules.llm import catalog
from drexcules.names import USER_AGENT
from drexcules.system1.client import System1
from drexcules.system1.protocol import MAX_QUESTIONS_PER_CALL, ChoiceQuestion, DecisionsApiBackend, NoulQuestion


async def test_every_batch_and_retry_identifies_the_installed_harness():
    project = tomllib.loads((Path(__file__).parents[1] / "pyproject.toml").read_text())["project"]
    expected = f"{project['name']}/{project['version']}"
    requests = []

    def reply(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if len(requests) == 1:
            return httpx.Response(429, headers={"retry-after": "0"})
        questions = json.loads(request.content)["questions"]
        return httpx.Response(200, json={"answers": {k: {"type": "noul", "noul": 0.9} for k in questions}})

    backend = DecisionsApiBackend(
        "https://console.nace.ai/v1", SecretStr("fake"), ["drex-latest"], transport=httpx.MockTransport(reply)
    )
    questions = {str(i): NoulQuestion(instructions="Relevant?") for i in range(MAX_QUESTIONS_PER_CALL + 1)}
    result = await backend.decide("test", questions)
    assert result.answers.keys() == questions.keys()
    assert len(requests) == 3
    for request in requests:
        assert request.headers["X-Nace-Client"] == request.headers["User-Agent"] == expected
        assert len(expected) <= 64


def backend_for(handler):
    return DecisionsApiBackend(
        "https://console.nace.ai/v1", SecretStr("private-test"), ["drex-latest"], transport=httpx.MockTransport(handler)
    )


@pytest.mark.parametrize("base", ["https://test.invalid/", "https://test.invalid/v1/", "https://test.invalid/v1"])
async def test_console_listing_uses_the_same_api_root_and_headers(monkeypatch, base):
    sent = []

    async def get(url, headers, params, parse):
        sent.append((url, headers))
        return parse({"models": [{"name": "drex-latest"}]})

    monkeypatch.setattr(catalog, "_get", get)
    assert await catalog.system1_models({"DREX_API_KEY": "fake", "DREX_BASE_URL": base}) == [("drex-latest", "")]
    assert sent == [
        (
            "https://test.invalid/v1/models",
            {
                "Authorization": "Bearer fake",
                "X-Nace-Client": USER_AGENT,
                "User-Agent": USER_AGENT,
            },
        )
    ]


async def test_no_hedges_or_retries_on_rejected_credentials():
    requests = []

    def rejected(request):
        requests.append(request)
        return httpx.Response(401, json={"message": "private-test"})

    client = System1(backend_for(rejected))
    result = await client.ask("hi", {"valid": NoulQuestion(instructions="OK?")})
    assert not result.answers and "401" in result.error and "private-test" not in result.error
    assert len(requests) == 1 and client.usage.failed == 1
    await client.aclose()


async def test_first_valid_result_wins_and_pending_tasks_are_drained():
    requests, cancelled = [], []

    async def answer(request):
        requests.append(request)
        if len(requests) == 1:
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.append(request)
        if len(requests) == 2:
            return httpx.Response(200, json={"answers": {}})
        return httpx.Response(200, json={"answers": {"q": {"type": "noul", "noul": 0.7}}})

    client = System1(backend_for(answer), hedge_s=0.01)
    result = await client.ask("hi", {"q": NoulQuestion(instructions="OK?")})
    assert result.answers["q"].noul == 0.7 and client.usage.asks == 1
    assert cancelled == [requests[0]]
    await client.aclose()


@pytest.mark.parametrize(
    "bad",
    [
        {"type": "choice", "choice": "other", "probabilities": {"other": 1}},
        {"type": "choice", "choice": "routine", "probabilities": {"risky": -0.2, "routine": 1.2}},
        {"type": "choice", "choice": "routine", "probabilities": {"routine": 1, "risky": 0.7}},
        {"type": "choice", "choice": "routine", "probabilities": {"other": 0.9}},
        {"type": "noul", "noul": 0.5},
        None,
    ],
)
async def test_unusable_decisions_never_reach_the_runtime(bad):
    def respond(request):
        return httpx.Response(200, json={"answers": {"q": bad} if bad else {}})

    client = System1(backend_for(respond), attempts=1)
    result = await client.ask(
        "hi", {"q": ChoiceQuestion(instructions="OK?", criteria={"routine": "yes", "risky": "no"})}
    )
    assert result.error and result.answers == {}
    await client.aclose()


@pytest.mark.parametrize("guard", [None, {"routine": 0.1}, {"risky": 1.0}])
async def test_an_unavailable_or_incomplete_guard_cannot_authorize_a_command(make_runtime, tmp_path, guard):
    def rule(name, state):
        if name == "guard":
            return guard
        if name == "move":
            return {"done": 1} if "held" in state else {"run": 1}
        return {"yes": 0}

    # A generated command can only run if its guard returns a usable answer.
    replies = iter([bash('python3 -c "print(42)"'), say("The command did not run.")])
    rt, provider, _, events = make_runtime(rule, lambda *_: next(replies))
    rt.say("Print the result.")
    await asyncio.wait_for(rt.wait_idle(), 5)
    assert any(e["type"] == "tool_done" and e["status"] == "refused" for e in events)
    assert not any(e["type"] == "tool_output" for e in events)
    assert len(provider.requests) == 2
    check_thread(provider.requests[1][0])


async def test_chat_and_decision_catalogues_do_not_overwrite_each_other(monkeypatch):
    seen = []
    url = "https://router.invalid/models"

    async def get(self, address, *, params):
        seen.append(params)
        kind = params.get("output_modalities", "chat")
        return httpx.Response(200, json={"kind": kind}, request=httpx.Request("GET", address))

    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    for token in ("A", "B"):
        for _ in range(2):
            for kind in ("chat", "decisions"):
                params = {} if kind == "chat" else {"output_modalities": kind}
                listed = await catalog._get(url, {"Authorization": token}, params, lambda body: [(body["kind"], "")])
                assert listed == [(kind, "")]
    assert len(seen) == 4


async def test_meter_counts_split_transport_attempts_and_retry_without_double_billing():
    seen = []

    async def respond(request):
        parts = json.loads(request.content)["questions"]
        seen.append(len(parts))
        if len(seen) == 1:
            return httpx.Response(429, headers={"retry-after": "0"})
        return httpx.Response(
            200,
            json={
                "answers": {k: {"type": "noul", "noul": 0.7} for k in parts},
                "usage": {"input_tokens": 110, "output_tokens": len(parts), "cost": 0.001},
            },
        )

    client = System1(backend_for(respond))
    qs = {f"q{i}": NoulQuestion(instructions="Ready?") for i in range(MAX_QUESTIONS_PER_CALL + 1)}
    result = await client.ask("hi", qs)
    await client.aclose()
    assert len(result.answers) == len(qs)
    usage = client.usage
    assert usage.requests == len(seen) == 3 and usage.asks == 1
    assert usage.rate_limited == 1 and usage.questions == sum(seen)
    assert usage.input_tokens == 220 and usage.output_tokens == len(qs)
    assert usage.cost_usd == pytest.approx(0.002) and usage.unreported == 0


async def test_losing_hedge_still_counts_as_a_request():
    first = asyncio.Event()

    async def respond(request):
        if not first.is_set():
            first.set()
            await asyncio.Event().wait()
        return httpx.Response(
            200,
            json={
                "answers": {"go": {"type": "noul", "noul": 0.77}},
                "usage": {"input_tokens": 55},
            },
        )

    client = System1(backend_for(respond), hedge_s=0.05)
    await client.ask("hi", {"go": NoulQuestion(instructions="Ready?")})
    await client.aclose()
    usage = client.usage
    assert usage.requests == 2 and usage.asks == 1
    assert usage.unreported == 1 and usage.input_tokens == 55


async def test_malformed_decision_still_costs_what_the_api_reported():
    async def respond(request):
        return httpx.Response(
            200,
            json={
                "answers": {"go": {"type": "not-an-answer"}},
                "usage": {"input_tokens": 800, "cost": 0.0002},
            },
        )

    client = System1(backend_for(respond), attempts=1)
    result = await client.ask("hi", {"go": NoulQuestion(instructions="Ready?")})
    await client.aclose()
    usage = client.usage
    assert result.error and usage.failed == 1
    assert usage.requests == 1 and usage.asks == 0
    assert usage.input_tokens == 800 and usage.cost_usd == 0.0002


@pytest.mark.parametrize("status", [429, 529])
async def test_busy_endpoint_does_not_multiply_retries_or_hedge(status, monkeypatch):
    from drexcules.system1 import protocol

    monkeypatch.setattr(protocol, "PACE_S", 0.001)
    sent = []

    async def busy(request):
        sent.append(request)
        return httpx.Response(status, headers={"retry-after": "0.05"})

    client = System1(backend_for(busy), hedge_s=0.01, timeout_s=1)
    result = await client.ask("hi", {"go": NoulQuestion(instructions="Go?")})
    await client.aclose()
    assert not result.answers and str(status) in result.error
    assert len(sent) == client.usage.rate_limited == protocol.MAX_RETRIES + 1
    assert client.usage.failed == 1 and not client.usage.unreported


async def test_recovery_waits_for_retry_after_without_sending_a_hedge():
    clock = asyncio.get_running_loop().time
    sent = []

    async def respond(request):
        sent.append(clock())
        if len(sent) == 1:
            return httpx.Response(429, headers={"retry-after": "0.1"})
        return httpx.Response(
            200, json={"answers": {"go": {"type": "noul", "noul": 0.91}}, "usage": {"input_tokens": 92}}
        )

    client = System1(backend_for(respond), hedge_s=0.01, timeout_s=1)
    result = await client.ask("hi", {"go": NoulQuestion(instructions="Go?")})
    await client.aclose()
    assert result.answers["go"].noul == 0.91 and len(sent) == 2
    assert sent[1] - sent[0] >= 0.09
    assert client.usage.requests == 2 and client.usage.asks == client.usage.rate_limited == 1


async def test_server_backoff_applies_to_other_batches_using_the_same_endpoint():
    clock = asyncio.get_running_loop().time
    sent = []
    busy = asyncio.Event()

    async def respond(request):
        sent.append(clock())
        if len(sent) == 1:
            busy.set()
            return httpx.Response(429, headers={"retry-after": "0.1"})
        return httpx.Response(
            200, json={"answers": {"ok": {"type": "noul", "noul": 0.77}}, "usage": {"input_tokens": 8}}
        )

    client = System1(backend_for(respond), hedge_s=0.01, timeout_s=1)
    questions = {"ok": NoulQuestion(instructions="Ready?")}
    first = asyncio.create_task(client.ask("a", questions))
    await asyncio.wait_for(busy.wait(), 1)
    results = await asyncio.gather(first, client.ask("b", questions))
    await client.aclose()
    assert all(result.answers["ok"].noul == 0.77 for result in results)
    assert len(sent) == 3 and sent[1] - sent[0] >= 0.09
    assert client.usage.requests == 3 and client.usage.asks == 2


@pytest.mark.parametrize(
    ("model", "price", "charge", "partial"),
    [
        ("drex-latest", "", 0.035, 0),
        ("drex-latest", "0.065", 0.065, 0),
        ("drex-latest", "0", 0, 0),
        ("decisions:other", "", 0, 1),
        ("decisions:other", "0.22", 0.22, 0),
    ],
)
async def test_uses_endpoint_rate_only_when_usage_has_no_charge(model, price, charge, partial):
    from drexcules.system1.client import from_env

    env = {"DREX_API_KEY": "test", "OPENROUTER_API_KEY": "test", "DREXCULES_S1_PRICE": price}
    client = from_env(model, env)

    def reply(request):
        return httpx.Response(
            200,
            json={
                "answers": {"q": {"type": "noul", "noul": 0.6}},
                "usage": {"input_tokens": 1_000_000, "output_tokens": 500_000},
            },
        )

    client.backend._transport = httpx.MockTransport(reply)
    await client.ask("sample", {"q": NoulQuestion(instructions="Done?")})
    await client.aclose()
    assert client.usage.input_tokens == 1_000_000
    assert client.usage.output_tokens == 500_000
    assert client.usage.cost_usd == pytest.approx(charge)
    assert client.usage.unreported == partial


@pytest.mark.parametrize("delay", ["60", "Wed, 01 Jan 2098 00:00:00 GMT"])
async def test_capping_one_wait_does_not_shorten_the_shared_retry_window(delay, monkeypatch):
    from drexcules.system1 import protocol

    monkeypatch.setattr(protocol, "RETRY_LONGEST_S", 0.02)
    monkeypatch.setattr(protocol, "PACED_S", 0.001)
    sent = []

    async def busy(request):
        sent.append(request)
        return httpx.Response(429, headers={"retry-after": delay})

    backend = backend_for(busy)
    client = System1(backend, timeout_s=1, hedge_s=0.1)
    questions = {"ok": NoulQuestion(instructions="Ready?")}
    first = await client.ask("a", questions)
    second = await client.ask("b", questions)
    await client.aclose()
    assert "retry window" in first.error and "retry window" in second.error
    assert backend.backoff_s > 58 and backend.pacing
    assert len(sent) == client.usage.requests == client.usage.rate_limited == 1
    assert not client.usage.unreported and client.usage.failed == 2


async def test_cancelled_searches_cannot_reserve_slots_during_a_rate_limit():
    """A batch that times out before the server reopens should not delay the next move."""
    sent = []

    async def busy(request):
        sent.append(request)
        return httpx.Response(429, headers={"retry-after": "15"})

    backend = backend_for(busy)
    client = System1(backend, timeout_s=0.05, hedge_s=0.01)
    ask = {"ok": NoulQuestion(instructions="Ready?")}
    reply = await client.ask("a", ask)
    assert "deadline" in reply.error
    pending = [asyncio.create_task(backend.pace()) for _ in range(100)]
    await asyncio.sleep(0)
    assert not any(p.done() for p in pending)
    for p in pending:
        p.cancel()
    await asyncio.gather(*pending, return_exceptions=True)
    await client.aclose()
    assert backend._next_request == 0
    assert len(sent) == client.usage.requests == 1


async def test_rejected_hedge_cannot_discard_an_in_flight_success():
    sent = []
    second = asyncio.Event()

    async def respond(request):
        sent.append(request)
        if len(sent) == 1:
            await second.wait()
            await asyncio.sleep(0.02)
            return httpx.Response(
                200, json={"answers": {"go": {"type": "noul", "noul": 0.9}}, "usage": {"input_tokens": 48}}
            )
        second.set()
        return httpx.Response(429, headers={"retry-after": "60"})

    s1 = System1(backend_for(respond), hedge_s=0.01, timeout_s=2)
    result = await s1.ask("now?", {"go": NoulQuestion(instructions="Proceed?")})
    await s1.aclose()
    assert result.answers["go"].noul == 0.9
    assert s1.usage.asks == s1.usage.rate_limited == 1
    assert len(sent) == s1.usage.requests == 2
    assert not s1.usage.failed and not s1.usage.unreported
