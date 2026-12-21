"""System 1 reads the working tree and follows code changes without a shell-writing step."""

import asyncio
import subprocess

import pytest

from conftest import cue, say
from drexcules import worktree
from drexcules.abilities.look import engine


def git(root, *args):
    return subprocess.run(
        ["git", "-c", "user.email=unit@example.invalid", "-c", "user.name=test", "-c", "commit.gpgsign=false", *args],
        cwd=root,
        capture_output=True,
        check=True,
    ).stdout


def commit(root):
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "before")


@pytest.mark.parametrize(
    "request_text, scope",
    [
        ("Review my uncommitted changes. Flag regressions.", "changes"),
        ("Review my changes", "changes"),
        ("Is my working tree clean?", "status"),
        ("What have I staged?", "staged"),
        ("List staged and unstaged files", "changes"),
        ("Summarize the unstaged changes", "unstaged"),
        ("git diff --cached", "staged"),
        ("git diff", "unstaged"),
        ("What untracked files are in the repository?", "untracked"),
        ("git:staged lib/store.py", "staged"),
        ("Run the tests and fix any failures.", None),
        ("How can I review my changes in Git?", None),
        ("What does git diff do?", None),
        ("Show git diff origin/main..HEAD", None),
        ("Implement a diff algorithm", None),
        ("Don't use git diff", None),
    ],
)
def test_only_relevant_local_change_requests_prefetch(request_text, scope):
    assert worktree.request(request_text) == scope


async def test_staged_and_unstaged_versions_of_the_same_file_stay_separate(tmp_path):
    file = tmp_path / "café tax.py"
    file.write_text("amount = 72\n")
    commit(tmp_path)
    file.write_text("amount = 90\n")
    git(tmp_path, "add", file.name)
    file.write_text("amount = 105\n")
    (tmp_path / "untracked.py").write_text("not_in_diff = 23\n")
    before = git(tmp_path, "status", "--porcelain=v1", "-z")
    staged = await worktree.inspect(tmp_path, "staged", 3000)
    assert staged.paths == [file.name]
    assert "-amount = 72" in staged.text and "+amount = 90" in staged.text and "amount = 105" not in staged.text
    unstaged = await worktree.inspect(tmp_path, "unstaged", 3000)
    assert "-amount = 90" in unstaged.text and "+amount = 105" in unstaged.text and "amount = 72" not in unstaged.text
    both = await worktree.inspect(tmp_path, "changes", 3000)
    assert all(s in both.text for s in ("Staged patch", "Unstaged patch", "MM café tax.py", "?? untracked.py"))
    assert "not_in_diff" not in both.text
    assert git(tmp_path, "status", "--porcelain=v1", "-z") == before


async def test_nested_git_status_is_relative_and_skips_neighbor_and_secret_data(tmp_path):
    project = tmp_path / "nested folder"
    project.mkdir()
    sibling = tmp_path / "outside.py"
    protected = project / ".env"
    sibling.write_text("old sibling\n")
    protected.write_text("KEY=old_secret\n")
    (project / "regular.py").write_text("before\n")
    commit(tmp_path)
    sibling.write_text("sibling\n")
    protected.write_text("KEY=new_secret\n")
    (project / "regular.py").unlink()
    (project / ".ENV.local").write_text("PASSWORD=secret\n")
    (project / "linked").symlink_to(protected)
    (project / "blob").write_bytes(b"secret\0")
    (project / "new.py").write_text("public text")
    result = await worktree.inspect(project, "changes", 3000)
    assert "-before" in result.text and " D regular.py" in result.text
    assert "nested folder" not in result.text and "sibling" not in result.text
    assert "secret" not in result.text and "Withheld" in result.text
    added = await worktree.inspect(project, "untracked", 3000)
    assert "public text" in added.text and "secret" not in added.text
    assert "contents withheld" in added.text
    assert ".ENV.local" not in added.paths


async def test_typed_look_uses_a_literal_path_and_never_executes_user_flags(tmp_path):
    file = tmp_path / "a[*].txt"
    file.write_text("one\n")
    other = tmp_path / "a*.txt"
    other.write_text("unrelated\n")
    commit(tmp_path)
    file.write_text("two\n")
    other.write_text("unrelated edit\n")
    seen = engine.Seen()
    found = await engine.look(tmp_path, "git:unstaged a[*].txt", None, seen)
    assert "+two" in found.text() and "unrelated" not in found.text()
    invalid = await engine.look(tmp_path, "git:reset --hard\n git:unstaged --output=created", None, seen)
    assert "Use git:status" in invalid.text() and "No matching changes" in invalid.text()
    assert not (tmp_path / "created").exists() and file.read_text() == "two\n"


async def test_large_deletions_are_truncated_and_the_child_is_reaped(tmp_path):
    file = tmp_path / "large.txt"
    file.write_text("a line\n" * 50000)
    commit(tmp_path)
    file.unlink()
    result = await asyncio.wait_for(worktree.inspect(tmp_path, "changes", 1000), 5)
    assert len(result.text) < 1200 and "truncated" in result.text


async def test_initial_commit_and_missing_repository_are_distinct(tmp_path):
    absent = await worktree.inspect(tmp_path, "status", 3000)
    assert "unknown" in absent.text
    git(tmp_path, "init", "-q")
    clean = await worktree.inspect(tmp_path, "status", 3000)
    assert "No matching changes" in clean.text
    (tmp_path / "new.py").write_text("brand_new = True")
    git(tmp_path, "add", "-A")
    new = await worktree.inspect(tmp_path, "staged", 3000)
    assert "+brand_new = True" in new.text


async def test_git_context_is_shared_and_system1_follows_the_changed_definition(make_runtime, tmp_path):
    code = tmp_path / "policy.py"
    code.write_text("def campaign(units):\n    return 8 if units >= 30 else 0\n")
    (tmp_path / "test_sales.py").write_text(
        "from policy import campaign\n\ndef test_tier():\n    assert campaign(30) == 8\n"
    )
    commit(tmp_path)
    code.write_text("def campaign(units):\n    return 8 if units > 30 else 0\n")
    moves = iter(["open", "answer", "done"])

    def decide(name, state):
        if name == "move":
            return {next(moves): 1}
        return {"yes": 1 if name.startswith("open_") else 0}

    runtime, provider, s1, events = make_runtime(
        decide, lambda *_: say("At 30 the discount was lost."), scout_budget=3000
    )
    runtime.say("Review my uncommitted changes and identify the failing test.")
    await asyncio.wait_for(runtime.wait_idle(), 5)
    assert "units >= 30" in next(state for name, state in s1.asked if name == "move")
    assert len(provider.requests) == 1 and "test_tier" in cue(provider.requests[0][0])
    assert "units >= 30" in cue(provider.requests[0][0])
    assert [e["type"] for e in events if e["type"] in ("git", "look", "tool_start")] == ["git", "look"]
    assert not await runtime.finish.changed()


@pytest.mark.parametrize(
    "question, has_source",
    [
        ("List untracked files by name.", False),
        ("Review my changes in price.py", True),
        ("git:unstaged price.py", True),
    ],
)
async def test_prefetch_respects_path_and_listing_limits(make_runtime, tmp_path, question, has_source):
    target = tmp_path / "price.py"
    other = tmp_path / "other.py"
    target.write_text("old_rate = 2\n")
    other.write_text("old_flag = 1\n")
    commit(tmp_path)
    target.write_text("changed_rate = 7\n")
    other.write_text("other_file_payload = 6\n")
    (tmp_path / "new.py").write_text("untracked_payload = 3\n")
    steps = iter(["answer", "done"])
    runtime, provider, s1, _events = make_runtime(
        lambda name, _: {next(steps): 1} if name == "move" else {"yes": 0},
        lambda *_: say("Result."),
        scout_budget=3000,
    )
    runtime.say(question)
    await asyncio.wait_for(runtime.wait_idle(), 5)
    for text in (cue(provider.requests[0][0]), next(state for name, state in s1.asked if name == "move")):
        assert ("changed_rate" in text) == has_source
        assert "other_file_payload" not in text and "untracked_payload" not in text
        assert ("new.py" in text) != has_source
