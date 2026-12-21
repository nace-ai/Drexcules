"""The local scout must stay bounded and find code even when search tools are missing."""

import asyncio
import subprocess
import sys
from pathlib import Path

import pytest

from drexcules.abilities.look import lexical, scout
from drexcules.abilities.look.scout import Term


@pytest.mark.parametrize("backend", ["native", "rg"])
async def test_multiple_terms_share_the_scan_and_match_by_type(tmp_path, monkeypatch, backend):
    if backend == "rg" and not scout.RG:
        pytest.skip("requires ripgrep")
    (tmp_path / "calc.py").write_text("foo Foo foo foo2 2foo XYZ FooBAZ\n")
    (tmp_path / "also.py").write_text("foo2 Xfoo yfoo fooé éfoo foo_ _foo\n")
    (tmp_path / "b.mp3").write_text("foo\n")
    (tmp_path / "credentials.json").write_text("foo\n")
    (tmp_path / ".env.py").write_text("foo\n")
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "node_modules/bad.py").write_text("foo\n")
    (tmp_path / "ignore.noindex").mkdir()
    (tmp_path / "ignore.noindex/bad.py").write_text("foo\n")
    (tmp_path / "linked.py").symlink_to(tmp_path / "calc.py")
    ts = [Term("foo", 2, True), Term("Foo", 2, True), Term("baz", 1, False, True), Term("2foo XYZ", 1, False)]
    if backend == "native":
        # No git or grep binaries are available. All four terms use the same bytes.
        monkeypatch.setenv("PATH", str(tmp_path / "nowhere"))
        counts = lexical.scan(tmp_path, ts, scout.SOURCE)
    else:
        counts = await lexical.counts(tmp_path, scout.RG, ts[:2], scout.SOURCE, word=True)
        counts.update(await lexical.counts(tmp_path, scout.RG, ts[2:3], scout.SOURCE, plain=True))
        counts.update(await lexical.counts(tmp_path, scout.RG, ts[3:], scout.SOURCE))
    assert counts == {term: {"calc.py": n} for term, n in [("foo", 2), ("Foo", 1), ("2foo XYZ", 1), ("baz", 1)]}


async def test_fallback_sees_new_files_but_not_ignored_files_in_git(tmp_path, monkeypatch):
    await asyncio.to_thread(subprocess.run, ["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / ".gitignore").write_text("ignored.py\n")
    for name in ("ignored", "tracked", "untracked"):
        (tmp_path / (name + ".py")).write_text("def settle_account(): pass")
    await asyncio.to_thread(subprocess.run, ["git", "add", "tracked.py"], cwd=tmp_path, check=True)
    monkeypatch.setattr(scout, "RG", None)
    paths = await lexical.tracked(tmp_path)
    assert paths == ["tracked.py"]
    _, _, _, files = await scout._shortlist(tmp_path, [Term("settle_account", 2, True)])
    assert files == ["tracked.py", "untracked.py"]


def test_python_fallback_counts_each_file_once_and_honors_caps(tmp_path, monkeypatch):
    opened = []
    old = Path.open

    def watch(p, *args, **kwargs):
        opened.append(p.name)
        return old(p, *args, **kwargs)

    for name, content in (("a", "foo and bar"), ("b", "bar"), ("c", "foo\x00"), ("d", "bar" * 200)):
        (tmp_path / (name + ".py")).write_text(content)
    monkeypatch.setattr(Path, "open", watch)
    monkeypatch.setattr(lexical, "MAX_FILE", 50)
    ts = [Term("foo", 2, True), Term("bar", 1, True)]
    got = lexical.scan(tmp_path, ts, scout.SOURCE)
    assert got == {"foo": {"a.py": 1}, "bar": {"a.py": 1, "b.py": 1}}
    assert opened == ["a.py", "b.py", "c.py"]
    for limit in ("MAX_FILES", "MAX_BYTES", "MAX_PAIRS", "SCAN_SECONDS"):
        with monkeypatch.context() as options:
            options.setattr(lexical, limit, 0)
            opened.clear()
            assert not lexical.scan(tmp_path, ts, scout.SOURCE)
            assert not opened


async def test_output_limit_stops_the_subprocess_and_filters_incomplete_records(tmp_path, monkeypatch):
    monkeypatch.setattr(lexical, "OUTPUT_BYTES", 4096)
    payload = await asyncio.wait_for(
        lexical.output(sys.executable, "-c", "import sys; sys.stdout.buffer.write(b'x'*10_000_000)", cwd=tmp_path), 10
    )
    assert payload == b"x" * 4096

    async def cut(*args, **kwargs):
        return b"full name.py\0nested/box.py\0half.py"

    monkeypatch.setattr(lexical, "output", cut)
    assert await lexical.tracked(tmp_path) == ["full name.py", "nested/box.py"]


async def test_cancelling_the_scout_reaps_its_process(tmp_path, monkeypatch):
    actual = asyncio.create_subprocess_exec
    seen = asyncio.get_running_loop().create_future()

    async def launch(*args, **kwargs):
        proc = await actual(*args, **kwargs)
        seen.set_result(proc)
        return proc

    monkeypatch.setattr(asyncio, "create_subprocess_exec", launch)
    task = asyncio.create_task(lexical.output(sys.executable, "-c", "import time; time.sleep(30)", cwd=tmp_path))
    proc = await asyncio.wait_for(seen, 10)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await asyncio.wait_for(task, 10)
    assert proc.returncode is not None


def test_malformed_terms_do_not_disable_the_search():
    ts = scout.terms("Find create_session here and in " + ("Z" * 200_000) + ".py " + "Z" * 50_000)
    assert ts and "create_session" in [t.text for t in ts]
    assert all(len(t.text) <= 256 and not set("\x00\n\r") & set(t.text) for t in ts)
