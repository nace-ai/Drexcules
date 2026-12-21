"""Recognize local test runs and summaries where a shell's exit status can be misleading."""

from __future__ import annotations

import ast
import re

from drexcules.commands import allowed_programs, split_commands, strip_heredocs
from drexcules.python_source import parse_source

# Match a runner at a command boundary. Do not reinterpret a log viewer or a data pipeline as a test.
RUNNER = re.compile(
    r"(?:^|&&|[;\n])\s*(?:[\w./-]+=\S+\s+)*(?:uv\s+run\s+(?:--(?:no-sync|isolated|offline|frozen|locked)\s+)*)?"
    r"(?:[\w./-]+/)?(?:(?:python(?:3(?:\.\d+)?)?\s+-m\s+)?(?:pytest|unittest)|"
    r"node\s+--test|(?:go|cargo|bun)\s+test|(?:npm|pnpm|yarn)\s+(?:run\s+)?test|"
    r"(?:npx\s+)?(?:jest|vitest)|g?make\s+(?:check|test|tests))(?=$|[\s;&|])"
)
ANSI = re.compile(r"\x1b\[[0-9;]*m")
# Limit matches to summary lines. A traceback or an expected error printed during a passing test is data.
FAILED = re.compile(
    r"^(?:FAILED \((?:failures|errors)=|FAIL(?:\s|$)|test result: FAILED\b|g?make(?:\[\d+\])?: \*\*\* |"
    r"(?:=+ *)?(?:no tests ran\b|(?:Tests?:\s*|Test Files\s+|Tests\s+)?(?:\d+ [\w-]+,\s*)*"
    r"[1-9]\d* (?:failed|errors?)(?:,| in \d| +[=(]|$)))"
)
NODE = re.compile(r"^[#ℹ]\s+(tests|pass|fail|cancelled|skipped|todo)\s+(\d{1,12})$")
GO = re.compile(r"^ok\s+\S+\s+(?:\d+(?:\.\d+)?s|\(cached\))$")
CARGO = re.compile(r"^test result: ok\. (\d{1,12}) passed; \d+ failed\b")
EMPTY = "No tests ran."


MISSING_COMMAND = re.compile(r"^(?:[\w./-]*/)?bash: (?:line \d+: )?([\w./+-]{1,180}): command not found$", re.M)


def missing_command(command: str, output: str) -> str:
    """A later success can hide an earlier missing program in a compound command.

    Require a shell diagnostic and a matching invocation. Leave explicit
    fallbacks and printed examples alone.
    """
    if "command not found" not in output or "||" in command:
        return ""
    for missing in MISSING_COMMAND.finditer(output):
        program = missing[1]
        if re.search(rf"(?:^|;|&&)\s*{re.escape(program)}(?=$|[\s;|<>])", command, re.M):
            return program
    return ""


def _node(counts: dict[str, int]) -> tuple[bool, str]:
    counts = {"passed": counts["pass"], "failed": counts["fail"], **counts}
    detail = ", ".join(
        f"{counts[k]} {k}" for k in ("passed", "failed", "cancelled", "skipped", "todo") if counts.get(k)
    )
    if not counts["tests"] or not (counts["pass"] or counts["fail"] or counts.get("cancelled")):
        return True, f"{EMPTY} {detail}".strip()
    return bool(counts["fail"] or counts.get("cancelled")), detail


def outcome(output: str) -> tuple[bool, str]:
    """Prefer the runner's summary to timing, wrapper messages and trailing empty packages.

    The first value flags a reported failure or an empty suite. The process exit status
    is checked separately. A passing summary can never override a nonzero exit.
    """
    lines = [clean for line in output.splitlines() if (clean := ANSI.sub("", line).strip())]
    failures = [line for line in lines if FAILED.match(line)]
    if failures:
        tail = failures[-1]
        if tail == "FAIL" and len(failures) > 1:
            tail = failures[-2]
        return True, tail
    ran = [line for line in lines if re.match(r"Ran \d+ tests? in ", line)]
    if ran and "OK" in lines:
        ran_tests = [s for s in ran if not s.startswith("Ran 0 ")]
        return not ran_tests, (f"{ran_tests[-1]} · OK" if ran_tests else ran[-1])
    node = {m[1]: int(m[2]) for line in lines if (m := NODE.fullmatch(line))}
    if {"tests", "pass", "fail"} <= node.keys():
        return _node(node)
    if packages := [line for line in lines if GO.fullmatch(line)]:
        return False, packages[-1] if len(packages) == 1 else f"{len(packages)} packages passed"
    if any(re.match(r"^\?\s+\S+\s+\[no test files\]$", line) for line in lines):
        return True, EMPTY
    if cargo := [int(m[1]) for line in lines if (m := CARGO.match(line))]:
        return (False, f"{sum(cargo)} passed") if sum(cargo) else (True, EMPTY)
    tail = lines[-1] if lines else ""
    if tail.startswith("[exit ") and len(lines) > 1:
        tail = f"{lines[-2]} {tail}"
    return False, tail


# Only for reporting what ran. A script is still subject to the guard, and is
# never added to the set of commands the controller can repeat on its own.
PYTHON_INPUT = re.compile(r"""(?:cd\s+[\w./-]+\s*(?:&&|;)\s*)?(python(?:3(?:\.\d+)?)?)\s+-\s*<<\s*(['"])(\w+)\2""")
FILE_EFFECTS = frozenset(
    {
        "write",
        "writelines",
        "write_text",
        "write_bytes",
        "open",
        "save",
        "dump",
        "touch",
        "remove",
        "unlink",
        "rename",
        "replace",
        "mkdir",
        "rmtree",
        "move",
        "copyfile",
        "exec",
        "eval",
        "system",
        "run",
        "Popen",
        "call",
    }
)


def python_input(command: str) -> tuple[str, str] | None:
    """Return the interpreter and source of a single quoted Python heredoc."""
    if len(command) > 32_000:
        return None
    head, sep, body = command.strip().partition("\n")
    if not sep or not (match := PYTHON_INPUT.fullmatch(head.strip())):
        return None
    source, _, end = body.rpartition("\n")
    if end != match[3] or end in source.splitlines():
        return None
    return match[1], source


def inline_check(command: str) -> str:
    """Recognize one quoted Python heredoc that exercises code via top-level assertions.

    A declaration, assertion inside an uncalled test, or literal in an edit script
    is insufficient. This describes evidence in a completed command, not its safety.
    """
    if not (script := python_input(command)):
        return ""
    interpreter, source = script
    try:
        tree = parse_source(source)
    except (SyntaxError, ValueError, RecursionError):
        return ""
    if not any(isinstance(n, ast.Assert) and not isinstance(n.test, ast.Constant) for n in tree.body):
        return ""
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn = node.func
            name = fn.id if isinstance(fn, ast.Name) else fn.attr if isinstance(fn, ast.Attribute) else ""
            if name in FILE_EFFECTS:
                return ""
    return f"{interpreter} - (inline assertions)"


# A command sent through a shell or project runner can have its own pipeline.
# Outer pipefail cannot see that pipeline. Interpret only clear test summaries
# and never use this check to approve, modify or replay a command.
_SCRIPT = re.compile(
    r"(?:^|&&|[;\n])\s*(?:(?:[\w./-]+/)?python(?:3(?:\.\d+)?)?\s+)?(?:[\w./-]+/)?"
    r"(?:run_?tests\.py|(?:manage\.py|-m\s+django)\s+test)(?=$|[\s;&|])"
)


def wrapped_runner(command: str) -> bool:
    """Identify an invocation, excluding quoted log messages and heredoc payloads."""
    if not any(word in command for word in ("test", "check", "jest")):
        return False
    text = strip_heredocs(command)
    if not text:
        return False
    allowed = allowed_programs()
    for words in split_commands(text) or []:
        if _SCRIPT.match(" ".join(words)):
            return True
        prog, *args = words
        binary = prog.rsplit("/", 1)[-1]
        body = ""
        if binary in {"bash", "sh", "zsh", "dash"}:
            if len(args) >= 2 and args[0] in ("-c", "-lc", "-ec", "-euc"):
                body = args[1]
        elif binary in allowed and args:
            # A project can supply a test relay that takes one quoted command.
            body = args[0]
        if body and (RUNNER.search(body) or _SCRIPT.search(body)):
            return True
    return False
