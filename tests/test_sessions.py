"""Resuming a session (`drexcules --resume`, `--continue`): what is saved when it waits for the user, and a new runtime
going on from it with System 2's thread and System 1's timeline as they were."""

from __future__ import annotations

import asyncio
import datetime
import json
from pathlib import Path

import pytest

from conftest import FakeProvider, FakeS1, bash, say
from drexcules import sessions
from drexcules.llm.messages import SystemMessage, ToolResultMessage, UserMessage
from drexcules.runtime import Runtime, Settings
from drexcules.system1.client import System1
from drexcules.system2 import System2


def rule(name: str, state: str) -> dict[str, float]:
    if name == "move":
        return {"done": 0.9} if "has just written to the user" in state else {"answer": 0.9}
    return {"compose": 0.9, "routine": 1.0}


def runtime(cwd: Path, journal: Path, provider: FakeProvider) -> Runtime:
    return Runtime(
        System1(FakeS1(rule), timeout_s=2, attempts=1),
        System2(provider=provider, ref="fake/s2", model="s2"),
        cwd,
        Settings(scout_budget=0),
        journal=journal,
    )


@pytest.fixture
def home(tmp_path: Path, monkeypatch) -> Path:
    monkeypatch.setenv("DREXCULES_HOME", str(tmp_path / "home"))
    (tmp_path / "home" / "sessions").mkdir(parents=True)
    return tmp_path / "home" / "sessions"


async def test_resume_refreshes_old_rules_and_date_without_changing_history(tmp_path: Path, home: Path):
    rt = runtime(tmp_path, home / "new.jsonl", provider := FakeProvider(lambda *_: say("ok")))
    old = "You are an agent running inside Callosum, an agent harness. Help users inspect files."
    facts = "Working directory: /example. OS: Darwin. Today: 2020-02-20.\nProject note. Today: 2020-02-20."
    previous = UserMessage(content="Explain the weather plugin.")
    thread = [SystemMessage(content=old), SystemMessage(content=facts), previous]
    rt.resume(sessions.State(cwd=tmp_path, thread=thread), None)
    rt.start()
    try:
        rt.say("What is today's date?")
        await asyncio.wait_for(rt.wait_idle(), 5)
        messages, _ = provider.requests[0]
        assert "general-purpose" in messages[0].content and messages[2] == previous
        assert messages[1].content == facts.replace("2020-02-20", datetime.date.today().isoformat(), 1)
        assert thread[0].content == old and thread[1].content == facts
    finally:
        await rt.close()


async def test_a_resumed_session_goes_on_with_its_thread_and_timeline(tmp_path: Path, home: Path):
    project = tmp_path / "project"
    project.mkdir()
    journal = home / "20261118-120000-abc123.jsonl"
    first = runtime(project, journal, FakeProvider(lambda m, c: say("The answer is 42.")))
    first.start()
    first.say("what is the answer?")
    await asyncio.wait_for(first.wait_idle(), 10)
    await first.close()

    [saved] = sessions.listed(project)
    assert (saved.id, saved.first, saved.requests) == (journal.stem, "what is the answer?", 1)
    assert sessions.find("abc123") == journal == sessions.find("20261118-12")
    state = sessions.load(journal)
    assert state.cwd == project and [e["type"] for e in state.events if e["type"] in ("user", "agent")] == [
        "user",
        "agent",
    ]
    spent = first.s2.usage.cost_usd, first.s1.usage.asks, first.s2.calls

    provider = FakeProvider(lambda m, c: say("Yes, 42."))
    second = runtime(project, home / "new.jsonl", provider)
    second.look.seen.add("calc.py", 1, 2)
    state.seen, state.target = {"shop/cart.py": [[1, 40]]}, str(project)
    second.resume(state, journal)
    assert not (home / "new.jsonl").exists()  # the journal opened for a new session went: this one goes on
    assert (second.s2.usage.cost_usd, second.s1.usage.asks, second.s2.calls) == spent  # the spend goes on
    assert second.look.seen.covers("shop/cart.py", 1, 40) and not second.look.seen.covers("calc.py", 1, 2)
    assert second.search.target == project and second.counts == first.counts
    second.start()
    second.say("are you sure?")
    await asyncio.wait_for(second.wait_idle(), 10)
    await second.close()
    asked = [m.content for m in provider.requests[0][0] if isinstance(m, UserMessage)]
    assert any("what is the answer?" in a for a in asked) and any("are you sure?" in a for a in asked)
    users = [e.text for e in second.timeline.entries if e.kind == "user"]
    assert users == ["what is the answer?", "are you sure?"]
    events = [json.loads(line) for line in journal.read_text().splitlines()]
    assert [e["text"] for e in events if e.get("type") == "user"] == ["what is the answer?", "are you sure?"]
    assert sessions.listed(project)[0].requests == 2


async def test_a_session_journaled_before_state_files_resumes_from_the_thread_it_closed_with(
    tmp_path: Path, home: Path
):
    project = tmp_path / "project"
    project.mkdir()
    journal = home / "20261117-090000-old111.jsonl"

    def script(messages, choice):  # a command, then the answer
        return say("It printed hi.") if any(isinstance(m, ToolResultMessage) for m in messages) else bash("echo hi")

    first = runtime(project, journal, FakeProvider(script))
    first.start()
    first.say("hi")
    await asyncio.wait_for(first.wait_idle(), 10)
    await first.close()
    sessions.state_path(journal).unlink()  # as before this change: the journal alone, ending on the thread
    state = sessions.load(journal)
    assert state.cwd == project and len(state.thread) == len(first.thread)
    rebuilt = [(e["kind"], e["label"]) for e in state.timeline]
    assert rebuilt == [(e.kind, e.label) for e in first.timeline.entries if e.kind != "note"][: len(rebuilt)]
    assert [k for k, _ in rebuilt] == ["user", "call", "result", "say"]
    assert state.usage["s1"]["asks"] == first.s1.usage.asks and state.counts == first.counts
    assert state.seen == {p: [list(span) for span in spans] for p, spans in first.look.seen.spans.items()}
    (home / "20261117-100000-nope22.jsonl").write_text('{"t": 0.0, "type": "user", "text": "never closed"}\n')
    with pytest.raises(ValueError, match="cannot be resumed"):
        sessions.load(home / "20261117-100000-nope22.jsonl")
    assert [s.id for s in sessions.listed()] == [journal.stem]


def test_the_session_flags_are_pis(tmp_path: Path, home: Path):
    """-c continues this folder's latest session, -r picks one, --session takes a path or an id; they do not mix, and
    a session whose folder is gone is refused with why."""
    from drexcules.cli import parser, resumed
    from drexcules.llm.registry import ConfigError

    gone = tmp_path / "gone"
    journal = home / "20261118-120000-abc123.jsonl"
    journal.write_text('{"t": 0.0, "type": "user", "text": "hi"}\n')
    state = {"version": 1, "cwd": str(gone), "s2": "fake/s2", "s1": "s1", "phase": "idle", "request": ""}
    sessions.state_path(journal).write_text(
        json.dumps({**state, "documents": None, "elapsed": 1.0, "thread": [], "timeline": []})
    )
    args = parser().parse_args(["-r"])
    assert args.resume and resumed(args) is None  # the terminal UI lists them
    with pytest.raises(ConfigError, match="cannot be combined"):
        resumed(parser().parse_args(["-c", "--session", "abc123"]))
    with pytest.raises(ConfigError, match="no longer exists"):
        resumed(parser().parse_args(["--session", "abc123"]))
    with pytest.raises(ConfigError, match="no session to continue"):
        resumed(parser().parse_args(["-c", "--cwd", str(tmp_path)]))


async def test_resume_keeps_pending_controller_notes_but_rechecks_changed_files(tmp_path, home):
    project = tmp_path / "project"
    project.mkdir()
    source = project / "value.py"
    source.write_text("value = 40\n")
    journal = home / "new.jsonl"
    first = runtime(project, journal, FakeProvider(lambda *_: say("ok")))
    first.look.seen.add("value.py", 1, 1)
    first.inbox.append("[callosum] Verification passed.")
    await first.close()
    for path in (journal, sessions.state_path(journal)):
        assert path.stat().st_mode & 0o077 == 0
    source.write_text("value = 42\n")

    provider = FakeProvider(lambda *_: say("42"))
    second = runtime(project, journal, provider)
    second.resume(sessions.load(journal), journal)
    assert not second.look.seen.covers("value.py", 1, 1)
    second.start()
    second.say("What changed?")
    await asyncio.wait_for(second.wait_idle(), 3)
    assert "Verification passed." in provider.requests[0][0][-1].content
    await second.close()
    assert sessions.load(journal).inbox == []


def test_seen_detects_a_same_tick_rewrite_without_hashing_protected_files(tmp_path, monkeypatch):
    from drexcules.abilities.look.engine import Seen

    project = tmp_path / "project"
    project.mkdir()
    source = project / "value.py"
    source.write_text("value = 40\n")
    initial = source.stat()
    stat = Path.stat

    def same_tick(self, *args, **kwargs):
        return initial if self == source else stat(self, *args, **kwargs)

    monkeypatch.setattr(Path, "stat", same_tick)
    seen = Seen(project)
    seen.add(source.name, 1, 1)
    assert seen.covers(source.name, 1, 1)
    source.write_text("value = 42\n")
    assert not seen.covers(source.name, 1, 1)
    seen.add(source.name, 1, 1)
    source.write_text("value = 43\n")
    seen.add(source.name, 3, 3)
    assert seen.spans[source.name] == [(3, 3)]

    (project / ".env").write_text("PRIVATE=example")
    (project / "too_big").write_bytes(b" " * 1_000_001)
    (tmp_path / "elsewhere").write_text("other")
    (project / "link").symlink_to(tmp_path / "elsewhere")
    for name in (".env", "too_big", "link", "../elsewhere"):
        seen.add(name, 1, 1)
        assert len(seen.stamps[name]) == 4


def test_seen_merges_ranges_and_forgets_replaced_files(tmp_path):
    from drexcules.abilities.look.engine import Seen

    source = tmp_path / "app.py"
    source.write_text("value = 0\n")
    seen = Seen(tmp_path)
    for start, end in ((6, 8), (1, 4), (4, 6), (12, 16), (1, 1)):
        seen.add("app.py", start, end)
    assert seen.spans == {"app.py": [(1, 8), (12, 16)]}
    assert seen.covers("app.py", 1, 16, 0.8) and not seen.covers("app.py", 1, 16, 0.9)
    assert not seen.covers("app.py", 1, 100_000_000)
    fresh = tmp_path / "fresh.py"
    fresh.write_text("value = 1\n")
    fresh.replace(source)
    assert not seen.covers("app.py", 1, 8)
    seen.add("app.py", 2, 3)
    assert seen.spans == {"app.py": [(2, 3)]}
    source.unlink()
    assert not seen.covers("app.py", 2, 3)


@pytest.mark.parametrize("limit", ["requests", "dollars"])
async def test_saved_limits_apply_before_the_first_resumed_call(tmp_path, home, limit):
    journal = home / "with-limits.jsonl"
    provider = FakeProvider(lambda m, c: say("unexpected"))
    first = runtime(tmp_path, journal, provider)
    first.settings.max_requests, first.settings.budget_usd = 3, 0.05
    if limit == "requests":
        first.s1.usage.requests, first.s2.calls = 2, 1
    else:
        first.s1.usage.cost_usd, first.s2.usage.cost_usd = 0.01, 0.04
    first.start()
    await first.close()
    state = sessions.load(journal)
    second = runtime(tmp_path, journal, provider)
    second.resume(state, journal)
    assert (second.settings.max_requests, second.settings.budget_usd) == (3, 0.05)
    second.start()
    second.say("continue")
    await asyncio.wait_for(second.wait_idle(), 3)
    await second.close()
    assert second.limit_reached and not provider.requests
    assert second.s1.usage.requests == first.s1.usage.requests
    # Explicitly increasing one limit leaves the other in force.
    third = runtime(tmp_path, journal, provider)
    third.settings.max_requests = 10
    third.resume(sessions.load(journal), journal)
    assert (third.settings.max_requests, third.settings.budget_usd) == (10, 0.05)
    third.start()
    await third.close()


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("max_requests", True),
        ("max_requests", 1.5),
        ("budget_usd", 0),
        ("budget_usd", float("inf")),
        ("budget_usd", "off"),
    ],
)
async def test_invalid_saved_limits_do_not_silently_unlock_the_session(tmp_path, home, key, value):
    journal = home / "invalid-budget.jsonl"
    rt = runtime(tmp_path, journal, FakeProvider(lambda m, c: say("unexpected")))
    rt.start()
    await rt.close()
    path = sessions.state_path(journal)
    path.write_text(json.dumps({**json.loads(path.read_text()), key: value}))
    with pytest.raises(ValueError, match="saved session"):
        sessions.load(journal)


async def test_list_new_sessions_without_scanning_messages(home, tmp_path, monkeypatch):
    journal = home / "preview.jsonl"
    project = tmp_path / '"curly } λ'
    project.mkdir()
    rt = runtime(project, journal, FakeProvider(lambda *_: say("ok")))
    message = 'first \\" , "preview": 😄' * 200
    rt.start()
    rt.say(message)
    await asyncio.wait_for(rt.wait_idle(), 5)
    await rt.close()
    assert sessions.load(journal).timeline[0]["text"] == message
    monkeypatch.setattr(sessions, "_events", lambda *_: pytest.fail("list should not read large event streams"))
    [preview] = sessions.listed(project)
    assert preview.first == message[:160] and preview.requests == 1


def test_continue_reads_only_newest_matching_old_journal(home, tmp_path, monkeypatch):
    import os

    other = tmp_path / "sub"
    other.mkdir()
    for index, folder in enumerate([tmp_path, tmp_path, other]):
        journal = home / f"{index}.jsonl"
        journal.write_text('{"t": 0, "type": "user", "text": "first"}\n')
        sessions.state_path(journal).write_text(json.dumps({"cwd": str(folder)}))
        os.utime(journal, (index + 100, index + 100))
    calls = []
    read = sessions._events

    def track(journal, *args):
        calls.append(journal.stem)
        return read(journal, *args)

    monkeypatch.setattr(sessions, "_events", track)
    [newest] = sessions.listed(tmp_path, limit=1)
    assert calls == ["1"] and newest.id == "1"


def test_broken_session_does_not_hide_other_entries(home, tmp_path):
    good = home / "good.jsonl"
    good.write_text('{"t": 0, "type": "user", "text": "ok"}\n')
    sessions.state_path(good).write_text(json.dumps({"cwd": str(tmp_path)}))
    bad = home / "broken.jsonl"
    bad.write_text('{"t": 0, "type": "user"}\n')
    sessions.state_path(bad).write_text(json.dumps({"cwd": str(tmp_path)}))
    assert [r.id for r in sessions.listed()] == ["good"]
    with pytest.raises(ValueError, match="Cannot read session"):
        sessions.load(bad)


async def test_default_picker_resumes_an_earlier_session_without_moving_it(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    for key in ("DREXCULES_HOME", "DREXON_HOME", "CALLOSUM_HOME"):
        monkeypatch.delenv(key, raising=False)
    assert sessions.folder() == tmp_path / ".drexcules/sessions"
    journal = tmp_path / ".callosum/sessions/20261118-120000-legacy.jsonl"
    journal.parent.mkdir(parents=True)
    rt = runtime(tmp_path, journal, FakeProvider(lambda *_: say("42")))
    rt.start()
    rt.say("What is the answer?")
    await asyncio.wait_for(rt.wait_idle(), 5)
    await rt.close()
    assert sessions.find("legacy") == journal
    [item] = sessions.listed(tmp_path)
    assert item.journal == journal
    assert sessions.load(item.journal).timeline[0]["text"] == "What is the answer?"
    assert not sessions.folder().exists()
    drexon = tmp_path / ".drexon/sessions/20261210-120000-drexon.jsonl"
    drexon.parent.mkdir(parents=True)
    drexon.write_bytes(journal.read_bytes())
    assert sessions.find("drexon") == drexon
    monkeypatch.setenv("CALLOSUM_HOME", str(tmp_path / "isolated"))
    assert sessions.folder() == tmp_path / "isolated/sessions"
    assert not sessions.listed(tmp_path)
    with pytest.raises(ValueError, match="no session"):
        sessions.find("legacy")
    monkeypatch.setenv("DREXCULES_HOME", str(tmp_path / "new"))
    assert sessions.folder() == tmp_path / "new/sessions"
    assert not sessions.listed(tmp_path)


def test_the_same_session_directory_is_never_scanned_twice(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    for key in ("DREXCULES_HOME", "DREXON_HOME", "CALLOSUM_HOME"):
        monkeypatch.delenv(key, raising=False)
    (tmp_path / ".callosum").symlink_to(tmp_path / ".drexcules", target_is_directory=True)
    sessions.folder().mkdir(parents=True)
    journal = sessions.folder() / "20261214-000001-chosen.jsonl"
    journal.touch()
    assert sessions.find("chosen") == journal
    link = sessions.folder() / "chosen.jsonl"
    link.symlink_to(journal)
    assert sessions.find("chosen") == journal
    # A broken legacy redirect does not hide a valid match.
    (tmp_path / ".callosum").unlink()
    (tmp_path / ".callosum").symlink_to(tmp_path / ".callosum", target_is_directory=True)
    assert sessions.find("chosen") == journal
