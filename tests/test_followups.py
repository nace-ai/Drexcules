"""New instructions should guide the next mechanical actions, including in the middle of work."""

import asyncio

import pytest

from conftest import bash, check_thread, cue, say


@pytest.mark.parametrize("action", ["fold", "steer"])
async def test_a_correction_aims_system1_at_the_new_file_before_another_generation(make_runtime, tmp_path, action):
    (tmp_path / "first.py").write_text("RATE = 35\n")
    (tmp_path / "other.py").write_text("FIXED_RATE = 47\n")

    def rule(name, state):
        if name == "floor":
            return {action: 1}
        if name == "move":
            return {"done" if "Answer 47" in state else "answer": 1}
        return {"yes": 0}

    rt, provider, s1, _ = make_runtime(
        rule,
        lambda messages, _: say("Answer 47" if "FIXED_RATE = 47" in cue(messages) else "Answer 35"),
        delay=0.12,
        scout_budget=3000,
    )
    rt.say("Look up RATE in first.py.")
    await asyncio.wait_for(provider.started.wait(), 3)
    assert "FIXED_RATE" not in cue(provider.requests[0][0])
    rt.search.searched = True
    rt.say("Check FIXED_RATE in other.py instead.")
    await asyncio.wait_for(rt.wait_idle(), 4)
    assert "other.py" in rt.request and not rt.search.searched
    assert ("first.py" in rt.request) == (action == "fold")
    assert len(provider.requests) == 2
    check_thread(provider.requests[-1][0])
    assert "FIXED_RATE = 47" in cue(provider.requests[-1][0])
    assert any("FIXED_RATE = 47" in state for name, state in s1.asked if name == "move")


async def test_answering_a_clarifying_question_reopens_the_named_location(make_runtime, tmp_path):
    (tmp_path / "a.py").write_text("def amount(): return 0\n")
    (tmp_path / "b.py").write_text("def size(): return 271\n")
    replies = iter([bash("echo ambiguous"), say("Which function?"), say("271")])

    def rule(name, state):
        if name == "move":
            if "271" in state and "just written to the user" in state:
                return {"done": 1}
            if "b.py" in state:
                return {"answer": 1}
            return {"ask" if "ambiguous" in state else "run": 1}
        return {"yes": float(name == "asks")}

    rt, provider, _, _ = make_runtime(rule, lambda *_: next(replies), scout_budget=3000)
    rt.say("Compare against a.py.")
    await asyncio.wait_for(rt.wait_idle(), 4)
    assert rt.phase == "asking"
    rt.say("Use size in b.py.")
    await asyncio.wait_for(rt.wait_idle(), 4)
    assert "Compare" in rt.request and "size in b.py" in rt.request
    assert "def size(): return 271" in cue(provider.requests[-1][0])
    check_thread(provider.requests[-1][0])


async def test_tools_expand_when_a_later_request_introduces_tables(make_runtime, tmp_path):
    def rule(name, state):
        if name == "move":
            return {"done" if "just written to the user" in state else "answer": 1}
        return {"yes": 0}

    rt, *_ = make_runtime(rule, lambda *_: say("Okay."))
    rt.say("Start a coding session.")
    await asyncio.wait_for(rt.wait_idle(), 3)
    assert "sql" not in {s.name for s in rt.specs}
    (tmp_path / "rates.csv").write_text("rate\n42\n")
    rt.say("Check the rates in rates.csv.")
    await asyncio.wait_for(rt.wait_idle(), 3)
    assert {"read", "sql"} <= {s.name for s in rt.specs}
    assert rt.documents.folder == tmp_path and rt.toolbox.folder == tmp_path
