"""Code search in the loop (`abilities/search`): what a walk's result shows System 2, System 1's `search` move, a
`look` in words, and the session going on where no walk can run. The walk itself is tested in test_locate.py."""

from __future__ import annotations

import asyncio
import re
import subprocess
from pathlib import Path

import pytest

from callosum.abilities.search import CODE, Search, opened
from callosum.abilities.search.client import DecisionClient
from callosum.abilities.search.locate import index as wi
from callosum.abilities.search.locate.search import Place, SearchResult, search
from callosum.llm.messages import AssistantMessage, ToolResultMessage
from conftest import FakeS1, check_thread, cue, say
from test_loop import call, shop


@pytest.fixture
def make_walking(make_runtime):
    """A runtime with the walk on (`--walk`, `/s1_caps code search on`): the capability these tests are about."""
    return lambda *args, **settings: make_runtime(*args, **{"walk": True, **settings})


def git_init(folder: Path) -> None:
    subprocess.run(["git", "init", "-q", str(folder)], check=True)


def walk(needle: str):
    """A System 1 for the walk: a card (a folder, a file, a part, a text) scores high when it holds `needle`."""

    def rule(name: str, state: str) -> dict[str, float] | None:
        if name == "q":
            return {"yes": 0.9 if needle in state.split("\n\n", 1)[-1] else 0.02}
        if re.fullmatch(r"c\d+", name):
            card = re.search(rf"\[{name}\] (.*?)(?=\n\n\[c\d+\] |\Z)", state, re.S)
            return {"yes": 0.9 if card and needle in card[1] else 0.02}
        return None

    return rule


def loop(needle: str):
    """The walk's rule, and a loop that searches while it may, then has the question answered."""

    def rule(name: str, state: str) -> dict[str, float] | None:
        if (answer := walk(needle)(name, state)) is not None:
            return answer
        if name == "move":
            return {"done": 0.9} if "has just written to the user" in state else {"search": 0.9, "answer": 0.5}
        return {"routine": 1.0, "yes": 0.0}

    return rule


async def test_a_walk_finds_the_place_and_it_is_opened_as_the_lines_are_now(tmp_path: Path):
    shop(tmp_path)
    index = wi.build(tmp_path, report=lambda line: None)
    client = DecisionClient(FakeS1(walk("apply_coupon")))
    result = await search(index, tmp_path, "where is the discount taken off", client, CODE, lexical=True)
    found = opened(tmp_path, index, result, 6_000)
    assert (found.parts[0].path, found.parts[0].name) == ("shop/cart.py", "def apply_coupon(cart, code)")
    assert found.parts[0].text.startswith("def apply_coupon(cart, code):") and found.parts[0].p == 0.9


def test_what_a_walk_found_is_shown_in_rank_order_as_far_as_the_budget_goes(tmp_path: Path):
    (tmp_path / "a.py").write_text("".join(f"def f{n}():\n    return {n}\n\n\n" for n in range(40)))
    index = wi.build(tmp_path, report=lambda line: None)

    def at(n: int, score: float, lines: int = 2) -> Place:
        start = 1 + 4 * n
        return Place(
            path="a.py",
            key=f"f{n}",
            kind="function",
            title=f"def f{n}()",
            start=start,
            end=start + lines - 1,
            score=score,
        )

    places = [at(3, 0.9), at(7, 0.8), at(3, 0.7, 1), at(9, 0.6), at(20, 0.5), at(30, 0.01)]
    found = opened(tmp_path, index, SearchResult(question="q", places=places), 50)
    # the best first; a place inside one already shown is not shown twice; past the budget, places are named
    assert [(p.start, p.name) for p in found.parts] == [(13, "def f3()"), (29, "def f7()")]
    assert found.parts[0].text == "def f3():\n    return 3"
    assert found.also == ["a.py:37-38 def f9()", "a.py:81-82 def f20()"]  # 0.01 is under the survivor rule's gap
    long = opened(tmp_path, index, SearchResult(question="q", places=[at(0, 0.9, 160)]), 60)
    assert long.parts[0].end < 160 and len(long.parts[0].text) <= 60 and "ask for the rest by place" in long.text()
    nothing = opened(tmp_path, index, SearchResult(question="q", places=[at(1, 0.0)]), 50)
    assert not nothing.parts and nothing.text().startswith("Nothing in the project looks related.")


async def test_system1_searches_the_code_and_system2_starts_with_what_it_found(make_walking, tmp_path: Path):
    """The request shares no word with the code. System 1 chooses to search: the walk runs as a call of its own, and
    System 2's first request already holds the place, in a thread with no search call in it."""
    shop(tmp_path)
    runtime, provider, s1, events = make_walking(loop("apply_coupon"), lambda m, c: say("In apply_coupon."))
    runtime.say("where do we take the discount off?")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    messages = provider.requests[0][0]
    first = cue(messages)
    assert "[callosum] Searched for you" in first and "def apply_coupon(cart, code):" in first
    assert "[callosum · answer]" in first and len(provider.requests) == 1
    check_thread(messages)
    assert not [c for m in messages if isinstance(m, AssistantMessage) for c in m.tool_calls]
    started = [e for e in events if e["type"] == "tool_start"]
    assert [(e["name"], e.get("own")) for e in started] == [("search", True)]
    offered = [options for kind, options in s1.options if kind == "move"]
    assert "search" in offered[0] and all("search" not in options for options in offered[1:])  # once a request
    assert events[-1]["moves"]["search"] == 1
    assert (tmp_path / ".callosum_code" / "index.json").exists()
    assert (tmp_path / ".callosum_code" / ".gitignore").read_text().splitlines()[0] == ".gitignore"


def tiers(sure: float):
    """A System 1 whose walk finds apply_coupon, and which gives the part the cheap search found `sure`."""

    def rule(name: str, state: str) -> dict[str, float] | None:
        if name == "noul":
            return {"yes": sure if "apply_coupon" in state else 0.0}
        return loop("apply_coupon")(name, state)

    return rule


async def test_the_cheap_search_stands_in_for_the_walk_where_system1_is_sure(make_runtime, tmp_path: Path):
    """The request's words are in the code. The keyword search finds the place, System 1 is sure of it, and no walk
    runs: two asks instead of a walk's, and System 2 starts with the same code in view."""
    shop(tmp_path)
    runtime, provider, s1, events = make_runtime(tiers(0.95), lambda m, c: say("In apply_coupon."))
    runtime.say("where is the coupon applied?")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    first = cue(provider.requests[0][0])
    assert "[callosum] Searched for you" in first and "def apply_coupon(cart, code):" in first
    searches = [e for e in events if e["type"] == "search"]
    assert len(searches) == 1 and searches[0]["tier"] == "keywords" and "walk" not in searches[0]
    assert searches[0]["shown"][0]["path"] == "shop/cart.py" and searches[0]["asks"] <= 2
    assert not [kind for kind, _ in s1.asked if kind == "q" or re.fullmatch(r"c\d+", kind)]  # no ask of a walk's
    assert events[-1]["moves"]["search"] == 1 and len(provider.requests) == 1


@pytest.mark.parametrize(("sure", "settings"), [(0.6, {}), (0.95, {"search_sure": 2.0})])
async def test_the_walk_runs_where_system1_is_not_sure_of_what_the_cheap_search_found(
    make_walking, tmp_path: Path, sure: float, settings: dict
):
    """The same request, but System 1 gives the part the keywords found 0.6: the walk runs, as before. So it does
    with the first tier turned off (`search_sure` above 1), whatever System 1 gives."""
    shop(tmp_path)
    runtime, provider, s1, events = make_walking(tiers(sure), lambda m, c: say("In apply_coupon."), **settings)
    runtime.say("where is the coupon applied?")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    searches = [e for e in events if e["type"] == "search"]
    assert len(searches) == 1 and "tier" not in searches[0] and searches[0]["walk"] is not None
    assert [kind for kind, _ in s1.asked if kind == "q" or re.fullmatch(r"c\d+", kind)]  # the walk's asks
    assert "def apply_coupon(cart, code):" in cue(provider.requests[0][0])


@pytest.mark.parametrize(
    ("words", "walks"),
    [("apply_coupon gives a third of the total, not half", False), ("apply_voucher gives a third of the total", True)],
)
async def test_a_request_that_names_code_the_project_holds_is_not_walked(
    make_walking, tmp_path: Path, words: str, walks: bool
):
    """System 1 is not sure of what the keyword search found (0.6). The request names apply_coupon, which the project
    holds: System 2 is shown what was found, told the search was not sure, and greps for itself, as with code search
    off; no walk's asks are spent. (SWE-bench with Sonnet, 9 Dec 2026: on the 13 tasks that walked, a walk cost a
    median 181 asks and 22 s, and Sonnet's own first command named the file to fix in 11.) A name the project does
    not hold leaves the walk to run."""
    shop(tmp_path)
    runtime, provider, s1, events = make_walking(tiers(0.6), lambda m, c: say("In apply_coupon."))
    runtime.say(words)
    await asyncio.wait_for(runtime.wait_idle(), 20)
    searches = [e for e in events if e["type"] == "search"]
    assert len(searches) == 1
    if walks:
        assert searches[0]["walk"] is not None and walk_asks(s1)
        return
    assert searches[0]["tier"] == "keywords" and searches[0]["named"] == ["apply_coupon"] and not walk_asks(s1)
    first = cue(provider.requests[0][0])
    assert "The search was not sure this is the place" in first and "def apply_coupon(cart, code):" in first
    assert [e["action"] for e in events if e["type"] == "decision" and e["name"] == "look"] == ["free"]


async def test_a_look_in_words_walks_the_tree_and_one_by_name_does_not(make_walking, tmp_path: Path):
    shop(tmp_path)
    replies = iter([call("look", what="where the discount is taken off"), call("look", what="Cart.total"), say("ok")])

    def rule(name: str, state: str) -> dict[str, float] | None:
        if (answer := walk("apply_coupon")(name, state)) is not None:
            return answer
        if name == "move":
            return {"done": 0.9} if "has just written to the user" in state else {"answer": 0.9}
        return {"routine": 1.0, "yes": 0.0}

    runtime, provider, _, events = make_walking(rule, lambda m, c: next(replies))
    runtime.say("where do we take the discount off?")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    assert "def apply_coupon(cart, code):" in cue(provider.requests[1][0])  # the look call's result
    walks = [e for e in events if e["type"] == "search"]
    assert len(walks) == 1 and walks[0]["question"] == "where the discount is taken off" and walks[0]["asks"] > 0
    assert walks[0]["shown"][0]["path"] == "shop/cart.py"
    assert "def total(self):" in cue(provider.requests[2][0])  # a name is opened directly


async def test_the_whole_tree_is_walked_once_a_request(make_walking, tmp_path: Path):
    """System 1 walked the project for the request. A look in words that names no folder walks it no more: the
    keyword search answers it, and System 2 may search for itself. One that names a folder walks that folder.
    (SWE-bench with DeepSeek, 2 Dec 2026: looks walking the whole project again were 30% of what walks cost.)"""
    shop(tmp_path)
    looks = ["where the discount is taken off", "where the discount is taken off in shop"]
    replies = iter([call("look", what=w) for w in looks])
    runtime, _, _, events = make_walking(loop("apply_coupon"), lambda m, c: next(replies, say("ok")))
    runtime.say("where do we take the discount off?")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    searches = [e for e in events if e["type"] == "search"]
    assert [(e["question"], e["scope"], e.get("walk") is not None) for e in searches] == [
        ("where do we take the discount off?", None, True),
        (looks[0], None, False),
        (looks[1], "shop", True),
    ]
    assert searches[1]["tier"] == "keywords" and "walked" in searches[1]
    runtime.say("and where is the total worked out?")  # a new request: the tree may be walked again
    await asyncio.wait_for(runtime.wait_idle(), 20)
    assert [e for e in events if e["type"] == "search"][-1].get("walk") is not None


def results(messages) -> list:
    return [m.result for m in messages if isinstance(m, ToolResultMessage)]


def steps(*replies):
    """A System 2 that gives each of `replies` in turn."""
    left = iter(replies)
    return lambda m, c: next(left)


def judged(sure: float, first: str = "search"):
    """A System 1 that gives the part of the keyword search that holds apply_coupon `sure`. Its first move is
    `first`; after that it has the question answered."""

    def rule(name: str, state: str) -> dict[str, float] | None:
        if name == "move":
            if "has just written to the user" in state:
                return {"done": 0.9}
            return {first: 0.9, "answer": 0.5}
        return {"routine": 1.0, "yes": sure if name == "noul" and "apply_coupon" in state else 0.0}

    return rule


async def test_where_system1_is_not_sure_of_what_it_found_system2_searches_for_itself(make_runtime, tmp_path: Path):
    """The default, walks off. The keyword search finds a part and System 1 gives it 0.6: System 2 is shown it,
    told the search was not sure, and its own grep runs, as a plain loop's would. No walk runs and no index is
    built."""
    shop(tmp_path)
    git_init(tmp_path)
    replies = steps(call("bash", command="grep -rn coupon shop | head -5"), say("In apply_coupon."))
    runtime, provider, s1, events = make_runtime(judged(0.6), replies)
    runtime.say("where is the coupon applied?")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    first = cue(provider.requests[0][0])
    assert "[callosum] Searched for you" in first and "def apply_coupon(cart, code):" in first
    assert "The search was not sure this is the place" in first and "search and read for yourself" in first
    searches = [e for e in events if e["type"] == "search"]
    assert len(searches) == 1 and searches[0]["tier"] == "keywords" and searches[0]["sure"] is False
    ran = results(provider.requests[1][0])[-1]
    assert ran.status == "ok" and "shop/cart.py" in ran.content and "Call look" not in ran.content  # the grep ran
    moves = events[-1]["moves"]
    assert moves["look_free"] == 1 and moves["look_own"] == 1 and "look_held" not in moves
    assert not walk_asks(s1) and not (tmp_path / ".callosum_code").exists()
    for messages, _ in provider.requests:
        check_thread(messages)


async def test_where_system1_is_sure_of_what_it_found_the_looking_stays_its_own(make_runtime, tmp_path: Path):
    shop(tmp_path)
    replies = steps(call("bash", command="grep -rn coupon shop | head -5"), say("In apply_coupon."))
    runtime, provider, _, events = make_runtime(judged(0.95), replies)
    runtime.say("where is the coupon applied?")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    first = cue(provider.requests[0][0])
    assert "def apply_coupon(cart, code):" in first and "not sure" not in first
    held = results(provider.requests[1][0])[-1]
    assert held.status == "refused" and "Call look" in held.content
    assert events[-1]["moves"]["look_held"] == 1 and "look_free" not in events[-1]["moves"]


async def test_where_the_search_finds_nothing_system2_is_told_to_search_for_itself(make_runtime, tmp_path: Path):
    shop(tmp_path)
    replies = steps(call("bash", command="ls shop"), say("In apply_coupon."))
    runtime, provider, _, events = make_runtime(judged(0.0), replies)
    runtime.say("where is the coupon applied?")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    first = cue(provider.requests[0][0])
    assert "found no place to be sure of" in first and "Search and read for yourself" in first
    assert results(provider.requests[1][0])[-1].status == "ok" and events[-1]["moves"]["look_own"] == 1


async def test_system2s_own_search_ends_with_its_next_step_of_the_work(make_runtime, tmp_path: Path):
    """Its search commands run until a step of its does more than search. After that the looking is System 1's
    again: the next grep is held."""
    shop(tmp_path)
    replies = steps(
        call("bash", command="grep -rn coupon shop"),
        call("bash", command="python3 -c 'print(1)'"),
        call("bash", command="grep -rn total shop"),
        say("In apply_coupon."),
    )
    runtime, provider, _, events = make_runtime(judged(0.6), replies)
    runtime.say("where is the coupon applied?")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    statuses = [r.status for r in results(provider.requests[-1][0])]
    assert statuses == ["ok", "ok", "refused"]
    moves = events[-1]["moves"]
    assert moves["look_own"] == 1 and moves["look_held"] == 1


@pytest.mark.parametrize(("sure", "status"), [(0.6, "ok"), (0.95, "refused")])
async def test_a_look_in_words_is_searched_by_keywords_and_opens_system2s_search_where_it_is_not_sure(
    make_runtime, tmp_path: Path, sure: float, status: str
):
    """A look in words is the same search. Sure, the part is shown and the looking stays System 1's. Not sure, the
    part is shown with the word that the search was not sure, and System 2's own grep runs."""
    shop(tmp_path)
    replies = steps(
        call("look", what="where the coupon code is applied"),
        call("bash", command="grep -rn coupon shop"),
        say("In apply_coupon."),
    )
    runtime, provider, s1, events = make_runtime(judged(sure, first="answer"), replies)
    runtime.say("where do we take the discount off?")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    looked, grep = results(provider.requests[-1][0])
    assert "def apply_coupon(cart, code):" in looked.content
    assert ("The search was not sure" in looked.content) == (sure < 0.9) and grep.status == status
    searches = [e for e in events if e["type"] == "search"]
    assert len(searches) == 1 and searches[0]["tier"] == "keywords" and searches[0]["sure"] is (sure >= 0.9)
    assert not walk_asks(s1)


async def test_code_search_switched_on_mid_session_builds_its_index(make_runtime, tmp_path: Path):
    """`/s1_caps code search on`: the walk's index is built from then on, and none before."""
    shop(tmp_path)
    git_init(tmp_path)
    runtime, _, _, _ = make_runtime(judged(0.95), steps(say("In apply_coupon.")))
    runtime.say("where is the coupon applied?")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    assert runtime.search.building is None and not (tmp_path / ".callosum_code").exists()
    runtime.search.set_walk(True)
    await asyncio.wait_for(runtime.search.building, 20)
    assert runtime.settings.walk and (tmp_path / ".callosum_code" / "index.json").exists()


def walk_asks(s1) -> list[str]:
    return [kind for kind, _ in s1.asked if kind == "q" or re.fullmatch(r"c\d+", kind)]


async def test_where_no_walk_can_run_the_session_goes_on_by_keywords(make_runtime, tmp_path: Path):
    """Code search turned off: `search` is not a move, and a look in words is the keyword search."""
    shop(tmp_path)
    replies = iter([call("look", what="where the coupon code is applied"), say("ok")])

    def rule(name: str, state: str) -> dict[str, float] | None:
        if name == "move":
            return {"done": 0.9} if "has just written to the user" in state else {"search": 0.9, "answer": 0.5}
        return {"routine": 1.0, "yes": 0.9 if name == "noul" and "apply_coupon" in state else 0.0}

    runtime, provider, s1, events = make_runtime(rule, lambda m, c: next(replies), search=False)
    runtime.say("where is the coupon applied?")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    assert "turned off" in runtime.search.why
    assert all("search" not in options for kind, options in s1.options if kind == "move")
    assert "def apply_coupon(cart, code):" in cue(provider.requests[1][0])  # found by its words, as before
    assert not [e for e in events if e["type"] == "search"] and not (tmp_path / ".callosum_code").exists()


async def test_the_first_read_is_the_folder_and_the_code_is_system1s_to_search_for(make_walking, tmp_path: Path):
    """The walk replaced the search by the request's words: nothing greps the project before System 1's first move.
    System 2 is shown the folder, and what System 1's search found."""
    shop(tmp_path)
    for n in range(14):  # more files than a folder is shown whole with
        (tmp_path / "shop" / f"other{n}.py").write_text(f"def other{n}():\n    return {n}\n")
    runtime, provider, s1, events = make_walking(
        loop("apply_coupon"), lambda m, c: say("In apply_coupon."), scout_budget=3000
    )
    runtime.say("where do we take the discount off?")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    first = cue(provider.requests[0][0])
    assert "Opened for you: the working directory" in first and "[callosum] Searched for you" in first
    assert "def apply_coupon(cart, code):" in first
    assert not [e for e in events if e["type"] == "scout"]  # no search by keywords
    assert not [state for kind, state in s1.asked if kind == "noul"]  # and none of its judgments asked
    assert next(options for kind, options in s1.options if kind == "move")[:4] == ["edit", "run", "answer", "search"]


async def test_system1s_own_search_is_by_keywords_when_its_walk_gets_no_answer(make_walking, tmp_path: Path):
    shop(tmp_path)

    def rule(name: str, state: str) -> dict[str, float] | None:
        if name == "q" or re.fullmatch(r"c\d+", name):
            return None  # System 1 is down for the walk's asks
        if name == "move":
            return {"done": 0.9} if "has just written to the user" in state else {"search": 0.9, "answer": 0.5}
        # 0.8: likely, and not sure enough for the cheap search to stand in for the walk
        return {"routine": 1.0, "yes": 0.8 if name == "noul" and "apply_coupon" in state else 0.0}

    runtime, provider, _, events = make_walking(rule, lambda m, c: say("In apply_coupon."))
    runtime.say("where is the coupon applied?")
    await asyncio.wait_for(runtime.wait_idle(), 30)
    assert "System1Unavailable" in next(e for e in events if e["type"] == "search")["error"]
    first = cue(provider.requests[0][0])
    assert "[callosum] Searched for you" in first and "def apply_coupon(cart, code):" in first
    assert len(provider.requests) == 1 and events[-1]["moves"]["search"] == 1


async def test_a_walk_system1_does_not_answer_falls_back_to_keywords(make_walking, tmp_path: Path):
    shop(tmp_path)
    replies = iter([call("look", what="where the coupon code is applied"), say("ok")])

    def rule(name: str, state: str) -> dict[str, float] | None:
        if name == "q" or re.fullmatch(r"c\d+", name):
            return None  # System 1 is down for the walk's asks
        if name == "move":
            return {"done": 0.9} if "has just written to the user" in state else {"answer": 0.9}
        # 0.6: likely, and not sure enough for the cheap search to be the result, so the walk is tried
        return {"routine": 1.0, "yes": 0.6 if name == "noul" and "apply_coupon" in state else 0.0}

    runtime, provider, _, events = make_walking(rule, lambda m, c: next(replies))
    runtime.say("where is the coupon applied?")
    await asyncio.wait_for(runtime.wait_idle(), 30)
    failed = [e for e in events if e["type"] == "search"]
    assert len(failed) == 1 and "System1Unavailable" in failed[0]["error"]
    assert "def apply_coupon(cart, code):" in cue(provider.requests[1][0])
    assert events[-1]["type"] == "finished" and not events[-1]["stopped"]
    assert not runtime.search.offered and await runtime.search.find("anything") is None  # walks rest for a minute
    assert len([e for e in events if e["type"] == "search"]) == 1


async def test_the_index_follows_a_change_before_the_next_search(make_walking, tmp_path: Path):
    shop(tmp_path)
    added = "\n\ndef loyalty_bonus(cart):\n    return cart.total() * 0.05\n"
    replies = iter(
        [
            call("look", what="where the discount is taken off"),
            call("bash", command=f"printf '{added.replace(chr(10), chr(92) + 'n')}' >> shop/cart.py"),
            call("look", what="where the bonus for loyal customers is worked out in shop"),  # (the tree once a request)
            say("ok"),
        ]
    )
    needle = ["apply_coupon"]

    def rule(name: str, state: str) -> dict[str, float] | None:
        if (answer := walk(needle[0])(name, state)) is not None:
            return answer
        if name == "move":
            return {"done": 0.9} if "has just written to the user" in state else {"edit": 0.9}
        return {"routine": 1.0, "yes": 0.0}

    def script(messages, choice):
        reply = next(replies)
        if reply.tool_calls and "bonus" in str(reply.tool_calls[0].arguments.get("what", "")):
            needle[0] = "loyalty_bonus"
        return reply

    runtime, provider, _, _ = make_walking(rule, script)
    runtime.say("add a loyalty bonus")
    await asyncio.wait_for(runtime.wait_idle(), 30)
    assert "def loyalty_bonus(cart):" in cue(provider.requests[3][0])


async def test_a_folder_of_documents_or_of_repositories_is_not_indexed(make_runtime, tmp_path: Path):
    for name in ("a.pdf", "b.pdf", "c.xlsx"):
        (tmp_path / name).write_bytes(b"x")
    (tmp_path / "notes.md").write_text("# notes\n")
    runtime, *_ = make_runtime(loop("x"), lambda m, c: say("ok"))
    await Search.open(runtime.search)
    assert "mostly documents" in runtime.search.why and not runtime.search.offered


async def test_system1s_search_runs_at_its_bar_though_another_step_is_likelier(make_walking, tmp_path: Path):
    shop(tmp_path)

    def rule(name: str, state: str) -> dict[str, float] | None:
        if (answer := walk("apply_coupon")(name, state)) is not None:
            return answer
        if name == "move":
            return {"done": 0.9} if "has just written to the user" in state else {"answer": 0.55, "search": 0.4}
        return {"routine": 1.0, "yes": 0.0}

    runtime, provider, _, events = make_walking(rule, lambda m, c: say("In apply_coupon."))
    runtime.say("where do we take the discount off?")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    assert "def apply_coupon(cart, code):" in cue(provider.requests[0][0]) and events[-1]["moves"]["search"] == 1
    below, _, _, quiet = make_walking(rule, lambda m, c: say("In apply_coupon."), search_bar=0.5)
    below.say("where do we take the discount off?")
    await asyncio.wait_for(below.wait_idle(), 20)
    assert "search" not in quiet[-1]["moves"]


async def test_an_ask_the_walk_repeats_is_answered_once(tmp_path: Path):
    """Intern's client answers a repeated ask from its cache, so a card judged twice gets one judgment; the copy of
    its walk here must be asked as it is there."""
    from callosum.system1.protocol import NoulQuestion

    backend = FakeS1(walk("apply_coupon"))
    client = DecisionClient(backend)
    question = {"q": NoulQuestion(instructions="Is this the place?")}
    first = await client.ask("workspace.files", "Question:\nwhere\n\nCandidate file:\ndef apply_coupon", question)
    again = await client.ask("workspace.files", "Question:\nwhere\n\nCandidate file:\ndef apply_coupon", question)
    other = await client.ask("workspace.files", "Question:\nwhere\n\nCandidate file:\ndef total", question)
    assert first is again and first["q"].noul == 0.9 and other["q"].noul == 0.02
    assert len(backend.asked) == 2 and client.usage.asks == 2


async def test_what_a_request_names_by_its_path_is_opened_before_the_first_move(make_runtime, tmp_path: Path):
    """A file the request names needs no search: it is opened as a look would open it, and System 1 decides its
    first move with it in view."""
    from callosum.abilities.look.engine import named

    shop(tmp_path)
    assert named(tmp_path, "in shop/cart.py, rename total (see check.py:8). Not e.g. version 2.0 or shop/") == [
        "check.py:8",
        "shop/cart.py",
    ]

    def rule(name: str, state: str) -> dict[str, float] | None:
        if name == "move":
            shown = "System 1 opened what the request names" in state
            return {"done": 0.9} if "has just written to the user" in state else {"answer" if shown else "search": 0.9}
        return {"routine": 1.0, "yes": 0.0}

    runtime, provider, _, events = make_runtime(rule, lambda m, c: say("Renamed."), scout_budget=3000)
    runtime.say("what does total do in shop/cart.py?")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    first = cue(provider.requests[0][0])
    assert "Opened for you: what your request names" in first and "def total(self):" in first
    assert "Opened for you: the working directory" not in first and "search" not in events[-1]["moves"]


async def test_a_walk_is_reported_as_it_goes_for_the_terminal_ui_and_not_journaled(make_walking, tmp_path: Path):
    shop(tmp_path)
    runtime, _, _, events = make_walking(loop("apply_coupon"), lambda m, c: say("In apply_coupon."))
    runtime.journal = (tmp_path / "journal.jsonl").open("a")
    runtime.say("where do we take the discount off?")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    traces = [e["trace"] for e in events if e["type"] == "search_trace"]
    assert traces and traces[-1]["finished"] and traces[-1]["ranking"][0]["path"] == "shop/cart.py"
    assert next(e["kind"] for e in events if e["type"] == "s1_entry") == "user"  # System 1's timeline, as it grows
    runtime.journal.flush()
    journaled = (tmp_path / "journal.jsonl").read_text()
    assert '"search"' in journaled and "search_trace" not in journaled and "s1_entry" not in journaled


async def test_from_a_folder_of_repositories_the_walk_runs_in_the_one_a_request_names(make_walking, tmp_path: Path):
    """A folder of repositories (or a home folder) is not walked whole: a request that names one of them, by path or
    by name, has its walk run there, from that repository's own index, and what it finds named from the working
    directory (18 Nov 2026: asked from the home folder how code in nace/intern/ works, System 1 had no search to
    choose)."""
    for name in ("shoprepo", "other"):
        git_init(tmp_path / name)
    shop(tmp_path / "shoprepo")
    repo = tmp_path / "shoprepo"
    runtime, provider, s1, events = make_walking(loop("apply_coupon"), lambda m, c: say("In apply_coupon."))
    runtime.say("where do we take the discount off in shoprepo?")
    await asyncio.wait_for(runtime.wait_idle(), 30)
    assert "holds other, shoprepo" in runtime.search.home and runtime.search.target == repo
    assert next(options for kind, options in s1.options if kind == "move")[:4] == ["edit", "run", "answer", "search"]
    walked = next(e for e in events if e["type"] == "search")
    assert walked["root"] == str(repo)
    assert (tmp_path / "shoprepo" / ".callosum_code" / "index.json").is_file() and not (
        tmp_path / ".callosum_code"
    ).exists()
    assert "shoprepo/shop/cart.py lines" in cue(provider.requests[0][0])
    runtime.say("and where is the total worked out?")  # a follow-up names nothing: the same repository
    await asyncio.wait_for(runtime.wait_idle(), 30)
    assert runtime.search.target == repo and not runtime.search.why


async def test_a_folder_outside_git_is_walked_on_its_own(make_walking, tmp_path: Path):
    """As intern's: a folder the request names that no git work tree holds is its own root."""
    git_init(tmp_path / "a")
    git_init(tmp_path / "b")
    (tmp_path / "scratch").mkdir()
    shop(tmp_path / "scratch")  # not a repository
    runtime, provider, _, events = make_walking(loop("apply_coupon"), lambda m, c: say("In apply_coupon."))
    runtime.say("where do we take the discount off in scratch/ ?")
    await asyncio.wait_for(runtime.wait_idle(), 30)
    assert next(e for e in events if e["type"] == "search")["root"] == str((tmp_path / "scratch").resolve())
    assert "scratch/shop/cart.py lines" in cue(provider.requests[0][0])
