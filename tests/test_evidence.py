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
