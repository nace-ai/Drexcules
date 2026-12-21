"""Edits apply exactly once, preserve the rest of the file, and expose useful evidence on failure."""

import asyncio
import os

import pytest

from conftest import check_thread, cue, say
from drexcules.tools import Job, Toolbox
from test_loop import call


async def execute(root, tool, **args):
    job = Job(call(tool, **args).tool_calls[0], 1)
    box = Toolbox(root)
    result = await box._run(job)
    return job, result


async def test_an_exact_edit_preserves_line_endings_permissions_and_symlinks(tmp_path):
    source = tmp_path / "script.py"
    source.write_bytes(b"#!/usr/bin/env python3\r\nx = 2\r\nprint(x)\r\n# fin\n")
    source.chmod(0o750)
    link = tmp_path / "link.py"
    link.symlink_to(source)
    job, result = await execute(
        tmp_path, "edit", path="link.py", old_text="x = 2\nprint(x)", new_text="x = 3\nprint(x)"
    )
    assert result.status == "ok"
    assert source.read_bytes() == b"#!/usr/bin/env python3\r\nx = 3\r\nprint(x)\r\n# fin\n"
    assert link.is_symlink() and (source.stat().st_mode & 0o777) == 0o750
    assert job.change.added == job.change.removed == 1
    assert "-x = 2" in job.change.preview and "+x = 3" in job.change.preview


@pytest.mark.parametrize("tool", ["edit", "write"])
async def test_a_rename_failure_preserves_the_original_and_cleans_up(tmp_path, monkeypatch, tool):
    source = tmp_path / "target.py"
    source.write_text("original")

    def fail(*_args):
        raise OSError("could not commit")

    monkeypatch.setattr(os, "replace", fail)
    args = {"old_text": "original", "new_text": "changed"} if tool == "edit" else {"content": "changed"}
    job = Toolbox(tmp_path).start(call(tool, path="target.py", **args).tool_calls[0], None, lambda _: None)
    await asyncio.wait_for(job.settled.wait(), 2)
    assert job.result.status == "error" and "could not commit" in job.result.content
    assert list(tmp_path.iterdir()) == [source] and source.read_text() == "original"


def test_concurrent_same_size_edit_is_not_overwritten_even_when_dates_match(tmp_path, monkeypatch):
    from drexcules import changes

    source = tmp_path / "notes.txt"
    source.write_bytes(b"before")
    info = source.stat()
    original = changes._preview

    def editing(*args):
        source.write_bytes(b"theirs")
        os.utime(source, ns=(info.st_atime_ns, info.st_mtime_ns))
        return original(*args)

    monkeypatch.setattr(changes, "_preview", editing)
    with pytest.raises(changes.Conflict, match="changed during"):
        changes.apply(tmp_path, source, source, "edit", {"old_text": "before", "new_text": "mine"})
    assert source.read_bytes() == b"theirs"
    assert list(tmp_path.iterdir()) == [source]


async def test_no_op_changes_leave_the_file_and_verification_state_alone(make_runtime, tmp_path):
    source = tmp_path / "app.py"
    source.write_text("x = 0\n")
    before = source.stat()
    replies = iter([call("write", path="app.py", content="x = 0\n"), say("It already matched.")])

    def rule(name, state):
        if name == "move":
            return {"done" if "ended" in state else "edit": 1}
        return {"yes": 0}

    rt, _, _, events = make_runtime(rule, lambda *_: next(replies), workspace=False)
    rt.say("Set x to 0")
    await asyncio.wait_for(rt.wait_idle(), 2)
    assert source.stat().st_mtime_ns == before.st_mtime_ns and source.stat().st_ino == before.st_ino
    assert not rt.wrote and not rt.check.unchecked
    assert not any(e.get("receipt") or e.get("change") for e in events)


@pytest.mark.parametrize("ambiguous", [False, True])
async def test_unapplied_edit_reaches_the_next_generation_with_current_code(make_runtime, tmp_path, ambiguous):
    source = tmp_path / "amount.py"
    first = "def total():\n    return 40 + 1\n"
    source.write_text(first + ("\ndef other():\n    return 40 + 1\n" if ambiguous else ""))
    bad = call(
        "edit", path="amount.py", old_text="return 40 + 1" if ambiguous else "return 40 + 0", new_text="return 42"
    )
    good = call("edit", path="amount.py", old_text=first, new_text="def total():\n    return 42\n")
    steps = iter([bad, good, say("Fixed.")])

    def rule(name, state):
        if name == "move":
            return {"done" if "edited " in state else "edit": 1}
        return {"yes": 0, "compose": 1}

    rt, provider, s1, events = make_runtime(rule, lambda *_: next(steps), checks="off")
    rt.say("Set the total to 42.")
    await asyncio.wait_for(rt.wait_idle(), 3)
    shown = cue(provider.requests[1][0])
    assert "return 40 + 1" in shown and "def total" in shown
    assert any("return 40 + 1" in state for name, state in s1.asked if name == "move")
    assert "return 42" in source.read_text()
    assert ("def other():\n    return 40 + 1" in source.read_text()) == ambiguous
    assert not any(e["type"] == "tool_start" and e["name"] == "look" for e in events)
    [change] = [e["change"] for e in events if e.get("change")]
    assert change["path"] == "amount.py" and "+    return 42" in change["preview"]
    for messages, _ in provider.requests:
        check_thread(messages)


async def test_previews_and_hints_are_bounded_and_respect_secret_files(tmp_path):
    source = tmp_path / ".env"
    source.write_text("API_KEY=private\n")
    job, result = await execute(tmp_path, "edit", path=".env", old_text="API_KEY=wrong", new_text="changed")
    assert result.status == "error" and not job.nearby and "private" not in result.content
    job, _ = await execute(tmp_path, "write", path=".env", content="API_KEY=replaced\n")
    assert not job.change.preview
    job, _ = await execute(tmp_path, "write", path="long.txt", content="number\n" * 5000)
    assert len(job.change.preview) <= 2500 and job.change.added == 5000


@pytest.mark.parametrize("fallback", [False, True])
def test_new_files_are_allowed_but_looping_parents_are_not(tmp_path, monkeypatch, fallback):
    from drexcules import changes

    if fallback:
        monkeypatch.setattr(changes, "_ALLOW_MISSING", None)
    (tmp_path / "real").mkdir()
    (tmp_path / "alias").symlink_to("real")
    assert changes.destination(tmp_path / "alias/new/module.py") == tmp_path.resolve() / "real/new/module.py"
    (tmp_path / "cycle").symlink_to("cycle")
    with pytest.raises((RuntimeError, OSError)):
        changes.destination(tmp_path / "cycle/file.py")


async def test_retargeting_a_link_after_review_does_not_redirect_an_edit(tmp_path):
    allowed = tmp_path / "planned"
    allowed.write_text("original")
    redirected = tmp_path / "other"
    redirected.write_text("untouched")
    link = tmp_path / "target"
    link.symlink_to(allowed)
    job = Job(call("write", path="target", content="new").tool_calls[0], 1)
    job.target = link.resolve()
    link.unlink()
    link.symlink_to(redirected)
    result = await Toolbox(tmp_path)._run(job)
    assert result.status == "error" and "changed" in result.content
    assert allowed.read_text() == "original" and redirected.read_text() == "untouched"
