from __future__ import annotations

import subprocess

from drexcules.tui import clipboard


def test_copy_feeds_the_native_tool_the_text(monkeypatch):
    seen = {}

    def run(command, input, **kwargs):
        seen["command"], seen["input"] = command, input
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.delenv("SSH_CONNECTION", raising=False)
    monkeypatch.delenv("SSH_TTY", raising=False)
    monkeypatch.setattr(clipboard, "TOOLS", (("fake-copy",),))
    monkeypatch.setattr(clipboard.shutil, "which", lambda name: "/bin/" + name)
    monkeypatch.setattr(clipboard.subprocess, "run", run)
    assert clipboard.copy("héllo\nworld")
    assert seen == {"command": ("fake-copy",), "input": "héllo\nworld".encode()}


def test_copy_reports_failure_and_skips_ssh(monkeypatch):
    monkeypatch.delenv("SSH_TTY", raising=False)
    monkeypatch.setattr(clipboard, "TOOLS", (("fake-copy",),))
    monkeypatch.setattr(clipboard.shutil, "which", lambda name: None)
    monkeypatch.delenv("SSH_CONNECTION", raising=False)
    assert not clipboard.copy("x")  # no tool installed
    monkeypatch.setattr(clipboard.shutil, "which", lambda name: "/bin/" + name)
    monkeypatch.setenv("SSH_CONNECTION", "1 2 3 4")
    assert not clipboard.copy("x")  # over SSH the tool would reach the wrong machine
