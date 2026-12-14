"""Mechanical lookups should supply enough evidence without a generated shell command."""

from __future__ import annotations

import asyncio
import subprocess

import pytest

from callosum.abilities.guard.shell import only_looks
from callosum.abilities.look import engine, matches, scout
from callosum.abilities.search.locate.index import walk
from conftest import check_thread, cue, say


@pytest.mark.parametrize("fallback", [False, True])
async def test_references_literals_and_files_share_the_scope_and_never_execute_input(tmp_path, monkeypatch, fallback):
    if fallback:
        monkeypatch.setattr(scout, "RG", None)
    await asyncio.to_thread(subprocess.run, ["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text("ignored/\n")
    for path in ["api.py", "tests/test api.py", "ignored/key.py", "node_modules/src.py", "credentials.json"]:
        file = tmp_path / path
        file.parent.mkdir(exist_ok=True)
        file.write_text("from storage import debit\n\n# debit(20)\n")
    (tmp_path / "other.py").write_text("def debit_fee(): pass\n")
    (tmp_path / "literal.md").write_text("a.* $(touch BAD)\n")
    (tmp_path / "copy.py").symlink_to(tmp_path / "credentials.json")

    async def unexpected(*_):
        pytest.fail("a precise query must not trigger a semantic walk")

    out = await engine.look(
        tmp_path,
        "refs: debit\ntext: a.* $(touch BAD)\nfiles: *api.py",
        None,
        engine.Seen(),
        find=unexpected,
    )
    assert [(p.path, p.start, p.end) for p in out.parts] == [
        ("api.py", 1, 3),
        ("tests/test api.py", 1, 3),
        ("literal.md", 1, 1),
    ]
    assert "4 matching lines in 2 files" in out.text()
    assert "tests/test api.py" in out.notes[-1] and "api.py" in out.notes[-1]
    assert not (tmp_path / "BAD").exists()
    assert "no matches" in (await engine.look(tmp_path, "refs: unknown_symbol", None, engine.Seen())).text()


async def test_exact_scans_label_partial_results_and_do_not_fill_the_thread(tmp_path, monkeypatch):
    monkeypatch.setattr(matches, "MAX_HITS", 5)
    (tmp_path / "hits.py").write_text("x=calculate()\n" * 75_000)
    out = await asyncio.wait_for(engine.look(tmp_path, "refs: calculate", None, engine.Seen(), budget=250), 5)
    assert "Scan incomplete" in out.text() and len(out.text()) < 500


async def test_a_link_does_not_disguise_a_secret_or_bring_it_into_the_index(tmp_path):
    (tmp_path / ".env").write_text("ACCESS_TOKEN=do-not-read")
    (tmp_path / "settings.py").symlink_to(tmp_path / ".env")
    for what in ("settings.py", "settings.py:1", "refs: ACCESS_TOKEN", "text: do-not-read"):
        found = await engine.look(tmp_path, what, None, engine.Seen())
        assert "do-not-read" not in "\n".join(p.text for p in found.parts)
    assert "settings.py" not in dict(walk(tmp_path))
    assert not engine.orient(tmp_path).parts


@pytest.mark.parametrize(
    ("file", "definition", "name"),
    [
        ("core.ts", "export function resolveDelay() { return 77; }", "resolveDelay"),
        ("util.py", "def resolve_delay(): return 77", "resolve_delay"),
        ("util.go", "func resolveDelay() int { return 77 }", "resolveDelay"),
        ("calc.rs", "fn resolve_delay() -> i32 { 77 }", "resolve_delay"),
    ],
)
async def test_opening_a_file_and_symbol_skips_the_outline_and_walk(make_runtime, tmp_path, file, definition, name):
    (tmp_path / file).write_text("\n" * 510 + definition + "\n" * 350)
    rule = lambda key, state: {"done" if "just written to the user" in state else "answer": 1.0}  # noqa: E731
    rt, provider, _, events = make_runtime(rule, lambda *_: say("77"), scout_budget=3000)
    rt.say(f"In {file}, show me the definition of {name}.")
    await asyncio.wait_for(rt.wait_idle(), 10)
    first = provider.requests[0][0]
    check_thread(first)
    assert definition in cue(first) and "lines 511-511" in cue(first)
    assert not any(e["type"] == "search" for e in events)


def test_a_label_between_file_reads_does_not_make_it_a_check():
    assert only_looks('cat a.py; echo "tests"; grep -n charge tests')
    assert only_looks('rg "charge" . ; echo "exit: $?"')
    assert not only_looks('python -m pytest -q; echo "exit: $?"')
    assert not only_looks("echo ok | tail -1")


async def test_system1_follows_a_chain_without_a_generated_look(make_runtime, tmp_path):
    (tmp_path / "entry.py").write_text("from policy import expires_at\n\ndef refresh():\n    return expires_at()\n")
    (tmp_path / "policy.py").write_text("from config import DEFAULT_TTL\n\ndef expires_at():\n    return DEFAULT_TTL\n")
    (tmp_path / "config.py").write_text("DEFAULT_TTL = 35\n")
    (tmp_path / "other.py").write_text("def unrelated(): return 'wrong place'\n")

    def rule(key, state):
        if key == "move":
            if "has just written to the user" in state:
                return {"done": 1}
            if "Candidate code" in state.split("NOW")[-1]:
                return {"open": 1}
            return {"answer": 1}
        if key.startswith("open_"):
            return {"yes": 0.97}
        return {"yes": 0}

    rt, provider, s1, events = make_runtime(rule, lambda *_: say("35"), scout_budget=3000)
    rt.say("In entry.py how long does refresh live?")
    await asyncio.wait_for(rt.wait_idle(), 10)
    assert len(provider.requests) == 1
    first = provider.requests[0][0]
    check_thread(first)
    assert all(code in cue(first) for code in ("return expires_at()", "return DEFAULT_TTL", "DEFAULT_TTL = 35"))
    assert "wrong place" not in cue(first)
    assert {e["type"] for e in events}.isdisjoint({"tool_start", "search"})
    assert [e["action"] for e in events if e["type"] == "decision"] == ["open", "open", "answer", "done"]
    # Candidates ride with the move, so the opens didn't spend a separate ranking request.
    assert rt.s1.usage.asks == 4
    assert "DEFAULT_TTL = 35" in [s for k, s in s1.asked if k == "move"][-2]


async def test_declining_a_candidate_does_not_open_it_or_create_a_loop(make_runtime, tmp_path):
    (tmp_path / "src.py").write_text("def parse_id(raw): return raw\n")
    (tmp_path / "example.py").write_text("parse_id('unused example')\n")

    def rule(key, state):
        if key == "move":
            if "has just written to the user" in state:
                return {"done": 1}
            return {"open": 1} if "Candidate code" in state else {"answer": 1}
        return {"yes": 0}

    rt, provider, _, events = make_runtime(rule, lambda *_: say("The input."), scout_budget=3000)
    rt.say("What does parse_id in src.py return?")
    await asyncio.wait_for(rt.wait_idle(), 10)
    assert len(provider.requests) == 1
    assert rt.s1.usage.asks == 3
    assert "unused example" not in cue(provider.requests[0][0])
    assert "example.py" not in rt.look.seen.spans
    assert not [e for e in events if e["type"] == "error"]


async def test_an_exact_miss_can_be_answered_without_a_tree_walk(make_runtime, tmp_path):
    (tmp_path / "notes.txt").write_text("There is nothing to match here.")

    def rule(key, state):
        if key == "move":
            if "has just written to the user" in state:
                return {"done": 1}
            if "deprecated_option — no exact identifier matches" in state:
                return {"answer": 1}
            return {"search": 1}
        return {"yes": 0}

    rt, provider, _, events = make_runtime(rule, lambda *_: say("No matches."), scout_budget=3000)
    rt.say("Which files use deprecated_option?")
    await asyncio.wait_for(rt.wait_idle(), 10)
    assert "deprecated_option — no exact identifier matches" in cue(provider.requests[0][0])
    assert not [e for e in events if e["type"] == "search"]


@pytest.mark.parametrize("fallback", [False, True])
async def test_precise_user_requests_arrive_before_generation(make_runtime, tmp_path, monkeypatch, fallback):
    if fallback:
        monkeypatch.setattr(scout, "RG", None)
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib/support.py").write_text("def test_me():\n    raise LookupError('unknown catalog option')\n")
    (tmp_path / "lib/support.spec.ts").touch()
    (tmp_path / "my source.py").write_text("SPECIAL_CASE = 67\n")
    for n in range(16):
        (tmp_path / f"note-{n}.md").write_text("unrelated content\n")

    def rule(name, state):
        if name == "move":
            return {"done" if "just written to the user" in state else "answer": 1}
        return {"yes": 0}

    rt, provider, _, events = make_runtime(rule, lambda *_: say("OK"), scout_budget=3000)
    requests = [
        ('Where do we raise "unknown catalog option"?', "raise LookupError("),
        ("List files matching `*.spec.ts`.", "lib/support.spec.ts"),
        ('Read "my source.py" and give its constant.', "SPECIAL_CASE = 67"),
        ("List all references.\nrefs: test_me", "1 matching line"),
        ("Where is this file?\nfiles: support.py", "lib/support.py"),
    ]
    for i, (request, expected) in enumerate(requests, 1):
        rt.say(request)
        await asyncio.wait_for(rt.wait_idle(), 4)
        assert expected in cue(provider.requests[-1][0])
        assert len(provider.requests) == i
    assert not any(e["type"] in ("tool_start", "search") for e in events)


async def test_property_and_method_definitions_outrank_dozen_of_mentions(make_runtime, tmp_path):
    (tmp_path / "test_api.py").write_text(
        "from library import Client\n\ndef test_value():\n    c = Client()\n"
        "    assert c.value_count == 0\n    assert c.lookup_item(2) == 4\n"
    )
    repeats = "".join(f"def factory_{i}():\n    return Client()\n\n" for i in range(80))
    (tmp_path / "library.py").write_text(
        repeats + "class Client:\n    @property\n    def value_count(self):\n        return 0\n\n"
        "    def lookup_item(self, n):\n        return self.add(n, n)\n\n"
        "    def add(self, a, b):\n        return a + b\n\n" + repeats.replace("factory_", "builder_")
    )

    def rule(name, state):
        if name == "move":
            if "just written to the user" in state:
                return {"done": 1}
            return {"open" if "Candidate code" in state.split("NOW")[-1] else "answer": 1}
        return {"yes": float(name.startswith("open_"))}

    rt, provider, _, _ = make_runtime(rule, lambda *_: say("OK"), scout_budget=3000)
    rt.say("Explain the behavior tested in test_api.py.")
    await asyncio.wait_for(rt.wait_idle(), 4)
    text = cue(provider.requests[0][0])
    assert all(code in text for code in ("def value_count", "def lookup_item", "return a + b"))
    assert "test_api — no exact" not in text
    assert len(provider.requests) == 1


@pytest.mark.parametrize("fallback", [False, True])
async def test_scoped_definitions_and_directory_listings_stay_local(tmp_path, monkeypatch, fallback):
    """Both forms came from requests that needlessly walked the entire repository."""
    if fallback:
        monkeypatch.setattr(scout, "RG", None)
    (tmp_path / "billing").mkdir()
    code = "".join(
        f"def {name}():\n    return {i}\n\n"
        for i, name in enumerate(["is_postrelease", "is_devrelease", "pre", "dev", "post"])
    )
    (tmp_path / "billing" / "policy.py").write_text(code)
    (tmp_path / "billing" / "other.py").write_text("def is_devrelease(): return 'other'\n")
    (tmp_path / "billing" / "support").mkdir()

    async def unexpected(*_):
        pytest.fail("scoped, structured queries must not require a semantic search")

    for line in [
        "<billing/> folder listing",
        "billing/ (directory listing)",
        "list files in billing/",
        "directory: billing/",
    ]:
        shown = await engine.look(tmp_path, line, None, engine.Seen(), find=unexpected)
        assert "support/" in shown.text() and "policy.py" in shown.text() and "other.py" in shown.text()
    shown = await engine.look(
        tmp_path, "billing/policy.py is_postrelease is_devrelease pre dev post", None, engine.Seen(), find=unexpected
    )
    assert {p.path for p in shown.parts} == {"billing/policy.py"}
    assert all(name in shown.text() for name in ["def is_postrelease", "def is_devrelease", "def post"])


@pytest.mark.parametrize("fallback", [False, True])
async def test_named_search_keeps_its_scope_even_with_colons_in_a_path(tmp_path, monkeypatch, fallback):
    if fallback:
        monkeypatch.setattr(scout, "RG", None)
    inner = tmp_path / "pkg"
    inner.mkdir()
    (tmp_path / "elsewhere.py").write_text("def lookup_item(): return 1\n")
    (inner / "file:2.py").write_text("def lookup_item(): return 2\n")
    out = await engine.look(tmp_path, "lookup_item in pkg/", None, engine.Seen())
    assert [(p.path, p.start) for p in out.parts] == [("pkg/file:2.py", 1)]


async def test_one_unresolvable_name_does_not_lose_the_rest_of_a_lookup(tmp_path):
    (tmp_path / "cycle.py").symlink_to(tmp_path / "cycle.py")
    (tmp_path / "works.txt").write_text("still here")
    for bad in ("cycle.py", "cycle.py:12", "absent/" + "z" * 300, "bad\u0000file.txt", "x" * 5000):
        found = await engine.look(tmp_path, f"{bad}\nworks.txt", None, engine.Seen())
        assert "still here" in found.text()
        assert engine.resolve(tmp_path, bad) is None
    assert engine.pointers("works.txt:" + "9" * 5000, tmp_path) == []


async def test_held_reads_yield_only_the_requested_local_source(tmp_path):
    from callosum.abilities.look.recover import evidence

    (tmp_path / "one").mkdir()
    (tmp_path / "one/a.py").write_text("from requests import api\na = 2\nb = 3")
    (tmp_path / "other.py").write_text("from requests import other")
    for cmd in (
        'grep -n "import" one/a.py | head -40',
        'rg -n -F "requests" one',
        "git grep -w api one",
        "cat one/a.py",
    ):
        result = await evidence(tmp_path, cmd, 3000)
        assert result and result.parts and {p.path for p in result.parts} == {"one/a.py"}
    assert (await evidence(tmp_path, "sed -n '2,3p' one/a.py", 3000)).parts[0].text == "a = 2\nb = 3"
    assert (await evidence(tmp_path, "head -n 2 one/a.py", 3000)).parts[0].end == 2


async def test_no_recovery_from_outside_credentials_or_shell_expressions(tmp_path):
    from callosum.abilities.look.recover import evidence

    root = tmp_path / "project"
    root.mkdir()
    (tmp_path / "not_here").write_text("hidden")
    (root / "alias").symlink_to(tmp_path / "not_here")
    (root / ".env").write_text("KEY=hidden")
    (root / "secrets").symlink_to(root / ".env")
    for cmd in (
        "cat .env",
        "cat alias",
        "rg hidden ../not_here",
        "cat ../not_here",
        "cat secrets",
        "grep key secrets",
        "rg 'x.*' .",
        "grep '$KEY' .",
        "ls; echo hello",
        "ls | sh",
        "sed -in '2,3p' secrets",
        "cat $(pwd)",
    ):
        assert await evidence(root, cmd, 3000) is None


@pytest.mark.parametrize("action", ["answer", "run", "edit"])
async def test_auxiliary_read_immediately_supports_answers_and_informs_the_next_work_decision(
    make_runtime, tmp_path, action
):
    (tmp_path / "entry.py").write_text("from pricing import price_for\n\ndef quote(): return price_for()\n")
    (tmp_path / "pricing.py").write_text("def price_for(): return 17\n")

    def rule(key, state):
        if key == "move":
            return {"done": 1} if "has just written to the user" in state else {action: 1}
        return {"yes": 0.95 if key.startswith("open_") else 0}

    rt, provider, s1, events = make_runtime(rule, lambda *_: say("17"), user_present=False, scout_budget=3000)
    rt.say("What does quote in entry.py return?")
    await asyncio.wait_for(rt.wait_idle(), 5)
    assert "return 17" in cue(provider.requests[0][0])
    revisit = action != "answer"
    assert len(provider.requests) == 1 and rt.s1.usage.asks == 2 + revisit
    assert any(key.startswith("open_") for key, _ in s1.asked)
    assert [e["action"] for e in events if e.get("name") == "move"] == [action] * (1 + revisit) + ["done"]
    assert next(e["kind"] for e in events if e["type"] == "s2_start") == action


async def test_imported_helpers_outrank_same_name_decoys_without_extra_requests(make_runtime, tmp_path):
    folder = tmp_path / "src" / "billing"
    folder.mkdir(parents=True)
    (folder / "entry.py").write_text("from .policy import duration as span\n\ndef expires(): return span()\n")
    (folder / "policy.py").write_text("def duration(): return 35\n")
    for i in range(9):
        (tmp_path / f"aaa_{i}.py").write_text("def duration(): return 365\n")

    def rule(key, state):
        if key == "move":
            return {"done": 1} if "has just written to the user" in state else {"answer": 1}
        return {"yes": 0}

    rt, provider, s1, _ = make_runtime(rule, lambda *_: say("See the duration helper."), scout_budget=3000)
    rt.say("Where does expires in src/billing/entry.py get its value?")
    await asyncio.wait_for(rt.wait_idle(), 5)
    prompt = cue(provider.requests[0][0])
    assert "duration in src/billing/policy.py:1" in prompt
    assert "name the file and symbol" in prompt
    assert "return 365" not in prompt and "return 35" not in prompt
    assert "src/billing/policy.py" not in rt.look.seen.spans
    assert any("imported definition" in state for key, state in s1.asked if key == "move")
    assert len(provider.requests) == 1


def test_bare_words_must_match_the_on_disk_spelling_even_on_insensitive_volumes(tmp_path, monkeypatch):
    for name in ("INSTALL", "CHANGES", "README", "Makefile", "run", "README.md"):
        (tmp_path / name).write_text("source")
    # Reproduce a case-insensitive filesystem in a Linux test too.
    resolve = engine.resolve
    exact = {p.name.lower(): p.name for p in tmp_path.iterdir()}

    def insensitive(root, token, folder=False):
        return resolve(root, exact.get(token.lower(), token), folder)

    monkeypatch.setattr(engine, "resolve", insensitive)
    assert engine.named(tmp_path, "Please install the changes.") == []
    assert engine.named(tmp_path, "Compare INSTALL and CHANGES with README.") == ["INSTALL", "CHANGES", "README"]
    assert engine.named(tmp_path, "Read Makefile and run then update README.md") == ["Makefile", "run", "README.md"]
    assert engine.named(tmp_path, "What does `install` do?") == ["INSTALL"]


def test_normal_prose_costs_one_directory_scan_and_no_per_word_stat(tmp_path, monkeypatch):
    from unittest.mock import Mock

    scan = Mock(wraps=engine._plain_names)
    monkeypatch.setattr(engine, "_plain_names", scan)
    monkeypatch.setattr(engine, "_is_file", lambda *a: pytest.fail("stat for a word"))
    monkeypatch.setattr(engine, "resolve", lambda *a: pytest.fail("lookup for a word"))
    assert not engine.named(tmp_path, " ".join(f"example{i}" for i in range(10000)))
    scan.assert_called_once_with(tmp_path)


async def test_held_grep_recovers_a_single_bounded_scan_with_literal_alternatives(tmp_path, monkeypatch):
    from callosum.abilities.look import engine, recover

    source = tmp_path / "src"
    source.mkdir()
    (source / "logic.py").write_text("import one\nimport two\n" + "# local\n" * 7 + "def f():\n    return 1\n")
    (source / "other.py").write_text("import three\n")
    (tmp_path / "logic.py").write_text("import outside\n")
    original = engine.exact_matches
    scans = []

    async def scan(root, terms, *, word, scope):
        scans.append((terms, word, scope))
        return await original(root, terms, word=word, scope=scope)

    monkeypatch.setattr(engine, "exact_matches", scan)
    for cmd in (
        r'cd src && grep -n "^import\|def f" -B3 -A 6 logic.py other.py | head -40',
        r"cd src && rg -n -C6 '^import|def f' logic.py other.py | sed -n 1,100p",
        r"cd src && grep -nE '^import|def f' logic.py other.py -A6",
    ):
        scans.clear()
        view = await recover.evidence(tmp_path, cmd, 3000)
        assert scans == [(["import", "def f"], False, ("src/logic.py", "src/other.py"))]
        assert [p.path for p in view.parts] == ["src/logic.py", "src/other.py"]
        assert "import outside" not in view.text() and "return 1" in view.text()
        view.fit(30)
        assert sum(len(p.text) for p in view.parts) <= 30


async def test_local_no_match_is_scoped_and_a_partial_scan_cannot_rule_something_out(tmp_path, monkeypatch):
    from callosum.abilities.look import engine, recover
    from callosum.abilities.look.matches import Matches

    (tmp_path / "a.py").write_text("x = 2\n")
    (tmp_path / "b.py").write_text("x = 3\n")
    cmd = 'grep -nF "x = 3" a.py'
    view = await recover.evidence(tmp_path, cmd, 3000)
    assert "no lines found in files scanned under a.py" in view.text()

    async def partial(*args, **kwargs):
        return Matches(partial=True)

    monkeypatch.setattr(engine, "exact_matches", partial)
    assert await recover.evidence(tmp_path, cmd, 3000) is None


async def test_held_lookup_scope_never_crosses_a_link_or_a_shell_boundary(tmp_path):
    from callosum.abilities.look.recover import evidence

    root = tmp_path / "project"
    root.mkdir()
    (root / "one.py").write_text("import json")
    (tmp_path / "bad.py").write_text("import secret")
    (root / "elsewhere").symlink_to(tmp_path, target_is_directory=True)
    (root / ".env").write_text("KEY=import")
    for cmd in (
        "cd elsewhere && grep -n import bad.py",
        "cd .. && grep -n import bad.py",
        "cd . && grep import one.py ../bad.py",
        "cd . && grep import one.py .env",
        "cd . && grep import one.py && echo finished",
        "grep import -A1 one.py | sh",
        "grep import -A1 one.py | sed -n 1,4p | sh",
        "rg -n 'import|a|b|c|d' one.py",
        "rg -n 'import||upload' one.py",
        "rg -n import -C abc one.py",
        "grep import -A",
        "grep --file=one.py",
        "grep '*.py' .",
        "grep x < one.py",
    ):
        assert await evidence(root, cmd, 3000) is None, cmd


async def test_location_cue_requires_code_and_an_unchanged_request(make_runtime):
    rt, *_ = make_runtime(lambda *_: {"answer": 1}, lambda *_: say("ok"))
    rt.request = "Where is the request dispatched?"
    rt.related.read([engine.Part("notes.txt", 1, 1, "memo", "dispatch()")])
    assert not rt.related.locating()
    source = engine.Part("lib/a.py", 2, 2, "dispatch", "def dispatch(): pass")
    rt.related.read([source])
    assert rt.related.locating()
    rt.request = "What handles delivery? Give the path and method."
    assert rt.related.locating()
    rt.wrote = True
    assert not rt.related.locating()
    rt.wrote = False
    rt.request = "Summarize service latency."
    assert not rt.related.locating()
    rt.related.new_request()
    rt.request = "Which class handles delivery?"
    assert not rt.related.locating()


async def test_location_answer_requests_missing_evidence_before_a_reply(make_runtime):
    rt, provider, _, _ = make_runtime(
        lambda name, _: {"answer": 1} if name == "move" else {"yes": 0},
        lambda *_: say("In dispatch.py, send()."),
        scout_budget=3000,
    )
    (rt.cwd / "dispatch.py").write_text("def send(): pass\n")
    rt.say("Where is send defined in dispatch.py?")
    await asyncio.wait_for(rt.wait_idle(), 5)
    assert "each relevant step" in cue(provider.requests[0][0])
    assert len(provider.requests) == 1


def test_same_file_helper_candidates_require_actual_calls():
    from callosum.abilities.related import symbols

    part = engine.Part(
        "lib/a.py",
        12,
        15,
        "def Worker.run",
        "def run(self):\n    # omitted()\n    self.helper()\n    return finish(other.helper())",
    )
    local = set()
    assert {"helper", "finish"} <= set(symbols([part], local))
    assert local == {("lib/a.py", "def Worker.helper"), ("lib/a.py", "def finish")}


@pytest.mark.parametrize("kind", ["answer", "edit", "run"])
async def test_local_helper_once_costs_no_additional_request(make_runtime, kind):
    from callosum.abilities.related import Candidate
    from callosum.decisions import Decision

    rt, _, s1, events = make_runtime(lambda *_: {"answer": 1}, None)
    rt.request = "Where does it handle delivery?"
    rt.related.code_shown = True
    rt.related.local = {("service.py", "def send")}
    parts = [
        Candidate(engine.Part(path, i, i, name, text), "match")
        for i, (path, name, text) in enumerate(
            [
                ("other.py", "def send", "def send(): pass"),
                ("service.py", "def submit", "def submit(): pass"),
                ("service.py", "def send", "def send(): " + "X" * 1210),
                ("service.py", "def send", "def send(): deliver()"),
            ],
            1,
        )
    ]
    decision = Decision("move", "after evidence", kind)
    expected = kind == "answer"
    assert rt.related.open(parts, decision) == expected
    assert not rt.related.open(
        [Candidate(engine.Part("service.py", 6, 7, "def send", "def send(): pass"), "match")], decision
    )
    assert expected == any(e["type"] == "decision" and e["name"] == "helper" for e in events)
    if expected:
        assert "deliver()" in rt.inbox[-1] and "pass" not in rt.inbox[-1] and "XXXX" not in rt.inbox[-1]
    assert not s1.asked
