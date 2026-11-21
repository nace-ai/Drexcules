"""The loop is System 1's: it takes the steps that need no writing itself (looking, running a check again), has System 2
write one thing at a time, and never hands System 2 the loop."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from callosum.abilities.guard.shell import only_looks
from callosum.abilities.look.engine import WHOLE_FILES, Seen, follow, look, orient, pointers, whole
from callosum.ids import new_id
from callosum.llm.messages import AssistantMessage, ToolCall, ToolResultMessage
from callosum.tools import CODE_SPECS
from conftest import bash, check_thread, cue, say

CART = '''"""The cart."""

TAX = 0.2


class Cart:
    def __init__(self):
        self.items = []

    def add(self, name, price, qty=1):
        self.items.append((name, price, qty))

    def total(self):
        return sum(price * qty for _, price, qty in self.items)


def apply_coupon(cart, code):
    if code == "HALF":
        return cart.total() / 3
    return cart.total()
'''
TEST = """import sys

sys.path.insert(0, ".")
from shop.cart import Cart, apply_coupon

c = Cart()
c.add("a", 10)
assert apply_coupon(c, "HALF") == 5, apply_coupon(c, "HALF")
print("ok")
"""


def shop(root: Path) -> None:
    (root / "shop").mkdir()
    (root / "shop" / "cart.py").write_text(CART)
    (root / "check.py").write_text(TEST)


def call(name: str, **arguments) -> AssistantMessage:
    return AssistantMessage(tool_calls=[ToolCall(id=new_id(), name=name, arguments=arguments)])


@pytest.mark.parametrize(
    "command",
    [
        "grep -rn foo src | head -20",
        "sed -n 10,40p a.py",
        "cd src && ls -la",
        "cat a.py",
        "find . -name '*.py' | xargs grep -n foo",
        "git grep -n foo",
        "grep -n foo a.py 2>/dev/null",
        "head -50 a.py; tail -5 b.py",
    ],
)
def test_a_command_that_only_searches_or_prints_files_is_a_look(command):
    assert only_looks(command)


@pytest.mark.parametrize(
    "command",
    [
        "pytest -q | tail -5",
        "wc -l a.py",
        "git log --oneline | head",
        "python a.py",
        "sed -i 's/a/b/' a.py",
        "grep foo a > /tmp/out",
        "cat a.py | wc -l",
        "make test 2>&1 | grep FAIL",
        "pytest && cat out.log",
        "cat <<EOF\nx\nEOF",
        "grep -n foo $(git ls-files)",
        "find . -name x -delete",
        "",
    ],
)
def test_a_command_that_runs_measures_or_writes_is_not_a_look(command):
    assert not only_looks(command)


def test_system2_has_no_tool_that_reads_files():
    assert [t.name for t in CODE_SPECS] == ["bash", "look", "write", "edit"]


async def test_look_opens_places_names_files_and_folders(tmp_path):
    shop(tmp_path)
    seen = Seen()

    async def places(what: str) -> list[tuple[str, int, int]]:
        return [(p.path, p.start, p.end) for p in (await look(tmp_path, what, None, seen)).parts]

    assert await places("apply_coupon") == [("shop/cart.py", 17, 20)]  # a name: its definition, not its uses
    assert await places("shop/cart.py:11") == [("shop/cart.py", 6, 14)]  # a line: the definition it lies in
    assert await places("shop/cart.py:1-4") == [("shop/cart.py", 1, 4)]  # a range: as asked
    assert await places("check.py") == [("check.py", 1, 9)]  # a short file: whole
    assert await places("total in shop/cart.py\ncheck.py:1-2") == [("shop/cart.py", 6, 14), ("check.py", 1, 2)]
    assert "shop/ holds: cart.py" in (await look(tmp_path, "shop", None, seen)).text()
    assert "Nothing found" in (await look(tmp_path, "no_such_name_anywhere", None, seen)).text()
    assert seen.covers("shop/cart.py", 17, 20)

    (tmp_path / "long.py").write_text("\n".join(f"def f{i}():\n    return {i}\n" for i in range(200)))
    outline = (await look(tmp_path, "long.py", None, seen)).text()
    assert "long.py has 599 lines" in outline and "def f199" not in outline.split("Its parts:")[0]


async def test_follow_opens_what_a_failure_points_at_once(tmp_path):
    shop(tmp_path)
    failure = (
        "Traceback (most recent call last):\n"
        f'  File "{tmp_path}/check.py", line 8, in <module>\n'
        '  File "/usr/lib/python3.12/site-packages/_pytest/python.py", line 159, in call\n'
        '  File "/somewhere/else/shop/cart.py", line 19, in apply_coupon\n'
        "AssertionError"
    )
    assert pointers(failure, tmp_path) == [("check.py", 8, None), ("shop/cart.py", 19, None)]  # not the library's
    seen = Seen()
    found = await follow(tmp_path, failure, None, seen, "state")
    # the frames, nearest the failure first, and what the last of them calls (cart.total)
    assert [(p.path, p.name) for p in found.parts] == [
        ("shop/cart.py", "def apply_coupon"),
        ("check.py", "around line 8"),
        ("shop/cart.py", "class Cart"),
    ]
    assert (await follow(tmp_path, failure, None, seen, "state")).parts == []  # the thread shows them already

    asserted = f'Traceback (most recent call last):\n  File "{tmp_path}/check.py", line 8, in <module>\nAssertionError'
    found = await follow(tmp_path, asserted, None, Seen(), "state")  # a test fails in the test: what it calls, too
    assert [(p.path, p.name) for p in found.parts] == [
        ("check.py", "around line 8"),
        ("shop/cart.py", "def apply_coupon"),
    ]


async def test_system2_names_what_it_needs_and_system1_finds_it(make_runtime, tmp_path):
    """System 2 cannot search: it says what it needs to see (look), System 1 finds and opens it, and System 2 is
    asked for the same thing again with no ask of System 1 in between: a look changes nothing about what is next."""
    shop(tmp_path)
    fix = call("edit", path="shop/cart.py", old_text="cart.total() / 3", new_text="cart.total() / 2.0")
    steps = iter([call("look", what="apply_coupon"), fix, bash("python3 check.py"), say("done")])
    rule = lambda name, state: {  # noqa: E731
        "move": {"done": 0.9} if "#3 ended (ok)" in state else {"run": 0.9} if "edited" in state else {"edit": 0.9},
        "finish": {"receipt": 0.9},
    }.get(name, {"routine": 1.0})
    runtime, provider, s1, events = make_runtime(rule, lambda m, c: next(steps))
    runtime.say("the HALF coupon takes off too little")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    shown = next(m.result.content for m in provider.requests[1][0] if isinstance(m, ToolResultMessage))
    assert "shop/cart.py lines 17-20 (def apply_coupon)" in shown and "cart.total() / 3" in shown
    assert "[callosum · edit]" in cue(provider.requests[0][0]) and "[callosum · edit]" in cue(provider.requests[1][0])
    assert len([1 for kind, _ in s1.asked if kind == "move"]) == 3  # edit, run, done: none after the look
    assert next(e for e in events if e["type"] == "look")["by"] == "s2"
    assert "cart.total() / 2.0" in (tmp_path / "shop" / "cart.py").read_text()
    for messages, _ in provider.requests:
        check_thread(messages)


async def test_a_command_of_system2s_that_only_looks_is_not_run(make_runtime, tmp_path):
    """The old loop cannot come back through bash: grep and cat are held, and the result says how to ask."""
    (tmp_path / "notes.txt").write_text("one\n")
    steps = iter([bash("cat notes.txt | head -5"), call("look", what="notes.txt"), say("It says one.")])
    rule = lambda name, state: {  # noqa: E731
        "move": {"done": 0.9} if "It says one" in state else {"answer": 0.9}
    }.get(name, {"routine": 1.0})
    runtime, provider, _, events = make_runtime(rule, lambda m, c: next(steps))
    runtime.say("what do the notes say?")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    held = next(m.result for m in provider.requests[1][0] if isinstance(m, ToolResultMessage))
    assert held.status == "refused" and "Call look" in held.content and "one" not in held.content
    assert [e["held"] for e in events if e["type"] == "tool_start"] == [True, False]
    assert events[-1]["moves"]["look_held"] == 1
    assert [e["text"] for e in events if e["type"] == "agent"] == ["It says one."]


async def test_system1_opens_what_a_failure_points_at_and_runs_the_check_again(make_runtime, tmp_path):
    """The whole of a fix, with two System 2 rounds: it writes the command and the change. System 1 opens the code the
    failure points at, runs the check again after the change, and ends the work with its receipt."""
    shop(tmp_path)
    fix = call("edit", path="shop/cart.py", old_text="cart.total() / 3", new_text="cart.total() / 2.0")
    steps = iter([bash("python3 check.py"), fix, say("unused")])

    def rule(name, state):
        now = state.split("NOW")[-1]
        if name == "move":
            if "System 1 can run that one again" in now:
                return {"check": 0.9}
            return (
                {"done": 0.9}
                if "System 1's own check" in state
                else {"edit": 0.9}
                if "(error)" in state
                else {"run": 0.9}
            )
        return {"finish": {"receipt": 0.9}}.get(name, {"routine": 1.0, "yes": 0.0})

    runtime, provider, _, events = make_runtime(rule, lambda m, c: next(steps), user_present=False)
    runtime.say("check.py fails, fix it")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    assert len(provider.requests) == 2  # the command, the change: nothing else was System 2's to write
    asked_for_fix = cue(provider.requests[1][0])
    assert "Opened for you" in asked_for_fix and "shop/cart.py lines 17-20 (def apply_coupon)" in asked_for_fix
    assert asked_for_fix.rstrip().endswith("[callosum · edit] Make the change now.")
    ran = [(e["summary"], bool(e.get("own"))) for e in events if e["type"] == "tool_start" and e["name"] == "bash"]
    assert ran == [("python3 check.py", False), ("python3 check.py", True)]
    said = [e for e in events if e["type"] == "agent"]
    assert len(said) == 1 and said[0].get("receipt") and "✓ `python3 check.py` → ok" in said[0]["text"]
    assert events[-1]["moves"] == {"run": 1, "look": 1, "edit": 1, "check": 1, "receipt": 1}
    for messages, _ in provider.requests:
        check_thread(messages)


async def test_a_check_system1_ran_that_fails_reaches_system2_as_a_note(make_runtime, tmp_path):
    """System 1's own call is not in System 2's thread (no call of System 2's asked for it): its result is a note in
    the next request, which is for the fix, and the same check is not run a second time for the same change."""
    shop(tmp_path)
    wrong = call("edit", path="shop/cart.py", old_text="cart.total() / 3", new_text="cart.total() / 40")
    right = call("edit", path="shop/cart.py", old_text="cart.total() / 40", new_text="cart.total() / 2.0")
    steps = iter([bash("python3 check.py"), wrong, right, say("unused")])

    def rule(name, state):
        now = state.split("NOW")[-1]
        if name == "move":
            if "System 1 can run that one again" in now:
                return {"check": 0.9}
            return {"done": 0.9} if "(ok)" in state.split("System 1's own check")[-1] else {"edit": 0.9}
        return {"finish": {"receipt": 0.9}}.get(name, {"routine": 1.0, "yes": 0.0})

    runtime, provider, s1, events = make_runtime(rule, lambda m, c: next(steps), user_present=False)
    runtime.say("check.py fails, fix it")
    await asyncio.wait_for(runtime.wait_idle(), 20)
    assert len(provider.requests) == 3
    told = cue(provider.requests[2][0])
    assert "the harness ran `python3 check.py` again (it failed" in told and "AssertionError" in told
    assert told.rstrip().endswith("[callosum · edit] Make the change now.")
    after_failed_check = [options for kind, options in s1.options if kind == "move"][3]
    assert "check" not in after_failed_check and "done" not in after_failed_check  # it failed: the work goes on
    assert [e.get("own", False) for e in events if e["type"] == "tool_start" and e["name"] == "bash"] == [
        False,
        True,
        True,
    ]
    assert next(e for e in events if e["type"] == "agent").get("receipt")
    for messages, _ in provider.requests:
        check_thread(messages)
        assert sum(isinstance(m, ToolResultMessage) for m in messages) == sum(
            len(m.tool_calls) for m in messages if isinstance(m, AssistantMessage)
        )


async def test_an_answer_that_says_it_has_not_found_it_does_not_end_the_work(make_runtime, tmp_path):
    """With no looking of its own, System 2 can only say what it has not been shown: System 1 does not take that
    for the answer. It is asked again, told to say what it needs to see, and its next answer ends the work."""
    shop(tmp_path)
    steps = iter(
        [
            say("I can't name that function from what I've been shown; the next step is to read shop/cart.py."),
            call("look", what="apply_coupon"),
            say("The coupon is applied in `apply_coupon`, shop/cart.py."),
        ]
    )

    def rule(name, state):
        if name == "move":
            return (
                {"done": 0.9} if "the agent has just written to the user" in state.split("NOW")[-1] else {"answer": 0.9}
            )
        if name == "unfinished":
            return {"yes": 0.9 if state.count("(answer)") < 2 and "apply_coupon`" not in state else 0.1}
        return {"routine": 1.0, "yes": 0.0}

    runtime, provider, _, events = make_runtime(rule, lambda m, c: next(steps))
    runtime.say("where is a coupon applied?")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert len(provider.requests) == 3
    again = cue(provider.requests[1][0])
    assert "did not end the work" in again and "[callosum · answer]" in again
    assert [e["action"] for e in events if e["type"] == "decision" and e["name"] == "unfinished"] == ["answer"]
    assert [e["text"][:10] for e in events if e["type"] == "agent"] == ["I can't na", "The coupon"]
    assert events[-1]["type"] == "finished" and not events[-1]["stopped"]
    for messages, _ in provider.requests:
        check_thread(messages)


async def test_a_request_that_names_nothing_gets_the_folder(make_runtime, tmp_path):
    """System 2 has no `ls`: where the search finds nothing for the request, System 1 shows the folder, and its files
    where they are few and short, to System 2 and in its own state (what it judges a hanging command against)."""
    shop(tmp_path)
    here = orient(tmp_path)
    assert here.notes == ["./ holds: shop/, check.py"]
    assert [(p.path, p.name) for p in here.parts] == [
        ("check.py", "the whole file"),
        ("shop/cart.py", "the whole file"),
    ]
    for i in range(20):
        (tmp_path / f"more{i}.py").write_text("x = 1\n")
    assert orient(tmp_path).parts == []  # a folder of many files: its listing alone

    for i in range(20):
        (tmp_path / f"more{i}.py").unlink()
    rule = lambda name, state: {  # noqa: E731
        "move": {"done": 0.9} if "has just written to the user" in state else {"answer": 0.9}
    }.get(name, {"routine": 1.0, "yes": 0.0})
    runtime, provider, s1, events = make_runtime(rule, lambda m, c: say("It holds a cart."), scout_budget=3000)
    runtime.say("go")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    first = cue(provider.requests[0][0])
    assert "Opened for you: the working directory" in first and "def apply_coupon" in first
    assert "[callosum · answer]" in first.rstrip().splitlines()[-1]
    assert "def apply_coupon" in next(state for kind, state in s1.asked if kind == "move")
    assert next(e for e in events if e["type"] == "look")["by"] == "s1"
    assert len(provider.requests) == 1


async def test_a_small_project_is_read_whole_before_the_first_step(make_runtime, tmp_path):
    """A project of a few files is not searched: System 2 starts with every text file of it in view, once a session,
    as a plain loop's model does by its own `cat`s. A file that is no text is named; a project with more files or
    more text than the budget is searched as before."""
    shop(tmp_path)
    (tmp_path / "weights.bin").write_bytes(b"\x00\x01" * 50)
    here = whole(tmp_path, 60_000)
    assert here is not None and [p.path for p in here.parts] == ["check.py", "shop/cart.py"]
    assert here.also == ["weights.bin (100 bytes)"] and "def apply_coupon" in here.text()
    assert whole(tmp_path, 100) is None  # more text than the budget
    for i in range(WHOLE_FILES):
        (tmp_path / f"more{i}.py").write_text("x = 1\n")
    assert whole(tmp_path, 60_000) is None  # more files than a small project has
    for i in range(WHOLE_FILES):
        (tmp_path / f"more{i}.py").unlink()

    rule = lambda name, state: {  # noqa: E731
        "move": {"done": 0.9} if "has just written to the user" in state else {"answer": 0.9}
    }.get(name, {"routine": 1.0, "yes": 0.0})
    script = lambda m, c: say("It holds a cart.")  # noqa: E731
    runtime, provider, _, events = make_runtime(rule, script, scout_budget=3000, whole_budget=60_000)
    runtime.say("what is wrong with the coupon?")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    first = cue(provider.requests[0][0])
    assert "Opened for you: every file of the project" in first and "weights.bin (100 bytes)" in first
    assert "def apply_coupon" in first and "from shop.cart import Cart" in first  # both files, whole
    assert next(e for e in events if e["type"] == "look")["what"] == "the whole project"
    assert runtime.look.whole and not runtime.search.offered  # nothing is left to search for
    assert not [e for e in events if e["type"] == "search"]
    runtime.say("and the total?")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert "every file of the project" not in cue(provider.requests[1][0])  # once a session: the thread has it


NOTES = """# Revenue workpaper

Total operating income for the year was 28,080,809.48.

## Contract revenue

Contract revenue was 28,073,128.66, against 23,282,966.66 the year before.
"""


def reports(tmp_path_factory) -> Path:
    """A folder of the user's that is not the project: the kind a question names by its path."""
    folder = tmp_path_factory.mktemp("reports").resolve()
    (folder / "Revenue Workpaper FY2022.md").write_text(NOTES)
    (folder / "archive").mkdir()
    (folder / "archive" / "old.txt").write_text("nothing of note\n")
    return folder


async def test_look_opens_what_lies_outside_the_project(tmp_path, tmp_path_factory):
    """System 2 has no `ls` and no `cat`: what `look` cannot open, nothing can. A path outside the project is
    opened as one inside is, by its full path, however it is written."""
    from callosum.abilities.look.engine import elsewhere

    shop(tmp_path)
    folder = reports(tmp_path_factory)
    seen = Seen()

    async def shown(what: str) -> str:
        return (await look(tmp_path, what, None, seen)).text()

    assert f"{folder}/ holds: archive/, Revenue Workpaper FY2022.md" in await shown(f"{folder}/")
    assert f"{folder}/ holds:" in await shown(str(folder).lstrip("/"))  # the first slash left off
    whole = await shown(f"{folder}/Revenue Workpaper FY2022.md")  # a name with spaces is one path
    assert whole.startswith(f"{folder}/Revenue Workpaper FY2022.md lines 1-") and "28,080,809.48" in whole
    found = await look(tmp_path, f"contract revenue in {folder}", None, seen)  # words: searched there, not here
    assert found.parts and all(p.path.startswith(f"{folder}/") for p in found.parts)
    assert "28,073,128.66" in found.text() and "apply_coupon" not in found.text()
    assert elsewhere(tmp_path, "tmp") is None and elsewhere(tmp_path, "shop/cart.py") is None  # a word; the project's


async def test_look_shows_a_document_as_its_text(tmp_path, tmp_path_factory):
    openpyxl = pytest.importorskip("openpyxl")
    pytest.importorskip("duckdb")
    folder = reports(tmp_path_factory)
    book = openpyxl.Workbook()
    book.active.title = "Income"
    for row in (["Account", "Amount"], ["Contract revenue", 28073128.66], ["Purchase discount", 7680.82]):
        book.active.append(row)
    book.save(folder / "Income Statement.xlsx")
    text = (await look(tmp_path, f"{folder}/Income Statement.xlsx", None, Seen())).text()
    assert text.startswith(f"{folder}/Income Statement.xlsx") and "Contract revenue" in text
    tab = (await look(tmp_path, f"{folder}/Income Statement.xlsx tab Income", None, Seen())).text()
    assert "Contract revenue" in tab
    assert "no tab" in (await look(tmp_path, f"{folder}/Income Statement.xlsx tab Nope", None, Seen())).text()


async def test_the_first_read_goes_to_the_folder_the_request_names(make_runtime, tmp_path, tmp_path_factory):
    """The request is about a folder that is not the project, named without its first slash. The project holds
    nothing for it, so System 1 reads that folder, and System 2 starts with what it holds in view."""
    shop(tmp_path)
    folder = reports(tmp_path_factory)
    rule = lambda name, state: {  # noqa: E731
        "move": {"done": 0.9} if "has just written to the user" in state else {"answer": 0.9},
        "noul": {"yes": 0.9 if "Contract revenue" in state else 0.0},
    }.get(name, {"routine": 1.0, "yes": 0.0})
    runtime, provider, _, events = make_runtime(rule, lambda m, c: say("About 28.07M."), scout_budget=3000)
    runtime.say(f"what is the contract revenue in {str(folder).lstrip('/')}/ ?")
    await asyncio.wait_for(runtime.wait_idle(), 15)
    first = cue(provider.requests[0][0])
    assert f"{folder}/Revenue Workpaper FY2022.md lines" in first and "28,073,128.66" in first
    assert len(provider.requests) == 1 and [e["text"] for e in events if e["type"] == "agent"] == ["About 28.07M."]


async def test_a_named_folder_with_nothing_to_search_for_is_shown(make_runtime, tmp_path, tmp_path_factory):
    folder = reports(tmp_path_factory)
    rule = lambda name, state: {  # noqa: E731
        "move": {"done": 0.9} if "has just written to the user" in state else {"answer": 0.9}
    }.get(name, {"routine": 1.0, "yes": 0.0})
    runtime, provider, _, _ = make_runtime(rule, lambda m, c: say("Two things."), scout_budget=3000)
    runtime.say(f"what is in {folder}/ ?")
    await asyncio.wait_for(runtime.wait_idle(), 15)
    first = cue(provider.requests[0][0])
    assert f"Opened for you: the folder your request names, {folder}" in first
    assert f"{folder}/ holds: archive/, Revenue Workpaper FY2022.md" in first


async def test_a_silent_system1_asks_a_question_for_its_answer(make_runtime):
    """System 1 does not answer, and System 2 has been asked for nothing yet: a question gets the cue for an answer,
    not "make the change now"."""
    runtime, provider, _, events = make_runtime(lambda name, state: None, lambda m, c: say("It is 42."))
    runtime.say("what is the answer?")
    await asyncio.wait_for(runtime.wait_idle(), 10)
    assert "[callosum · answer]" in cue(provider.requests[0][0])
    assert next(e for e in events if e["type"] == "decision" and e["name"] == "move")["fallback"]
