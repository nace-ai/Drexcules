"""Forgetting: past a prompt size, old reasoning and the outputs System 1 is sure are spent leave System 2's thread;
everything else stays word for word, and the thread stays valid."""

from __future__ import annotations

import asyncio

from conftest import check_thread
from drexcules.abilities import forget
from drexcules.ids import new_id
from drexcules.llm.messages import AssistantMessage, ToolCall, ToolResult, ToolResultMessage, Usage, UserMessage

LONG = "\n".join(f"line {i} of a long output" for i in range(200))  # ~5,000 characters


def step(name: str, target: str, output: str, reasoning: str = "thinking it over") -> list:
    key = "command" if name == "bash" else "path"
    call = ToolCall(id=new_id(), name=name, arguments={key: target})
    return [
        AssistantMessage(
            text=f"I run {target}", reasoning=reasoning, reasoning_blocks=[{"type": "thinking"}], tool_calls=[call]
        ),
        ToolResultMessage(result=ToolResult(call_id=call.id, tool_name=name, status="ok", content=output)),
    ]


def a_thread() -> list:
    thread: list = [UserMessage(content="fix the parser")]
    thread += step("read", "parser.py", LONG)  # step 1: read, then changed at step 3
    thread += step(
        "bash", "pytest -q", LONG + '\n\n[callosum] The user wrote while you were working: "also fix the lexer"'
    )
    thread += step("edit", "parser.py", "edited")
    thread += step("bash", "pytest -q", LONG)  # step 4: the same call as step 2
    thread += step("bash", "ls", "a.py\nb.py")  # short: never a candidate
    for i in range(forget.KEEP_STEPS):  # the latest steps: never candidates
        thread += step("bash", f"echo {i}", LONG)
    return thread


def test_candidates_are_old_long_outputs_with_what_came_later():
    cards = forget.candidates(a_thread())
    assert [(c.step, c.call.name) for c in cards] == [(1, "read"), (2, "bash"), (4, "bash")]
    assert cards[0].later == "The agent changed this file at step 3"
    assert cards[1].later == "The agent made the same call again at step 4"
    assert cards[2].later == ""
    assert "[callosum]" not in cards[1].body  # the harness's note is not the tool's output


def test_put_away_keeps_notes_and_the_unsure_and_the_thread_valid():
    thread = a_thread()
    cards = forget.candidates(thread)
    cards[0].p, cards[1].p, cards[2].p = 0.9, 0.1, None  # needed; spent; System 1 gave no answer
    out, saved = forget.put_away(thread, cards, sure=0.5)
    assert out[cards[0].at] is thread[cards[0].at] and out[cards[2].at] is thread[cards[2].at]
    content = out[cards[1].at].result.content
    assert content.startswith(forget.MARK) and "line 199 of a long output" in content and "line 5 of" not in content
    assert content.endswith('[callosum] The user wrote while you were working: "also fix the lexer"')
    assert saved > 4000 and len(out) == len(thread)
    check_thread([*out, UserMessage(content="go on")])
    assert not forget.candidates(out)[1:2] or forget.candidates(out)[1].step != 2  # not judged a second time

    cards[1].p = 0.6  # unsure it is spent: it stays
    assert forget.put_away(thread, cards, sure=0.5)[0][cards[1].at] is thread[cards[1].at]


def test_old_reasoning_goes_the_latest_steps_keep_theirs():
    thread = a_thread()
    out, dropped = forget.without_old_reasoning(thread)
    steps = [m for m in out if isinstance(m, AssistantMessage)]
    assert dropped == len(steps) - forget.KEEP_STEPS == 5
    assert all(m.reasoning is None and not m.reasoning_blocks for m in steps[: -forget.KEEP_STEPS])
    assert all(m.reasoning and m.reasoning_blocks for m in steps[-forget.KEEP_STEPS :])
    assert [m.text for m in steps] == [m.text for m in thread if isinstance(m, AssistantMessage)]  # its words stay
    assert forget.without_old_reasoning(out)[1] == 0


async def test_a_long_run_forgets_between_steps(make_runtime):
    """Each request reports a prompt 5k tokens larger; forgetting starts at 50k. System 1 calls the `seq` outputs
    spent and the `sort spec` one needed."""

    def worker(messages, choice):
        n = sum(1 for m in messages if isinstance(m, AssistantMessage))
        if choice == "none" or n >= 20:
            return AssistantMessage(text="All done.")
        command = "sort spec" if n == 0 else f"seq 1 {700 + n}"
        return AssistantMessage(
            text=f"step {n}",
            reasoning=f"reasoning of step {n}",
            tool_calls=[ToolCall(id=new_id(), name="bash", arguments={"command": command})],
            usage=Usage(input_tokens=5_000 * (n + 1), output_tokens=100),
        )

    def rule(name, state):
        if name == "noul":  # a card: "step N of M, bash: <command> ..."
            return {"yes": 0.9 if "sort spec" in state.split("\n")[0] else 0.05}
        return {"run": 1.0, "routine": 1.0}

    runtime, provider, _, events = make_runtime(rule, worker, forget_above=50_000, scout=False, workspace=False)
    (runtime.cwd / "spec").write_text("\n".join(f"requirement {i}" for i in range(300)))
    runtime.say("do the long job")
    await asyncio.wait_for(runtime.wait_idle(), 30)

    forgot = [e for e in events if e["type"] == "forget"]
    # at step 10 (50k), then once the prompt has grown by half the size again (the script's prompts never shrink)
    assert [e["prompt_tokens"] for e in forgot] == [50_100, 80_100]
    assert (forgot[0]["judged"], forgot[0]["put_away"], forgot[0]["reasoning_steps"]) == (4, 3, 4)
    for messages, _ in provider.requests:
        check_thread(messages)
    final = provider.requests[-1][0]
    results = [m.result.content for m in final if isinstance(m, ToolResultMessage)]
    assert results[0].startswith("requirement 0")  # System 1 said the spec is needed: word for word
    assert any(r.startswith(forget.MARK) for r in results[1:6])  # old seq outputs: put away
    assert not any(r.startswith(forget.MARK) for r in results[-forget.KEEP_STEPS :])  # the latest: untouched
    steps = [m for m in final if isinstance(m, AssistantMessage) and m.tool_calls]
    assert steps[0].reasoning is None and steps[-1].reasoning  # old reasoning gone, the latest kept
    assert [m.text for m in steps] == [f"step {i}" for i in range(20)]  # its words: all there


def test_identical_repeats_keep_the_latest_copy_and_all_instructions():
    note = "\n\n[callosum] The user added a request to preserve the original data."
    thread = step("bash", "check", LONG + note)
    thread += step("bash", "check", LONG)
    thread += step("bash", "check", LONG)
    for i in range(forget.KEEP_STEPS):
        thread += step("bash", f"unrelated {i}", "ok")
    cards = forget.candidates(thread)
    assert len(cards) == 3 and not forget.selection(cards)
    after, saved = forget.put_away(thread, cards)
    assert saved > len(LONG)
    assert after[1].result.content.endswith(note)
    assert after[3].result.content.startswith(forget.MARK)
    assert after[5].result.content == LONG
    check_thread([*after, UserMessage(content="next")])


def test_only_matching_call_arguments_status_and_complete_text_can_replace_an_output():
    thread = step("bash", "check", LONG)
    thread += step("bash", "different", LONG)
    thread += step("bash", "check", LONG + "new")
    thread += step("bash", "check", LONG)
    thread[-1].result.status = "error"
    for _ in range(forget.KEEP_STEPS):
        thread += step("bash", "newer", "ok")
    cards = forget.candidates(thread)
    assert len(forget.selection(cards)) == 4
    assert forget.put_away(thread, cards) == (thread, 0)


def test_recent_copy_replaces_a_long_output_without_mixing_reused_call_ids():
    thread = step("read", "one.py", LONG) + step("read", "two.py", LONG)
    for _ in range(forget.KEEP_STEPS):
        thread += step("bash", "other", "ok")
    thread += step("read", "one.py", LONG)
    thread[-2].tool_calls[0].id = thread[2].tool_calls[0].id
    thread[-1].result.call_id = thread[2].tool_calls[0].id
    cards = forget.candidates(thread)
    assert [c.call.arguments["path"] for c in cards] == ["one.py", "two.py"]
    assert [c.step for c in forget.selection(cards)] == [2]
    out, _ = forget.put_away(thread, cards)
    assert out[1].result.content.startswith(forget.MARK)
    assert out[3].result.content == out[-1].result.content == LONG


async def test_many_large_distinct_outputs_get_a_bounded_decision_budget(make_runtime):
    rt, _, _, _ = make_runtime(lambda *_: {"yes": 1}, lambda *_: AssistantMessage(text="done"))
    n = forget.MAX_BATCHES * forget.PER_STATE
    thread = []
    for i in range(n * 3 + forget.KEEP_STEPS):
        thread += step("bash", f"test {i}", LONG + "!" * i)
    cards = forget.candidates(thread)
    chosen = forget.selection(cards)
    assert len(chosen) == n and chosen == cards[-n:]
    await forget.judge(rt.s1, "fix the test", thread, chosen)
    assert rt.s1.usage.asks == forget.MAX_BATCHES
    assert forget.put_away(thread, cards) == (thread, 0)


async def test_compaction_bounds_wide_tool_batches_and_keeps_the_latest_user_correction():
    from drexcules.system1.client import Asked

    thread = step("read", "initial", LONG)
    for _ in range(forget.KEEP_STEPS):
        calls = [ToolCall(id=new_id(), name="look", arguments={"what": str(n) + "x" * 1000}) for n in range(200)]
        thread.append(AssistantMessage(tool_calls=calls))

    class Missing:
        async def ask(self, state, questions):
            assert "first request" in state and "important update" in state
            assert "200 calls in all" in state and "199xxx" in state
            assert len(state) < 15000
            return Asked({}, 0)

    cards = forget.candidates(thread)
    assert len(cards) == 1
    await forget.judge(Missing(), "first request" + "x" * 50000 + "important update", thread, cards)
    assert forget.put_away(thread, cards) == (thread, 0)
