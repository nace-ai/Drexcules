"""The closed set of local checks System 1 can offer, without asking for a generated command.

The runner and arguments come from the harness. A manifest supplies evidence of the
project type, never shell text. Custom commands stay with the generator.
"""

from __future__ import annotations

import json
import re
import shlex
from dataclasses import dataclass
from itertools import islice
from pathlib import Path

from callosum.abilities.guard.shell import plainly_safe
from callosum.tools import Job, check_part, command_of, summary, writes
from callosum.verification import INCIDENTAL
from callosum.workspace.job import too_broad

PYTEST_FILE = re.compile(r"(?:test_.*|.*_test)\.py$")
PYTHON_CHECK = re.compile(r"(?:check|test|verify)(?:_\w+)?\.py$")
JS = {".js", ".ts", ".tsx", ".jsx", ".mjs", ".cjs", ".mts", ".cts"}


START_WITH_TESTS = re.compile(
    r"^(?:please\s+)?(?:re-?run|run|execute)\s+(?:all\s+)?(?:the\s+)?(?:project\s+)?(?:tests|test suite)"
    r"(?=[.!,]?(?:$|\s+(?:first\b|and\b|then\b|to\s+reproduce\b)))",
    re.I,
)
FULL_SUITE = re.compile(r"\b(?:all|full|entire|whole)\s+(?:the\s+)?(?:tests|test suite|suite)\b", re.I)
# An explicit request to skip verification takes precedence over offering one.
SKIP = re.compile(
    r"\b(?:(?:don['’]t|do not|never|without)\s+(?:run(?:ning)?|execut(?:e|ing))\s+"
    r"(?:(?:any|the|project|existing|unit|local)\s+)*(?:tests?|checks?|commands?|pytest)|"
    r"(?:skip|no)\s+(?:the\s+)?(?:tests?|checks?))\b",
    re.I,
)


@dataclass(frozen=True)
class Plan:
    command: str
    previous: Job | None = None
    before_edit: bool = False


def check_command(job: Job) -> str:
    """Only count a completed command after the last write. Ignore routine orientation."""
    if job.call.name not in {"bash", "py"} or not job.attached or job.status != "done" or job.result is None:
        return ""
    command = (check_part(job.call) if writes(job.call) else command_of(job)).strip()
    return "" if INCIDENTAL.fullmatch(command) else command


def local_target(arg: str, cwd: Path) -> bool:
    """A relative path or test selector. Exclude shell expansion and output paths."""
    path = arg.split("::", 1)[0]
    return bool(
        re.fullmatch(r"[\w./][\w./:-]*", arg)
        and not Path(path).is_absolute()
        and ".." not in Path(path).parts
        and (cwd / path).resolve().is_relative_to(cwd.resolve())
    )


def repeatable(job: Job, cwd: Path) -> bool:
    """A previous command is evidence only if it actually ran a local check.

    A read-only command could still be a deployment, request to a service, or
    one-off script. Never pick those up as test commands after a later edit.
    """
    command = summary(job.call)
    if not plainly_safe(command, cwd) or re.search(r"[;&|<>`$\n\\]", command):
        return False
    try:
        argv = shlex.split(command)
    except ValueError:
        return False
    if argv[:2] == ["uv", "run"]:
        argv = argv[2:]
        if argv and argv[0] == "--no-sync":
            argv = argv[1:]
    if not argv:
        return False
    prog, *args = argv
    if prog in ("python", "python3"):
        if len(args) == 1 and PYTHON_CHECK.fullmatch(Path(args[0]).name):
            path = cwd / args[0]
            return path.is_file() and path.resolve().is_relative_to(cwd.resolve())
        if args[:1] != ["-m"] or len(args) < 2:
            return False
        prog, *args = args[1:]
    if prog in {"pytest", "unittest", "mypy", "pyright", "py_compile", "ruff"}:
        if prog == "ruff" and args[:1] != ["check"]:
            return False
        flags = {"-q", "-qq", "-v", "-vv", "-x", "-s", "-k", "--quiet", "--disable-warnings", "--tb=short"}
        return all(arg in flags or local_target(arg, cwd) for arg in args)
    if prog == "cargo":
        return args in (["test"], ["test", "--offline"])
    if prog == "go":
        return args[:1] == ["test"] and all(local_target(arg, cwd) for arg in args[1:])
    return prog in {"npm", "pnpm", "yarn"} and args == ["test"]


def inventory(root: Path, command: str) -> str:
    """Name nearby tests for a focused Python run. Make no assertion about other directories."""
    try:
        targets = [a for a in shlex.split(command) if PYTEST_FILE.fullmatch(Path(a).name)]
        if len(targets) != 1 or not local_target(targets[0], root):
            return ""
        folder = (root / targets[0]).parent
        if folder.resolve() != folder.absolute() or not (root / targets[0]).is_file():
            return ""
        entries = list(islice(folder.iterdir(), 257))
        if len(entries) > 256:
            return ""
        names = sorted(p.name for p in entries if PYTEST_FILE.fullmatch(p.name) and p.is_file() and not p.is_symlink())
        if not 0 < len(names) <= 12 or sum(map(len, names)) > 400:
            return ""
        return f"Test modules directly in {folder.relative_to(root)} (by filename): {json.dumps(names)}."
    except (OSError, ValueError, RuntimeError):
        return ""


def node_check(root: Path) -> str | None:
    manifest = root / "package.json"
    if not manifest.is_file() or manifest.is_symlink() or manifest.stat().st_size > 512_000:
        return None
    try:
        package = json.loads(manifest.read_text())
    except (OSError, ValueError):
        return None
    scripts = package.get("scripts") if isinstance(package, dict) else None
    test = scripts.get("test") if isinstance(scripts, dict) else None
    if not isinstance(test, str) or not test.strip() or "no test specified" in test.lower():
        return None
    for lock, command in (
        ("pnpm-lock.yaml", "pnpm test"),
        ("yarn.lock", "yarn test"),
        ("package-lock.json", "npm test"),
    ):
        if (root / lock).is_file():
            return command
    return None


def standalone_unittest(root: Path, focused: list[str]) -> bool:
    """A standalone unittest module needs only Python. Do not narrow a mixed suite to unittest."""
    if any((root / p).exists() for p in ("tests", "pytest.ini", "pyproject.toml", "uv.lock", "conftest.py")):
        return False
    modules = list(islice((p for p in root.glob("*.py") if PYTEST_FILE.fullmatch(p.name)), 2))
    if len(modules) != 1:
        return False
    module = modules[0]
    if not module.name.startswith("test_") or (focused and focused != [module.name]):
        return False
    if module.is_symlink() or not module.is_file() or module.stat().st_size > 200_000:
        return False
    body = module.read_text(encoding="utf-8", errors="replace")
    return bool(
        re.search(r"^(?:import unittest|from unittest import TestCase)\b", body, re.M)
        and re.search(r"^class \w+\((?:unittest\.)?TestCase\)", body, re.M)
        and not re.search(r"^def test_|\bpytest\b", body, re.M)
    )


def project_check(root: Path, paths: list[str], tests: set[str], *, before_edit: bool = False) -> Plan | None:
    """Offer one conventional command. Before any edit the project type must be unambiguous."""
    root = root.resolve()
    if too_broad(root) or any(not (root / p).resolve().is_relative_to(root) for p in paths):
        return None
    suffixes = {Path(p).suffix.lower() for p in paths}
    if not suffixes and not before_edit:
        return None
    choices: list[str] = []
    if suffixes <= {".py", ".pyi"}:
        focused = sorted(
            p for p in tests if PYTEST_FILE.fullmatch(Path(p).name) and local_target(p, root) and (root / p).is_file()
        )
        if (
            focused
            or (root / "pytest.ini").is_file()
            or any(
                any(p.is_file() and not p.is_symlink() for p in folder.glob(pattern))
                for folder in (root, root / "tests")
                if not folder.is_symlink()
                for pattern in ("test_*.py", "*_test.py")
            )
        ):
            runner = "uv run --no-sync pytest" if (root / "uv.lock").is_file() else "python3 -m pytest"
            if standalone_unittest(root, focused):
                runner = "python3 -m unittest"
            target = f" {focused[0]}" if len(focused) == 1 else ""
            choices.append(f"{runner} -q{target}")
    if suffixes <= {".rs"} and (root / "Cargo.toml").is_file():
        choices.append("cargo test --offline")
    if suffixes <= {".go"} and (root / "go.mod").is_file():
        choices.append("go test ./...")
    if suffixes <= JS and (node := node_check(root)):
        choices.append(node)
    return Plan(choices[0], before_edit=before_edit) if len(choices) == 1 else None
