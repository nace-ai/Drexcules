"""The finish gate, receipt and optional review share a request-local view of the changes."""

import subprocess

from callosum.abilities.finish import gate
from conftest import say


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
    from callosum.workspace.index import walk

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
