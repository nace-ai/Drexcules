"""The command line: what `callosum -p` takes in besides its task."""

from __future__ import annotations

import os

import pytest

from callosum.cli import with_piped


@pytest.mark.parametrize("given", ["piped", "held open", "partial", "terminal"])
def test_what_is_piped_in_goes_with_the_task(given, capsys):
    """`git diff | callosum -p "review this"` dropped the diff. Nothing is read from a terminal, nor waited on for good
    from a pipe a parent holds open and never writes to."""
    read, write = os.openpty() if given == "terminal" else os.pipe()
    if given in ("piped", "partial"):
        os.write(write, b"KeyError: 'done'\n")
        if given == "piped":
            os.close(write)
    with os.fdopen(read) as stdin:
        task = with_piped("explain this error", stdin, wait_s=0.2)
    if given == "piped":
        assert task == "explain this error\n\nKeyError: 'done'"
    else:
        os.close(write)
        if given == "partial":
            assert task == "explain this error\n\nKeyError: 'done'\n[stdin cut after 0.2s before EOF]"
            assert "before EOF" in capsys.readouterr().err
        else:
            assert task == "explain this error"
            assert ("nothing came on stdin" in capsys.readouterr().err) == (given == "held open")


def test_piped_input_is_bounded_and_decodes_split_unicode(tmp_path, monkeypatch, capsys):
    import callosum.cli as cli

    path = tmp_path / "input"
    content = "a" * 8191 + "€" + "b" * 100
    path.write_text(content, encoding="utf-8")
    with path.open(encoding="utf-8") as stdin:
        assert with_piped("review", stdin) == f"review\n\n{content}"
    monkeypatch.setattr(cli, "PIPED_CHARS", 8192)
    with path.open(encoding="utf-8") as stdin:
        assert with_piped("review", stdin) == f"review\n\n{content[:8192]}\n[stdin cut at 8,192 characters]"
    assert "cut at 8,192" in capsys.readouterr().err


@pytest.fixture
def invoke(monkeypatch, capsys, tmp_path):
    import sys

    from callosum import cli
    from callosum.environment import CREDENTIALS

    monkeypatch.chdir(tmp_path)
    for key in (*CREDENTIALS, "CALLOSUM_SYSTEM1", "CALLOSUM_SYSTEM2", "DREX_BASE_URL", "ANTHROPIC_BASE_URL"):
        monkeypatch.delenv(key, raising=False)

    def run(*argv):
        monkeypatch.setattr(sys, "argv", ["callosum", *argv])
        with pytest.raises(SystemExit) as exc:
            cli.main()
        out, err = capsys.readouterr()
        return exc.value.code, out, err

    return run


def test_doctor_reports_all_missing_keys_without_a_request(invoke, tmp_path, monkeypatch):
    import socket

    monkeypatch.setattr(socket, "getaddrinfo", lambda *a: pytest.fail("doctor should not use the network"))
    status, out, _ = invoke("--doctor")
    assert status == 1
    assert "DREX_API_KEY" in out and "ANTHROPIC_API_KEY" in out
    assert "https://console.nace.ai/dashboard" in out and "API Keys" in out
    assert not list(tmp_path.iterdir())


def test_doctor_json_honors_model_and_key_alias_without_showing_secrets(invoke, monkeypatch):
    import json

    monkeypatch.setenv("NACE_API_KEY", "fake-secret")
    monkeypatch.setenv("CALLOSUM_SYSTEM2", "openai/something")
    monkeypatch.setenv("DREX_BASE_URL", "https://test.invalid/fake-secret")
    status, out, err = invoke("--doctor", "--json", "-m", "ollama/local-model")
    assert status == 0 and json.loads(out)["ok"]
    assert "fake-secret" not in out + err
    assert "ollama/local-model" in out and "drex-latest" in out
    monkeypatch.setenv("FIREWORKS_API_KEY", "fake-secret")
    status, out, _ = invoke("--doctor", "--system1", "decisions:test-model")
    assert "fireworks" in out and "CALLOSUM_SYSTEM2" in out and "fake-secret" not in out
    assert status == 1 and "OPENAI_API_KEY" in out and "OPENROUTER_API_KEY" in out


def test_doctor_handles_broken_settings_offline(invoke, monkeypatch):
    monkeypatch.setenv("DREX_API_KEY", "fake")
    monkeypatch.setenv("DREX_BASE_URL", "bad-host/secret-value")
    status, out, err = invoke("--doctor", "--cwd", "nowhere", "--model", "typo")
    assert status == 1
    assert "DREX_BASE_URL" in out and "provider/model" in out and "nowhere" in out
    assert "secret-value" not in out + err


@pytest.mark.parametrize(
    "argv",
    [
        ("--max-steps", "0"),
        ("--scout-budget", "-1"),
        ("--forget-above", "-2"),
        ("--say", "later:check", "-p", "test"),
        ("--say", "nan:invalid", "-p", "test"),
        ("--say", "-1:early", "-p", "test"),
        ("--say", "3:  ", "-p", "test"),
        ("--say", "3:hi"),
        ("--json",),
        ("--cwd", "nowhere"),
        ("--doctor", "-p", "task"),
        ("-p", "task", "more"),
        ("-p", "   "),
    ],
)
def test_bad_options_fail_before_startup(invoke, argv):
    status, _, err = invoke(*argv)
    assert status == 2
    assert "DREX_API_KEY" not in err and "Traceback" not in err


def test_missing_live_key_points_to_setup(invoke):
    status, _, err = invoke("-p", "hello")
    assert status == 2
    assert "DREX_API_KEY" in err and "--doctor" in err and "Traceback" not in err
