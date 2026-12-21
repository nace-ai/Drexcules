"""Exercise the real provider adapters over deterministic HTTP streams."""

import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from drexcules.llm.base import retry_after
from drexcules.llm.messages import UserMessage
from drexcules.system2 import from_ref

RESPONSES = "openai/gpt-5.5"
MESSAGES = "anthropic/claude-sonnet-5-5"
CHAT = "openrouter/deepseek/deepseek-v4.1-flash-1017"
REFS = (RESPONSES, MESSAGES, CHAT)
KEY = "local-placeholder-not-an-api-key"
QUESTION = [UserMessage(content="ping")]


def adapter(ref, handler):
    env = {family + "_API_KEY": KEY for family in ("ANTHROPIC", "OPENAI", "OPENROUTER")}
    s2 = from_ref(ref, env)
    s2.provider._transport = httpx.MockTransport(handler)
    return s2


def stream(*events):
    text = "".join(
        "data: " + (e if isinstance(e, str) else json.dumps(e, ensure_ascii=False)) + "\r\n\r\n" for e in events
    )
    return httpx.Response(200, text=text, headers={"content-type": "text/event-stream"})


def success(ref, text="ready"):
    if ref == RESPONSES:
        return stream(
            {"type": "response.output_text.delta", "delta": text},
            {
                "type": "response.completed",
                "response": {
                    "status": "completed",
                    "usage": {"input_tokens": 12, "output_tokens": 7, "input_tokens_details": {"cached_tokens": 5}},
                    "output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}],
                },
            },
        )
    if ref == MESSAGES:
        return stream(
            {"type": "message_start", "message": {"usage": {"input_tokens": 7, "cache_read_input_tokens": 5}}},
            {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": text}},
            {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 7}},
            {"type": "message_stop"},
        )
    return stream(
        {"choices": [{"delta": {"content": text}, "finish_reason": "stop"}]},
        {
            "choices": [],
            "usage": {
                "prompt_tokens": 12,
                "completion_tokens": 7,
                "prompt_tokens_details": {"cached_tokens": 5},
                "cost": 0.00008,
            },
        },
        "[DONE]",
    )


@pytest.mark.parametrize(
    "byok, gateway, upstream, total, incomplete",
    [
        (True, 0, 0.004, 0.004, 0),
        (True, 0.0002, 0.004, 0.0042, 0),
        (False, 0.004, 0.003, 0.004, 0),
        (False, 0, None, 0, 0),
        (True, 0.0002, None, 0.0002, 1),
        (True, None, "0.004", 0.004, 1),
        (True, 0, "NaN", 0, 1),
        (False, None, None, 0, 1),
    ],
)
async def test_openrouter_counts_each_bill_once(byok, gateway, upstream, total, incomplete):
    usage = {
        "prompt_tokens": 120,
        "completion_tokens": 20,
        "cost": gateway,
        "is_byok": byok,
        "cost_details": {"upstream_inference_cost": upstream},
    }
    s2 = adapter(
        CHAT,
        lambda _: stream(
            {"choices": [{"delta": {"content": "ok"}, "finish_reason": "stop"}]},
            {"choices": [], "usage": usage},
            "[DONE]",
        ),
    )
    reply = await s2.generate(QUESTION, [], "auto")
    assert reply.usage.cost_usd == s2.usage.cost_usd == pytest.approx(total)
    assert (s2.calls, s2.incomplete, s2.usage.input_tokens) == (1, incomplete, 120)


@pytest.mark.parametrize("ref", REFS)
async def test_one_retry_budget_tracks_every_request_on_persistent_overload(monkeypatch, ref):
    wait = AsyncMock()
    monkeypatch.setattr(asyncio, "sleep", wait)
    sent = []

    def busy(request):
        sent.append(request)
        return httpx.Response(429, text="busy")

    s2 = adapter(ref, busy)
    msg = await s2.generate(QUESTION, [], "auto")
    assert msg.stop == "error" and "429" in msg.error
    assert s2.calls == len(sent) == 3
    assert s2.incomplete == 3
    assert [c.args[0] for c in wait.call_args_list] == [2, 8]


@pytest.mark.parametrize("ref", REFS)
async def test_recovery_preserves_body_and_uses_server_retry_delay(monkeypatch, ref):
    wait = AsyncMock()
    monkeypatch.setattr(asyncio, "sleep", wait)
    sent = []
    text = "first\u2028second\u0085third"

    def handler(request):
        sent.append(request.content)
        if len(sent) == 1:
            return httpx.Response(503, headers={"retry-after": "3.25"})
        return success(ref, text)

    seen = []
    s2 = adapter(ref, handler)
    msg = await s2.generate(QUESTION, [], "auto", seen.append)
    assert msg.text == "".join(seen) == text
    assert sent[0] == sent[1] and s2.calls == 2
    wait.assert_awaited_once_with(3.25)
    assert (s2.usage.input_tokens, s2.usage.output_tokens, s2.usage.cache_read_tokens) == (12, 7, 5)


@pytest.mark.parametrize("ref", REFS)
@pytest.mark.parametrize("status", [401, 429])
async def test_credentials_and_long_backoff_never_retried_or_echoed(ref, status):
    def handler(request):
        return httpx.Response(status, headers={"Retry-After": "600"}, text=f"Rejected {KEY}")

    s2 = adapter(ref, handler)
    msg = await s2.generate(QUESTION, [], "none")
    assert msg.stop == "error" and KEY not in msg.error and "[redacted]" in msg.error
    assert ("retry after 600s" in msg.error) == (status == 429)
    assert s2.calls == 1


def test_retry_after_dates_and_invalid_values(monkeypatch):
    monkeypatch.setattr("drexcules.llm.base.time.time", lambda: 100)
    assert retry_after("Thu, 01 Jan 1970 00:02:00 GMT") == 20
    assert retry_after("Thu, 01 Jan 1970 00:01:00 GMT") == 0
    for bad in (-1, "nan", "inf", "monkey", None, ""):
        assert retry_after(str(bad) if bad is not None else None) is None


async def test_recovery_and_response_shape_share_the_same_budget(monkeypatch):
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    attempts = iter([httpx.Response(503), success(CHAT, ""), success(CHAT, "")])
    s2 = adapter(CHAT, lambda _: next(attempts))
    msg = await s2.generate(QUESTION, [], "none")
    assert msg.text == "" and s2.calls == 3
    assert s2.usage.input_tokens == 24 and s2.usage.cost_usd == pytest.approx(0.00016)


@pytest.mark.parametrize("ref", REFS)
async def test_cancel_during_backoff_does_not_spend_another_request(ref, monkeypatch):
    waiting = asyncio.Event()

    async def wait(_):
        waiting.set()
        await asyncio.Event().wait()

    monkeypatch.setattr(asyncio, "sleep", wait)
    s2 = adapter(ref, lambda _: httpx.Response(503))
    task = asyncio.create_task(s2.generate(QUESTION, [], "auto"))
    await asyncio.wait_for(waiting.wait(), 1)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert s2.calls == 1 and s2.incomplete == 1


@pytest.mark.parametrize("ref", REFS)
async def test_no_hidden_attempts_with_zero_retry_budget(ref):
    seen = []

    def handler(request):
        seen.append(request)
        raise httpx.ConnectTimeout("not reached")

    s2 = adapter(ref, handler)
    msg = await s2.generate(QUESTION, [], "auto", retries=0)
    assert msg.stop == "error" and "ConnectTimeout" in msg.error
    assert len(seen) == s2.calls == 1


@pytest.mark.parametrize("ref", REFS)
async def test_usage_survives_an_interrupted_stream_but_partial_work_does_not(ref, monkeypatch):
    monkeypatch.setattr(asyncio, "sleep", AsyncMock())
    interrupted = {
        MESSAGES: stream(
            {"type": "message_start", "message": {"usage": {"input_tokens": 4, "output_tokens": 1}}},
            {
                "type": "content_block_start",
                "index": 0,
                "content_block": {"id": "abc", "type": "tool_use", "name": "write", "input": {"path": "unused"}},
            },
            {"type": "message_delta", "usage": {"output_tokens": 3}},
        ),
        RESPONSES: stream(
            {
                "type": "response.output_item.done",
                "item": {"type": "function_call", "name": "write", "call_id": "abc", "arguments": "{}"},
            },
            {
                "type": "response.failed",
                "response": {
                    "usage": {"input_tokens": 4, "output_tokens": 3},
                    "error": {"message": "interrupted", "code": "server_error"},
                },
            },
        ),
        CHAT: stream(
            {
                "choices": [
                    {
                        "delta": {
                            "tool_calls": [{"index": 0, "id": "abc", "function": {"name": "write", "arguments": "{}"}}]
                        }
                    }
                ]
            },
            {"choices": [], "usage": {"prompt_tokens": 4, "completion_tokens": 3}},
        ),
    }
    attempts = iter([interrupted[ref], success(ref)])
    s2 = adapter(ref, lambda _: next(attempts))
    reply = await s2.generate(QUESTION, [], "auto")
    assert reply.text == "ready" and not reply.tool_calls and s2.calls == 2
    assert (s2.usage.input_tokens, s2.usage.output_tokens) == (16, 10)
    assert s2.incomplete == 1


def function(status="completed"):
    return {"type": "function_call", "call_id": "a", "name": "look", "arguments": '{"what":"lib.py"}', "status": status}


@pytest.mark.parametrize("with_final_list", [True, False])
async def test_responses_replays_a_completed_call_and_reasoning_once_to_the_same_model(with_final_list):
    from drexcules.llm.openai_responses import wire_input

    reasoning = {
        "type": "reasoning",
        "encrypted_content": "opaque",
        "summary": [{"type": "summary_text", "text": "Checking."}],
    }
    items = [reasoning, function()]
    terminal = {
        "status": "completed",
        "usage": {"input_tokens": 1, "output_tokens": 6, "output_tokens_details": {"reasoning_tokens": 4}},
    }
    if with_final_list:
        terminal["output"] = items
    response = stream(
        {"type": "response.reasoning_summary_text.delta", "delta": "Checking."},
        *({"type": "response.output_item.done", "item": item} for item in items),
        {"type": "response.completed", "response": terminal},
    )
    seen = []
    s2 = adapter(RESPONSES, lambda _: response)
    reply = await s2.generate(QUESTION, [], "auto", on_reasoning=seen.append)
    assert seen == ["Checking."] and reply.stop == "tool_calls"
    assert len(reply.tool_calls) == 1 and reply.tool_calls[0].arguments == {"what": "lib.py"}
    assert reply.usage.reasoning_tokens == 4
    assert [x["type"] for x in wire_input([reply], RESPONSES)[1]] == ["reasoning", "function_call"]
    assert "opaque" not in str(wire_input([reply], "other"))


@pytest.mark.parametrize("status,expected", [("completed", "tool_calls"), ("incomplete", "length")])
async def test_responses_honors_the_terminal_event_for_an_otherwise_parseable_call(status, expected):
    reply_body = {"output": [function()]}
    if status == "incomplete":
        reply_body["incomplete_details"] = {"reason": "max_output_tokens"}
    s2 = adapter(RESPONSES, lambda _: stream({"type": "response." + status, "response": reply_body}))
    reply = await s2.generate(QUESTION, [], "auto")
    assert reply.stop == expected and bool(reply.tool_calls) == (status == "completed")


async def test_an_unfinished_function_item_does_not_execute_or_disappear():
    s2 = adapter(
        RESPONSES, lambda _: stream({"type": "response.completed", "response": {"output": [function("incomplete")]}})
    )
    reply = await s2.generate(QUESTION, [], "auto")
    assert not reply.tool_calls and reply.invalid_tool_calls[0].error == "unfinished call"


@pytest.mark.parametrize("ref", REFS)
@pytest.mark.parametrize("data", ["null", "[]", "{...}"])
async def test_invalid_stream_data_stops_cleanly_without_replaying_a_request(ref, data):
    s2 = adapter(ref, lambda request: stream(data))
    message = await s2.generate(QUESTION, [], "auto")
    assert message.stop == "error" and "JSON" in message.error and s2.calls == 1


@pytest.mark.parametrize("ref", REFS)
async def test_redact_errors_after_stream_begins(ref):
    failure = {"type": "error", "error": {"message": f"rejected {KEY}"}, "message": f"rejected {KEY}"}
    s2 = adapter(ref, lambda request: stream(failure))
    message = await s2.generate(QUESTION, [], "auto")
    assert message.stop == "error" and KEY not in message.error and "[redacted]" in message.error
    assert s2.calls == 1


@pytest.mark.parametrize("ref", [MESSAGES, CHAT])
async def test_truncated_batch_never_runs_even_a_complete_first_call(ref):
    first = {"id": "a", "name": "edit", "input": {"path": "file"}}
    if ref == MESSAGES:
        events = [
            {"type": "content_block_start", "index": 0, "content_block": {"type": "tool_use", **first}},
            {"type": "message_delta", "delta": {"stop_reason": "max_tokens"}, "usage": {"output_tokens": 100}},
            {"type": "message_stop"},
        ]
    else:
        call = {"index": 0, "id": "a", "function": {"name": "edit", "arguments": json.dumps(first["input"])}}
        events = [
            {
                "choices": [{"delta": {"tool_calls": [call]}, "finish_reason": "length"}],
                "usage": {"completion_tokens": 100},
            },
            "[DONE]",
        ]
    s2 = adapter(ref, lambda request: stream(*events))
    message = await s2.generate(QUESTION, [], "auto")
    assert message.stop == "length" and not message.tool_calls and not message.invalid_tool_calls
    assert s2.calls == 1 and s2.usage.output_tokens == 100
