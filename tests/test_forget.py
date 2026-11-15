"""Forgetting: past a prompt size, old reasoning and the outputs System 1 is sure are spent leave System 2's thread;
everything else stays word for word, and the thread stays valid."""

from __future__ import annotations

import asyncio

from callosum import forget
from callosum.ids import new_id
from callosum.llm.messages import AssistantMessage, ToolCall, ToolResult, ToolResultMessage, Usage, UserMessage
from conftest import check_thread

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


async def test_a_long_run_forgets_between_steps_and_the_classic_loop_never(make_runtime):
    """Each request reports a prompt 5k tokens larger; forgetting starts at 50k. System 1 calls the `seq` outputs
    spent and the `cat spec` one needed."""

    def worker(messages, choice):
        n = sum(1 for m in messages if isinstance(m, AssistantMessage))
        if choice == "none" or n >= 20:
            return AssistantMessage(text="All done.")
        command = "cat spec" if n == 0 else f"seq 1 {700 + n}"
        return AssistantMessage(
            text=f"step {n}",
            reasoning=f"reasoning of step {n}",
            tool_calls=[ToolCall(id=new_id(), name="bash", arguments={"command": command})],
            usage=Usage(input_tokens=5_000 * (n + 1), output_tokens=100),
        )

    def rule(name, state):
        if name == "noul":  # a card: "step N of M, bash: <command> ..."
            return {"yes": 0.9 if "cat spec" in state.split("\n")[0] else 0.05}
        return {"act": 1.0, "routine": 1.0}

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

    classic, classic_provider, _, classic_events = make_runtime(
        rule, worker, forget_above=50_000, threshold=2.0, scout=False, workspace=False
    )
    (classic.cwd / "spec").write_text("x" * 5000)
    classic.say("do the long job")
    await asyncio.wait_for(classic.wait_idle(), 30)
    assert not [e for e in classic_events if e["type"] == "forget"]
    assert all(
        m.reasoning for m in classic_provider.requests[-1][0] if isinstance(m, AssistantMessage) and m.tool_calls
    )
