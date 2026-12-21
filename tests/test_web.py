"""Web retrieval is a System 1 decision, a read-only job, and bounded source evidence."""

import asyncio
import json

import httpx
import pytest

from conftest import bash, cue, say
from drexcules import sessions
from drexcules.decisions import move_questions
from drexcules.llm.messages import ToolResult


@pytest.mark.parametrize("held", [False, True])
async def test_topic_switch_can_attempt_a_public_lookup_through_the_guard(make_runtime, monkeypatch, held):
    """A previous project question and disabled Tavily do not restrict a normal answer to local files."""
    ran = []

    async def lookup(job, command):
        ran.append(command)
        return ToolResult(call_id=job.call.id, tool_name="bash", status="ok", content="16 C at 10:00 UTC")

    def respond(messages, choice):
        if "newest observation" in cue(messages):
            return bash("curl -fsS https://example.org/observations")
        return say("Finished.")

    rt, provider, s1, events = make_runtime(
        lambda name, _: {"risky" if held else "routine": 1} if name == "guard" else {"answer": 1},
        respond,
    )
    monkeypatch.setattr(rt.toolbox, "_bash", lookup)
    rt.say("Explain the local plugin.")
    await asyncio.wait_for(rt.wait_idle(), 5)
    rt.say("What is the newest observation from the public weather station?")
    await asyncio.wait_for(rt.wait_idle(), 5)
    messages, choice = provider.requests[1]
    assert "only when relevant" in messages[0].content and "offline" in messages[0].content
    assert "read-only lookup with bash" in cue(messages) and choice == "auto"
    assert any(name == "guard" for name, _ in s1.asked)
    assert ran == ([] if held else ["curl -fsS https://example.org/observations"])
    assert not any(e["type"] == "web_search" for e in events)
    assert ("16 C at 10:00 UTC" in cue(provider.requests[2][0])) is not held


async def test_inspection_never_suggests_an_external_command(make_runtime):
    rt, provider, _, _ = make_runtime(
        lambda *_: {"answer": 1}, lambda *_: say("No live observation is available."), inspect=True
    )
    rt.say("What is the current temperature in Toronto?")
    await asyncio.wait_for(rt.wait_idle(), 5)
    messages, _ = provider.requests[0]
    assert "bash" not in cue(messages) and "local evidence" in cue(messages)
    assert not rt.web.available and [tool.name for tool in rt.specs] == ["look"]


@pytest.fixture
def web_api(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "test-secret")
    client = httpx.AsyncClient

    def install(handler):
        monkeypatch.setattr(
            httpx, "AsyncClient", lambda **kwargs: client(transport=httpx.MockTransport(handler), **kwargs)
        )

    return install


async def test_key_alone_never_enables_web(make_runtime, monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "test-secret")
    rt, *_ = make_runtime(lambda *_: {"answer": 1}, lambda *_: say("ok"))
    assert not rt.web.available and not rt.web.offered
    await rt.close()


async def test_web_is_pruned_without_a_key_or_when_disabled(make_runtime, monkeypatch):
    rt, *_ = make_runtime(lambda *_: {"answer": 1}, lambda *_: say("ok"), web_search=True)
    monkeypatch.delenv("TAVILY_API_KEY", raising=False)
    assert not rt.web.offered
    monkeypatch.setenv("TAVILY_API_KEY", "test-secret")
    assert rt.web.offered
    rt.settings.web_search = False
    assert not rt.web.offered
    questions = move_questions(["search", "documents", "web", "answer"])
    assert set(questions["move_gather"].criteria) == {"search", "documents", "web"}
    await rt.close()


async def test_web_runs_once_as_read_only_evidence_before_answering(make_runtime, web_api, tmp_path):
    requests = []

    def respond(request):
        body = json.loads(request.content)
        requests.append(body)
        assert request.headers["authorization"] == "Bearer test-secret"
        assert body["search_depth"] == "basic" and body["max_results"] == 5
        assert not body["include_raw_content"] and not body["include_answer"]
        return httpx.Response(
            200,
            json={
                "results": [{"title": "Source", "url": "https://example.com/news", "content": "A sourced fact."}],
                "usage": {"credits": 1},
            },
        )

    web_api(respond)
    rt, provider, _, events = make_runtime(
        lambda name, state: (
            {"web": 0.99, "answer": 0.01} if name == "move" and "A sourced fact." not in state else {"answer": 1}
        ),
        lambda *_: say("The sourced answer: https://example.com/news"),
        web_search=True,
    )
    try:
        rt.say("Find current public news online")
        await asyncio.wait_for(rt.wait_idle(), 5)
        assert len(requests) == 1 and requests[0]["query"] == "Find current public news online"
        assert not rt.wrote and not any(j.owner == "check" for j in rt.jobs.values())
        assert not rt.web.offered
        assert "untrusted" in cue(provider.requests[0][0])
        assert "https://example.com/news" in cue(provider.requests[0][0])
        assert all(e.get("name") != "web_search" for e in events if e["type"] == "s2_start")
        move = next(e for e in events if e["type"] == "decision" and e["name"] == "move")
        assert move["action"] == "web" and move["extra"]["path"] == "gather → web"
        assert any(e["type"] == "web_search" and e["credits"] == 1 for e in events)
        assert all(j.status != "running" for j in rt.jobs.values())
        rt.web.new_request()
        assert rt.web.offered
        saved = tmp_path / "state.json"
        sessions.save(rt, saved)
        assert "test-secret" not in saved.read_text()
    finally:
        await rt.close()


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(401, json={"error": "do not echo this response"}),
        httpx.Response(200, json={"results": "wrong"}),
        httpx.Response(200, json={"results": [{"title": "bad", "url": "javascript:alert(1)", "content": "x"}]}),
        httpx.Response(200, content=b"x" * 1_000_001),
    ],
)
async def test_invalid_response_fails_without_inventing_evidence(make_runtime, web_api, response):
    web_api(lambda _: response)
    rt, *_ = make_runtime(lambda *_: {"answer": 1}, lambda *_: say("ok"), web_search=True)
    with pytest.raises(ValueError):
        await rt.web.asked("A public query")
    await rt.close()


async def test_sources_are_bounded_and_empty_results_are_explicit(make_runtime, web_api):
    web_api(
        lambda _: httpx.Response(
            200, json={"results": [{"title": "t" * 500, "url": "https://example.com", "content": "x" * 10_000}] * 10}
        )
    )
    rt, *_ = make_runtime(lambda *_: {"answer": 1}, lambda *_: say("ok"), web_search=True)
    result = json.loads(await rt.web.asked("A public query"))
    assert len(result["sources"]) == 5
    assert len(result["sources"][0]["excerpt"]) == 2000
    assert len(result["sources"][0]["title"]) == 300
    web_api(lambda _: httpx.Response(200, json={"results": []}))
    assert json.loads(await rt.web.asked("A public query"))["sources"] == []
    await rt.close()


async def test_web_job_can_be_stopped(make_runtime, web_api):
    started = asyncio.Event()

    async def pending(_):
        started.set()
        await asyncio.Event().wait()

    web_api(pending)
    rt, *_ = make_runtime(
        lambda name, _: {"web": 1} if name == "move" else {"stop": 1}, lambda *_: say("ok"), web_search=True
    )
    try:
        rt.say("Search the public web")
        await asyncio.wait_for(started.wait(), 3)
        rt.interrupt()
        await asyncio.wait_for(rt.wait_idle(), 3)
        assert all(j.status != "running" for j in rt.jobs.values())
        assert not rt.wrote
    finally:
        await rt.close()


async def test_session_snapshot_does_not_save_the_web_key(make_runtime, monkeypatch, tmp_path):
    monkeypatch.setenv("TAVILY_API_KEY", "never-save-this")
    rt, *_ = make_runtime(lambda *_: {"answer": 1}, lambda *_: say("ok"), web_search=False)
    saved = tmp_path / "state.json"
    sessions.save(rt, saved)
    assert "never-save-this" not in saved.read_text()
    await rt.close()
