"""A location counts as read only for lines that reached the model in full."""

from __future__ import annotations

import asyncio

import pytest

from conftest import cue, say
from drexcules.abilities.look import engine


@pytest.mark.parametrize("where", ["bundle.js", "bundle.js:1", "bundle.js:1-1"])
async def test_a_single_giant_line_cannot_overrun_a_look(tmp_path, where):
    (tmp_path / "bundle.js").write_text("const a = 1;" * 25_000)
    seen = engine.Seen(tmp_path)
    found = await engine.look(tmp_path, where, None, seen, 500)
    assert len(found.text()) < 800 and "columns 1-500" in found.text()
    assert "bundle.js:2-" not in found.text()
    assert found.parts[0].start == found.parts[0].end == 1
    assert not seen.covers("bundle.js", 1, 1)
    assert found.shown()[0]["partial"]


@pytest.mark.parametrize("mode", ["text", "refs"])
async def test_show_the_matching_columns_even_on_a_single_long_line(tmp_path, mode):
    (tmp_path / "bundle.js").write_text("a" * 200_000 + " paymentFailed() " + "z" * 200_000)
    found = await engine.look(tmp_path, f"{mode}: paymentFailed", None, engine.Seen(), 700)
    assert len(found.text()) < 1010
    assert "paymentFailed()" in found.parts[0].text
    assert "columns" in found.text()


async def test_multiple_locations_share_one_budget_and_only_delivered_lines_count(tmp_path):
    (tmp_path / "data.txt").write_text("\n".join(f"row {i} contents" for i in range(500)))
    read = engine.Seen(tmp_path)
    result = await engine.look(tmp_path, "data.txt:1-80\ndata.txt:81-160\ndata.txt:161-240", None, read, 500)
    assert sum(len(p.text) for p in result.parts) <= 500
    assert "ask for the rest" in result.text() and "data.txt:161-240" in result.text()
    for i in range(1, 241):
        delivered = any(p.start <= i <= p.end for p in result.parts)
        assert read.covers("data.txt", i, i) == delivered
    following = await engine.look(tmp_path, "data.txt:161-240", None, read, 500)
    assert "row 160 contents" in following.text()
    assert read.covers("data.txt", 161, 161)


async def test_a_failure_excerpt_includes_the_requested_line(tmp_path):
    (tmp_path / "record.txt").write_text("\n".join(f"line {i}" + " " * 130 for i in range(100)))
    seen = engine.Seen(tmp_path)
    out = await engine.follow(tmp_path, "record.txt:71", None, seen, "step", 500)
    assert len(out.parts[0].text) <= 500 and "line 70 " in out.parts[0].text
    assert seen.covers("record.txt", 71, 71)
    assert not seen.covers("record.txt", 49, 49)


async def test_first_look_obeys_the_shared_limit_and_reaches_both_systems(make_runtime, tmp_path):
    (tmp_path / "notes.txt").write_text("example " * 100_000)

    def rule(name, state):
        return {"answer": 1} if name == "move" and "has just written" not in state else {"done": 1, "yes": 0}

    rt, provider, s1, _ = make_runtime(rule, lambda *_: say("The first word is example."), scout_budget=3000, walk=True)
    rt.say("What is the first word in notes.txt?")
    await asyncio.wait_for(rt.wait_idle(), 3)
    for text in (cue(provider.requests[0][0]), next(state for kind, state in s1.asked if kind == "move")):
        assert "example " in text and "columns" in text and text.count("example ") <= 750
    assert not rt.look.seen.covers("notes.txt", 1, 1)


async def test_many_outlines_do_not_bypass_the_budget(tmp_path):
    for i in range(8):
        (tmp_path / f"module{i}.py").write_text("\n".join(f"def fn{j}():\n    pass" for j in range(500)))
    out = await engine.look(tmp_path, "\n".join(f"module{i}.py" for i in range(8)), None, engine.Seen(), 500)
    assert len(out.text()) < 1200 and "truncated" in out.text()


async def test_pages_keep_their_own_read_allowance_and_still_have_a_limit(tmp_path, monkeypatch):
    (tmp_path / "notes.pdf").touch()
    monkeypatch.setattr(engine, "_document", lambda *_: "first " + "z" * 12_000 + " last")
    out = await engine.look(tmp_path, "notes.pdf pages 1-2", None, engine.Seen(), 500)
    assert " last" in out.text()
    monkeypatch.setattr(engine, "_document", lambda *_: "first " + "z" * 120_000 + " last")
    out = await engine.look(tmp_path, "notes.pdf", None, engine.Seen(), 500)
    assert len(out.text()) < 17_000 and "truncated" in out.text()


async def test_a_line_with_many_matches_is_bounded_and_flagged_when_capped(tmp_path, monkeypatch):
    from drexcules.abilities.look import matches, scout

    (tmp_path / "minified.txt").write_text("q " * 800_000)
    monkeypatch.setattr(matches, "MAX_HITS", 10)
    if scout.RG:
        result = await asyncio.wait_for(matches.find(tmp_path, ["q"]), 2)
        assert result.partial and result.count == 1
    monkeypatch.setattr(scout, "RG", None)
    result = await asyncio.wait_for(matches.find(tmp_path, ["q"]), 2)
    assert not result.partial and result.count == 1


async def test_duplicate_and_excess_locations_have_an_explicit_boundary(tmp_path):
    entries = [f"p{i}.txt" for i in range(10)]
    for filename in entries:
        (tmp_path / filename).write_text(filename)
    out = await engine.look(tmp_path, "\n".join([entries[0], *entries]), None, engine.Seen())
    assert [p.path for p in out.parts] == entries[: engine.REQUESTS]
    assert "Ask for the rest separately" in out.text()
