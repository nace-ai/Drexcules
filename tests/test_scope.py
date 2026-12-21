"""The finish gate, receipt and optional review share a request-local view of the changes."""

import os
import subprocess

import pytest

from conftest import say
from drexcules.abilities.finish import gate


def commit(root):
    for command in (
        ["init", "-q"],
        ["add", "-A"],
        ["-c", "user.email=unit@example.invalid", "-c", "user.name=test", "commit", "-qm", "before"],
    ):
        subprocess.run(["git", *command], cwd=root, check=True)


def finish_for(make_runtime):
    rt, *_ = make_runtime(lambda *_: {"yes": 0}, lambda *_: say("ok"))
    return rt.finish


async def test_receipt_and_gate_use_project_relative_paths_when_nested(make_runtime, tmp_path):
    root = tmp_path
    subdir = root / "project"
    subdir.mkdir()
    source = subdir / "café rates.py"
    neighbor = root / "other.txt"
    source.write_text("base = 4\n")
    neighbor.write_text("before\n")
    commit(root)
    finish = finish_for(make_runtime)
    finish.rt.cwd = subdir
    finish.before = finish.found()
    source.write_text("base =\n")
    neighbor.write_text("neighbor change\n")
    changed = await finish.changed()
    assert changed == {"café rates.py": "M +1 -1"}
    assert gate.broken(subdir, list(changed))[0].startswith("café rates.py:")
    diff = finish.diff()
    assert "+base =" in diff and "neighbor change" not in diff


async def test_dirty_files_use_the_request_baseline_even_when_reset_to_head(make_runtime, tmp_path):
    source = tmp_path / "log file.md"
    other = tmp_path / "other.md"
    source.write_text("original\n")
    other.write_text("original\n")
    commit(tmp_path)
    source.write_text("already in progress\n")
    other.write_text("neighbor notes\n")
    finish = finish_for(make_runtime)
    finish.before = finish.found()
    assert not await finish.changed()
    source.write_text("actual change\n")
    assert finish.counted(await finish.changed()) == {"log file.md": "M +1 -1"}
    diff = finish.diff()
    assert "-already in progress" in diff and "+actual change" in diff and "neighbor notes" not in diff
    source.write_text("original\n")
    assert finish.counted(await finish.changed()) == {"log file.md": "M +1 -1"}


def replace_preserving_date(source, body):
    prior = source.stat()
    replacement = source.with_suffix(".new")
    replacement.write_text(body)
    os.utime(replacement, ns=(prior.st_atime_ns, prior.st_mtime_ns))
    replacement.replace(source)
    assert source.stat().st_mtime_ns == prior.st_mtime_ns
    assert source.stat().st_size == prior.st_size


@pytest.mark.parametrize("mode", ["tracked", "untracked", "plain"])
async def test_receipt_and_gate_notice_same_length_replacements_preserving_date(make_runtime, tmp_path, mode):
    source = tmp_path / "trial.py"
    if mode != "plain":
        (tmp_path / "README").touch()
        if mode == "tracked":
            source.write_text("x = 0\n")
        commit(tmp_path)
    source.write_text("x = 1\n")
    finish = finish_for(make_runtime)
    finish.before = finish.found()
    assert not await finish.changed()
    replace_preserving_date(source, "x = (\n")
    changed = await finish.changed()
    assert list(changed) == ["trial.py"]
    assert gate.broken(tmp_path, list(changed), finish.kept)
    assert "trial.py" in await finish.receipt(changed)


async def test_same_date_change_during_a_decision_invalidates_earlier_pass(make_runtime, tmp_path):
    import asyncio

    from conftest import bash

    source = tmp_path / "rate.txt"
    source.write_text("0\n")
    check = "python -c \"assert int(open('rate.txt').read()) == 1\""
    steps = iter([bash("echo 1 > rate.txt"), bash(check)])

    def decide(name, state):
        if name == "move" and "assert int" in state:
            # Simulate an editor saving after the check while System 1 considers finishing.
            replace_preserving_date(source, "2\n")
            return {"done": 1}
        return {"move": {"run": 1}, "finish": {"receipt": 1}}.get(name, {"routine": 1})

    rt, _, _, events = make_runtime(decide, lambda *_: next(steps))
    rt.say("Change rate.txt and verify the value.")
    await asyncio.wait_for(rt.wait_idle(), 5)
    assert source.read_text() == "2\n"
    [receipt] = [e["text"] for e in events if e.get("receipt")]
    assert "rate.txt" in receipt and check not in receipt


async def test_git_review_never_reads_secrets_or_follows_untracked_symlinks(make_runtime, tmp_path):
    source = tmp_path / "visible.py"
    secret = tmp_path / ".env"
    source.write_text("a = 1\n")
    secret.write_text("TOKEN=previous_secret\n")
    commit(tmp_path)
    secret.write_text("TOKEN=pending_secret\n")
    finish = finish_for(make_runtime)
    finish.before = finish.found()
    assert ".env" not in finish.kept
    source.write_text("a = 2\n")
    secret.write_text("TOKEN=next_secret\n")
    (tmp_path / "linked.py").symlink_to(secret)
    (tmp_path / "credentials.json").write_text("more_secret\n")
    diff = finish.diff()
    assert "+a = 2" in diff and "_secret" not in diff and "linked.py" not in diff
    assert gate.broken(tmp_path, ["credentials.json", "linked.py"]) == []


async def test_finish_gate_uses_dirty_files_as_the_request_found_them(make_runtime, tmp_path):
    fixed = tmp_path / "fixed.py"
    broken = tmp_path / "broken.py"
    fixed.write_text("bad = (\n")
    broken.write_text("good = 0\n")
    commit(tmp_path)
    fixed.write_text("good = 1\n")
    broken.write_text("bad = (\n")
    finish = finish_for(make_runtime)
    finish.before = finish.found()
    fixed.write_text("was_good = (\n")
    broken.write_text("still_bad = (\n")
    changed = list(await finish.changed())
    assert gate.broken(tmp_path, changed, finish.kept) == ["fixed.py: line 1: '(' was never closed"]


def test_gate_skips_unresolved_paths(tmp_path):
    (tmp_path / "parent").symlink_to("parent")
    assert gate.broken(tmp_path, ["parent/file.py", "missing\0.py", "../outside.py"]) == []


async def test_non_git_receipt_tracks_hidden_files_without_indexing_them(make_runtime, tmp_path):
    from drexcules.workspace.index import walk

    finish = finish_for(make_runtime)
    finish.rt.settings.workspace = True
    (tmp_path / ".keep").touch()
    (tmp_path / ".editorconfig").write_text("root = false")
    folder = tmp_path / "data"
    folder.mkdir()
    finish.before = finish.found()
    assert finish.before[0] == "files"
    (tmp_path / ".editorconfig").write_text("root = true")
    (folder / ".backup.xlsx").write_bytes(b"private backup contents")
    (tmp_path / ".env").write_text("KEY=private")
    (tmp_path / ".netrc").touch()
    (tmp_path / ".link").symlink_to(".env")
    (tmp_path / ".folder").mkdir()
    (tmp_path / ".folder" / "hidden").touch()
    (tmp_path / ".DS_Store").touch()
    assert await finish.changed() == {".editorconfig": "M", "data/.backup.xlsx": "A"}
    assert list(walk(tmp_path)) == []
    receipt = await finish.receipt()
    assert "data/.backup.xlsx" in receipt and ".editorconfig" in receipt
    assert "private" not in receipt and ".env" not in receipt


async def test_pure_lookups_cannot_claim_a_concurrent_user_edit(make_runtime, tmp_path):
    from drexcules.llm.messages import ToolCall
    from drexcules.tools import Job

    source = tmp_path / "README.md"
    source.write_text("Original.")
    commit(tmp_path)
    finish = finish_for(make_runtime)
    finish.before = finish.found()
    source.write_text("Written by someone else.")
    jobs = finish.rt.jobs
    jobs["a"] = Job(ToolCall(id="a", name="look"), 1)
    assert not await finish.for_move()
    jobs["b"] = Job(ToolCall(id="b", name="bash", arguments={"command": "make"}), 2)
    jobs["b"].started = finish.rt.request_at - 10
    jobs["b"].attached = False
    assert await finish.for_move() == {"README.md": "M +1 -1"}
    jobs["b"].ended = finish.rt.request_at - 1
    assert not await finish.for_move()


async def test_gate_and_receipt_share_one_final_snapshot(make_runtime, tmp_path, monkeypatch):
    from unittest.mock import AsyncMock

    from drexcules.decisions import Decision

    source = tmp_path / "test.py"
    source.write_text("value = 1")
    commit(tmp_path)
    finish = finish_for(make_runtime)
    finish.before = finish.found()
    finish.rt.wrote = True
    source.write_text("value = 2")
    snapshot = AsyncMock(wraps=finish.changed)
    monkeypatch.setattr(finish, "changed", snapshot)
    receipts = []
    monkeypatch.setattr(finish, "by_receipt", receipts.append)
    await finish.end(Decision("move", "after work", "done", extra={"finish": {"receipt": 1.0}}))
    snapshot.assert_awaited_once()
    assert receipts and "test.py" in receipts[0] and "+1 -1" in receipts[0]


async def test_no_receipt_choice_when_a_command_made_no_change(make_runtime):
    import asyncio

    from conftest import bash

    steps = iter([bash("echo ready"), say("ready")])

    def decide(name, state):
        if name == "move":
            return {"done": 1} if "ready" in state else {"run": 1}
        return {"routine": 1, "yes": 0}

    rt, _, s1, events = make_runtime(decide, lambda *_: next(steps))
    rt.say("Run the command and tell me what it prints.")
    await asyncio.wait_for(rt.wait_idle(), 5)
    assert not any(name == "finish" for name, _ in s1.asked)
    assert any(e.get("type") == "agent" and e.get("text") == "ready" for e in events)


@pytest.mark.parametrize("mode,score,follow_up", [("off", 0.1, False), ("back", 0.85, False), ("back", 0.84, True)])
async def test_optional_review_returns_a_doubtful_diff_once(make_runtime, tmp_path, mode, score, follow_up):
    import asyncio

    from conftest import cue
    from test_loop import call

    rates = tmp_path / "rates.py"
    rates.write_text("base = 1\ndouble = 2\n")
    commit(tmp_path)

    def rule(key, state):
        if key == "move":
            return {"done": 1} if "edited " in state else {"edit": 1}
        if key == "resolves":
            return {"yes": score}
        if key == "finish":
            return {"receipt": 1}
        return {"routine": 1, "yes": 0}

    replies = iter(
        [
            call("edit", path="rates.py", old_text="base = 1", new_text="base = 4"),
            call("edit", path="rates.py", old_text="double = 2", new_text="double = 8"),
        ]
    )
    rt, provider, s1, events = make_runtime(
        rule, lambda *_: next(replies), review=mode, user_present=False, checks="off", max_steps=4
    )
    rt.say("Set the base rate to 4 and the double rate to 8.")
    await asyncio.wait_for(rt.wait_idle(), 5)
    requests = [state for key, state in s1.asked if key == "resolves"]
    assert len(requests) == int(mode == "back")
    if requests:
        assert "+base = 4" in requests[0] and "double rate to 8" in requests[0]
    assert sum(e.get("name") == "review" for e in events) == len(requests)
    assert ("double = 8" in rates.read_text()) == follow_up
    if follow_up:
        assert "doubts" in cue(provider.requests[1][0])
    assert len([e for e in events if e.get("type") == "tool_start" and e["name"] == "edit"]) == 1 + follow_up
