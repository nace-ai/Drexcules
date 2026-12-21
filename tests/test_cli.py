"""The command line: what `drexcules -p` takes in besides its task."""

from __future__ import annotations

import os

import pytest

from drexcules.cli import with_piped


@pytest.mark.parametrize("given", ["piped", "held open", "partial", "terminal"])
def test_what_is_piped_in_goes_with_the_task(given, capsys):
    """`git diff | drexcules -p "review this"` dropped the diff. Nothing is read from a terminal, nor waited on for good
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
    import drexcules.cli as cli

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

    from drexcules import cli
    from drexcules.environment import CREDENTIALS

    monkeypatch.chdir(tmp_path)
    for key in (
        *CREDENTIALS,
        "DREXCULES_SYSTEM1",
        "DREXCULES_SYSTEM2",
        "DREXON_SYSTEM1",
        "DREXON_SYSTEM2",
        "CALLOSUM_SYSTEM1",
        "CALLOSUM_SYSTEM2",
        "DREX_BASE_URL",
        "ANTHROPIC_BASE_URL",
    ):
        monkeypatch.delenv(key, raising=False)

    def run(*argv):
        monkeypatch.setattr(sys, "argv", ["drexcules", *argv])
        with pytest.raises(SystemExit) as exc:
            cli.main()
        out, err = capsys.readouterr()
        return exc.value.code, out, err

    return run


def test_help_starts_with_an_offline_path_and_uses_valid_example_commands(invoke, tmp_path, monkeypatch):
    import shlex

    from drexcules.cli import parser, validate

    monkeypatch.setenv("COLUMNS", "80")
    monkeypatch.setenv("NO_COLOR", "1")
    status, out, err = invoke("--help")
    assert status == 0 and not err
    first = "\n".join(out.splitlines()[:20])
    assert all(word in first for word in ("--demo", "--doctor", "--inspect", "-p TASK"))
    assert "--no-gate" not in out and "--budget-usd" in out and "--max-requests" in out
    assert "--review MODE" in out
    assert parser().parse_args([]).review == "off"
    assert parser().parse_args(["--review", "back"]).review == "back"
    assert "hundreds of decisions" in " ".join(out.split())
    assert "Both models can see project content" in out
    examples = [line for line in out.splitlines() if line.startswith("  drexcules ")]
    assert len(examples) >= 3
    for line in examples:
        validate(parser().parse_args(shlex.split(line)[1:]))
    assert not list(tmp_path.iterdir())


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
    monkeypatch.setenv("DREXCULES_SYSTEM2", "openai/something")
    monkeypatch.setenv("DREX_BASE_URL", "https://test.invalid/fake-secret")
    status, out, err = invoke("--doctor", "--json", "-m", "ollama/local-model")
    assert status == 0 and json.loads(out)["ok"]
    assert "fake-secret" not in out + err
    assert "ollama/local-model" in out and "drex-latest" in out
    monkeypatch.setenv("FIREWORKS_API_KEY", "fake-secret")
    status, out, _ = invoke("--doctor", "--system1", "decisions:test-model")
    assert "fireworks" in out and "DREXCULES_SYSTEM2" in out and "fake-secret" not in out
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
        ("--max-requests", "0"),
        ("--budget-usd", "nan"),
        ("--budget-usd", "inf"),
        ("--budget-usd", "0"),
        ("--budget-usd", "-0.1"),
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


def test_first_launch_shows_both_requirements_and_an_offline_start(invoke, monkeypatch, tmp_path):
    import socket

    monkeypatch.setattr(socket, "getaddrinfo", lambda *a: pytest.fail("offline setup must not connect"))
    monkeypatch.setenv("OPENAI_API_KEY", "do-not-echo-this-key")
    code, out, err = invoke()
    assert code == 2 and not out
    assert "DREX_API_KEY" in err and "ANTHROPIC_API_KEY" in err
    assert "https://console.nace.ai/dashboard" in err
    assert "--demo" in err and "--doctor" in err
    assert "openai" in err.lower() and "do-not-echo-this-key" not in err
    assert not list(tmp_path.iterdir())


def test_narrow_setup_preserves_links_and_variable_names(invoke, monkeypatch):
    monkeypatch.setenv("COLUMNS", "62")
    status, out, _ = invoke("--doctor", "--cwd", os.sep)
    assert status == 1
    assert "https://console.nace.ai/dashboard" in out and "$ANTHROPIC_API_KEY" in out
    assert max(len(s) for s in out.splitlines() if s.startswith("  ")) <= 62


def test_first_launch_respects_selected_local_generator(invoke):
    code, out, err = invoke("-m", "ollama/local-model")
    assert code == 2 and not out
    assert "DREX_API_KEY" in err and "ANTHROPIC_API_KEY" not in err


def test_missing_live_key_points_to_setup(invoke):
    status, _, err = invoke("-p", "hello")
    assert status == 2
    assert "DREX_API_KEY" in err and "--doctor" in err and "Traceback" not in err


def test_demo_is_an_offline_isolated_real_repair(invoke, tmp_path, monkeypatch):
    import json
    import socket

    from drexcules import demo

    monkeypatch.setenv("DREX_API_KEY", "private-placeholder")
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a: pytest.fail("demo must not connect"))
    marker = tmp_path / "shipping.py"
    marker.write_text("user work")
    status, out, err = invoke("--demo", "--json", "--cwd", str(tmp_path))
    assert status == 0 and "private-placeholder" not in out + err
    assert list(tmp_path.iterdir()) == [marker]
    assert marker.read_text() == "user work"
    assert os.environ["DREX_API_KEY"] == "private-placeholder"
    events = list(map(json.loads, out.splitlines()))
    assert events[0]["type"] == "demo" and events[0]["text"] == demo.TITLE
    assert events[-1]["type"] == "finished" and not events[-1]["stopped"]
    assert events[-1]["s2_calls"] == 1 and events[-1]["s1_failed"] == 0
    assert [e["action"] for e in events if e["type"] == "decision"] == ["check", "edit", "check", "done"]
    counters = {"s1_questions": 13, "s1_requests": 4, "s2_calls": 1, "model_requests": 5}
    for key, value in counters.items():
        assert events[-1]["this_request"][key] == events[-1][key] == value
    starts = [e for e in events if e["type"] == "tool_start"]
    assert [e.get("owner") or e["name"] for e in starts] == ["check", "edit", "check"]
    assert starts[0]["summary"] == starts[-1]["summary"] == "python3 -m unittest -q"
    first, fix, last = [e for e in events if e["type"] == "tool_done"]
    assert not first["ok"] and "AssertionError" in first["content"]
    assert ">= FREE_SHIPPING" in fix["change"]["preview"]
    assert last["ok"] and "Ran 3 tests" in last["content"]
    # A check and the evidence selection in the same decision both stand.
    edit = next(i for i, e in enumerate(events) if e["type"] == "s2_start")
    opened = [p["path"] for e in events[:edit] if e["type"] == "look" for p in e["shown"]]
    assert sorted(opened) == sorted(demo.FILES)
    assert any(e.get("receipt") and "shipping.py" in e["text"] for e in events)


def test_demo_rejects_live_requests_and_sessions(invoke):
    for argv in (["-p", "other"], ["--session", "foo"], ["--say", "1:stop"], ["--doctor"], ["custom prompt"]):
        status, _, err = invoke("--demo", *argv)
        assert status == 2 and "offline" in err


def test_demo_transcript_is_compact_and_decisions_can_be_expanded(invoke):
    status, out, _ = invoke("--demo")
    assert status == 0 and "S2 1 generation" in out
    assert "AssertionError: 55 != 50" in out and "Ran 3 tests" in out
    assert "+    return 0 if subtotal >=" in out and "1.00" not in out
    status, out, _ = invoke("--demo", "--verbose")
    assert status == 0 and "check 1.00" in out


def test_quiet_output_keeps_only_the_answer_and_strips_terminal_controls(capsys):
    from drexcules.terminal import AnswerOnly

    printer = AnswerOnly()
    printer({"type": "user", "text": "Question"})
    printer({"type": "agent", "kind": "speak", "text": "Still working"})
    printer({"type": "agent", "kind": "answer", "text": "A draft"})
    printer({"type": "s1_error", "text": "Connection failed"})
    printer({"type": "agent", "kind": "done", "text": "Final answer\x1b[0m\x07"})
    printer({"type": "finished"})
    out, err = capsys.readouterr()
    assert out.startswith("Final answer") and "\x1b" not in out and "\x07" not in out
    assert err == "Connection failed\n"


def test_module_command_uses_the_installed_cli(tmp_path):
    import subprocess
    import sys

    from drexcules import __version__

    result = subprocess.run(
        [sys.executable, "-m", "drexcules", "--version"],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == f"drexcules {__version__}"
    assert not result.stderr


@pytest.mark.parametrize("option", ["--help", "--version"])
def test_information_needs_only_the_standard_library(option, tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    import drexcules

    # A fresh interpreter without site packages catches eager client, UI or runtime imports.
    source = Path(drexcules.__file__).resolve().parents[1]
    result = subprocess.run(
        [sys.executable, "-S", "-m", "drexcules", option],
        cwd=tmp_path,
        env={"PYTHONPATH": str(source), "PYTHONUTF8": "1"},
        capture_output=True,
        text=True,
        check=True,
    )
    expected = f"drexcules {drexcules.__version__}" if option == "--version" else "drexcules --demo"
    assert expected in result.stdout
    assert not result.stderr


def test_prices_mark_unknown_or_incomplete_bills():
    from drexcules.terminal import price_label

    assert price_label(0, 0) == ""
    assert price_label(0, 1) == "cost unavailable"
    assert price_label(0.000004, 0) == "<$0.0001"
    assert price_label(0.00004, 1) == "<$0.0001 (partial)"
    assert price_label(0.0001, 0) == "~$0.0001"
    assert price_label(0.062, 2) == "~$0.0620 (partial)"
    assert price_label(0.062, 0) == "~$0.0620"


@pytest.mark.parametrize("value", ["bad-price", "nan", "-0.1", "inf"])
def test_doctor_diagnoses_invalid_price_offline(invoke, monkeypatch, value):
    monkeypatch.setenv("DREXCULES_S1_PRICE", value)
    monkeypatch.setenv("DREX_API_KEY", "test")
    status, out, err = invoke("--doctor", "-m", "ollama/local-model")
    assert status == 1
    assert "DREXCULES_S1_PRICE" in out and "Traceback" not in err


def test_demo_enforces_the_request_limit_and_reports_a_nonzero_exit(invoke):
    import json

    status, out, err = invoke("--json", "--demo", "--max-requests", "1")
    assert status == 1 and not err
    records = [json.loads(line) for line in out.splitlines()]
    assert [r["reason"] for r in records if r["type"] == "limit"] == ["max_requests"]
    last = records[-1]
    assert last["type"] == "finished" and last["limit_reached"] and last["model_requests"] == 1


def test_tree_walk_extra_is_needed_only_when_requested(invoke, monkeypatch):
    import json

    from drexcules.abilities import search

    original = search.importlib.util.find_spec
    monkeypatch.setattr(
        search.importlib.util, "find_spec", lambda name, *a, **kw: None if name == "scipy" else original(name, *a, **kw)
    )
    monkeypatch.setenv("DREX_API_KEY", "fake")
    args = "--doctor", "--json", "-m", "ollama/local-model"
    for flag, code, state in [("--walk", 1, "error"), ("--no-walk", 0, "info")]:
        status, out, _ = invoke(*args, flag)
        assert status == code
        row = next(r for r in json.loads(out)["checks"] if r["name"] == "Tree walk")
        assert row["state"] == state and "drexcules[walk]" in row["detail"]
    status, out, err = invoke("--walk", "-p", "find a function")
    assert status != 0 and "drexcules[walk]" in err + out


def test_web_search_requires_opt_in_even_with_a_key(invoke, monkeypatch):
    from drexcules.cli import parser

    monkeypatch.setenv("TAVILY_API_KEY", "sensitive-value")
    assert not parser().parse_args([]).web_search
    assert parser().parse_args(["--web-search"]).web_search
    assert not parser().parse_args(["--web-search", "--no-web-search"]).web_search
    _, out, _ = invoke("--doctor")
    assert "opt in with --web-search" in out and "sensitive-value" not in out
    _, out, _ = invoke("--doctor", "--web-search")
    assert "Tavily" in out and "sensitive-value" not in out
    monkeypatch.setenv("TAVILY_API_KEY", "  ")
    status, out, _ = invoke("--doctor", "--web-search")
    assert status and "Set TAVILY_API_KEY" in out


def test_drexcules_settings_override_legacy_model_selection(invoke, monkeypatch):
    monkeypatch.setenv("DREX_API_KEY", "test")
    monkeypatch.setenv("CALLOSUM_SYSTEM1", "drex-older")
    monkeypatch.setenv("CALLOSUM_SYSTEM2", "ollama/old-model")
    status, out, _ = invoke("--doctor", "--json")
    assert status == 0 and "drex-older" in out and "ollama/old-model" in out
    monkeypatch.setenv("DREXCULES_SYSTEM1", "drex-latest")
    monkeypatch.setenv("DREXCULES_SYSTEM2", "ollama/new-model")
    status, out, _ = invoke("--doctor", "--json")
    assert status == 0 and "drex-latest" in out and "ollama/new-model" in out
    assert "drex-older" not in out and "old-model" not in out


def test_drexon_settings_still_apply_and_override_callosum(invoke, monkeypatch):
    monkeypatch.setenv("DREX_API_KEY", "test")
    monkeypatch.setenv("CALLOSUM_SYSTEM2", "ollama/oldest-model")
    monkeypatch.setenv("DREXON_SYSTEM2", "ollama/drexon-model")
    status, out, _ = invoke("--doctor", "--json")
    assert status == 0 and "ollama/drexon-model" in out and "oldest-model" not in out


def test_empty_drexcules_permissions_override_older_allow_lists(monkeypatch):
    from drexcules.commands import allowed_programs
    from drexcules.environment import process_env

    monkeypatch.setenv("DREX_API_KEY", "fake")
    monkeypatch.setenv("CALLOSUM_ALLOW", "local-check")
    monkeypatch.setenv("CALLOSUM_PASS_ENV", "DREX_API_KEY")
    monkeypatch.setenv("DREXCULES_ALLOW", "")
    monkeypatch.setenv("DREXCULES_PASS_ENV", "")
    assert not allowed_programs()
    assert "DREX_API_KEY" not in process_env()


@pytest.mark.parametrize("width", [40, 47, 64, 80])
def test_setup_keeps_the_offline_commands_and_link_intact(invoke, monkeypatch, width):
    monkeypatch.setenv("COLUMNS", str(width))
    status, _, err = invoke()
    assert status == 2
    assert "https://console.nace.ai/dashboard" in err and "API Keys" in err
    assert all(f"drexcules --{cmd}" in err for cmd in ("doctor", "demo"))
    assert max(map(len, err.splitlines())) <= width


def test_doctor_needs_the_pdf_reader_even_when_ocr_is_present(invoke, monkeypatch):
    import json

    from drexcules.workspace import extract

    monkeypatch.setattr(extract, "missing", lambda: ["pymupdf"])
    monkeypatch.setattr(extract, "ocr_available", lambda: True)
    _, out, _ = invoke("--doctor", "--json")
    details = {row["name"]: row["detail"] for row in json.loads(out)["checks"]}
    assert "optional" in details["Scanned PDFs"] and "[workspace,ocr]" in details["Scanned PDFs"]
    assert "Drexcules checkout" in details["Extras"]
    assert "uv tool install --force '.[workspace,ocr" in details["Extras"]
    assert "install 'drexcules[" not in extract.INSTALL
    assert "Drexcules checkout" in extract.INSTALL and "'.[workspace,ocr]'" in extract.INSTALL


@pytest.mark.parametrize(
    "documents,ocr,tree,request_walk,expected",
    [
        (False, False, False, False, "workspace"),
        (False, False, False, True, "walk"),
        (True, False, False, True, "workspace,walk"),
        (True, False, False, False, "workspace,ocr"),
        (False, True, True, False, "workspace,ocr,walk"),
        (True, True, False, False, "workspace,ocr,walk"),
        (True, True, True, True, None),
    ],
)
def test_doctor_example_keeps_installed_extras(invoke, monkeypatch, documents, ocr, tree, request_walk, expected):
    import json

    from drexcules.abilities import search
    from drexcules.workspace import extract

    monkeypatch.setattr(extract, "missing", lambda: [] if documents else ["pymupdf"])
    monkeypatch.setattr(extract, "ocr_available", lambda: ocr)
    monkeypatch.setattr(search, "walk_issue", lambda: "" if tree else "missing")
    _, out, _ = invoke("--doctor", "--json", "--walk" if request_walk else "--no-walk")
    details = {row["name"]: row["detail"] for row in json.loads(out)["checks"]}
    if expected is None:
        assert "Extras" not in details
    else:
        assert details["Extras"].endswith(f"uv tool install --force '.[{expected}]'")
