"""The closed set of local checks System 1 can offer, without asking for a generated command.

The runner and arguments come from the harness. A manifest supplies evidence of the
project type, never shell text. Custom commands stay with the generator.
"""

from __future__ import annotations

import ast
import json
import re
import shlex
from dataclasses import dataclass, replace
from itertools import islice
from pathlib import Path

from callosum.abilities.guard.shell import orientation_only, plainly_safe
from callosum.python_source import parse_source
from callosum.tools import Job, LocalCheck, check_part, command_of, summary, writes
from callosum.verification import RUNNER, inline_check
from callosum.workspace.job import too_broad

UV_ISOLATED = ("--isolated", "--offline", "--frozen")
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


# A conventional local test command is the wrong tool if the user specified another
# execution environment. Let System 1 request a command tailored to the instructions.
CUSTOM_RUNNER = re.compile(
    r"\b(?:"
    r"(?:dependencies|packages|requirements)[^.\n]{0,60}?(?:not|aren['’]t)\s+(?:installed|available)"
    r"|(?:do not|don['’]t|never)\s+(?:run|execute)[^.\n]{0,50}(?:locally|on (?:the |this )?host)"
    r"|(?:tests?|check|commands?|run|execute|verify)\b[^.\n]{0,70}\b(?:container|docker|remote runner|vm|devcontainer)\b"
    r"|(?:use|with|via|through|using|run)\s+[\x60'\x22]?(?:docker(?:-compose)?|podman|tox|nox|make (?:test|check)|bazel test|conda run)\b"
    r")",
    re.I,
)


EXAMPLE = r"(?:example|snippet|repro(?:ducer|duction|duce script|duction script)?|script)"
RUN_EXAMPLE = re.compile(rf"\b(?:re-?run|run|execute|verify|check)\b[^\n.?!]{{0,50}}\b{EXAMPLE}\b", re.I)
SKIP_EXAMPLE = re.compile(rf"\b(?:don['’]t|do not|never|avoid|skip|without)\b[^\n.?!]{{0,60}}\b{EXAMPLE}\b", re.I)
FIRST = re.compile(
    r"\b(?:before (?:you |the )?(?:edit|fix|patch|chang)\w*|reproduce (?:the |this |a )?"
    r"(?:error|issue|failure|problem|bug)|first,? (?:run|execute|reproduce))\b",
    re.I,
)
AGAIN = re.compile(
    r"\b(?:re-?run\b|run (?:it|the (?:example|script|test|reproducer)) again\b|"
    r"after (?:you |the )?(?:edit|fix|patch|chang)\w*\b)",
    re.I,
)


def compare_example(request: str) -> bool:
    """Did the user request evidence both before and after a fix? Ignore code as instructions."""
    prose = "\n".join(request.split("```")[::2])
    if re.search(r"\b(?:(?:don['’]t|do not|never|skip|without|avoid)\s+reproduc|only after|not before)", prose, re.I):
        return False
    first = FIRST.search(prose)
    return bool(first and AGAIN.search(prose, first.end()))


def requested_edges(request: str) -> bool:
    """Did the user ask for a reproduction, a retest and boundary cases in prose?"""
    if len(request) > 64_000:
        return False
    prose = "\n".join(request.split("```")[::2])
    return bool(
        re.search(r"\b(?:edge|corner|boundary)[ \-]?cases?\b", prose, re.I)
        and RUN_EXAMPLE.search(prose)
        and not SKIP.search(prose)
        and not SKIP_EXAMPLE.search(prose)
        and not re.search(r"\b(?:no|skip|avoid|ignore|without) (?:any )?(?:edge|corner|boundary)", prose, re.I)
        and compare_example(request)
        and not requested_example(request)
    )


def requested_example(request: str) -> bool:
    """Recognise a requested Python reproduction. Never turn its contents into a command."""
    if "```" not in request or len(request) > 64_000:
        return False
    parts = request.split("```")
    prose = "\n".join(parts[::2])
    if SKIP.search(prose) or SKIP_EXAMPLE.search(prose) or not RUN_EXAMPLE.search(prose):
        return False
    for block in parts[1:-1:2][:12]:
        lang, _, code = block.partition("\n")
        if lang.strip().lower() not in {"", "py", "python", "python3"} or len(code) > 8_000:
            continue
        if not lang.strip() and not re.search(r"(?m)^[ \t]*(?:from|import)\s+", code):
            continue
        try:
            tree = parse_source(code.strip())
        except (SyntaxError, ValueError, RecursionError):
            continue
        if any(isinstance(node, ast.Call) for node in ast.walk(tree)):
            return True
    return False


@dataclass(frozen=True)
class Plan:
    command: str
    previous: Job | None = None
    before_edit: bool = False
    directory: str = "."

    @property
    def process(self) -> LocalCheck:
        return LocalCheck(tuple(shlex.split(self.command)), self.directory)


def check_command(job: Job) -> str:
    """Only count a completed command after the last write. Ignore routine orientation."""
    if job.call.name not in {"bash", "py"} or not job.attached or job.status != "done" or job.result is None:
        return ""
    command = (check_part(job.call) if writes(job.call) else command_of(job)).strip()
    if not command and job.call.name == "bash":
        return inline_check(command_of(job))
    return "" if job.call.name == "bash" and orientation_only(command) else command


# Distinguish a run that checks expectations from simply launching the program.
# Err on the side of leaving a custom runner alone. Never replay based on this.
BEHAVIOR = re.compile(
    r"\b(?:assert\w*|expect|test|tests|test_[\w.-]+|run_tests|runtests|verify|check|spec|rspec|jest|vitest)\b"
    r"|\b[\w-]+[_.-](?:test|spec)\b"
)


def checks_behavior(job: Job) -> bool:
    command = check_command(job)
    return bool(command and (RUNNER.search(command) or BEHAVIOR.search(command)))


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
    if job.check is not None:
        return job.owner == "check" and job.check.describe() == summary(job.call)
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
        elif tuple(argv[: len(UV_ISOLATED)]) == UV_ISOLATED:
            argv = argv[len(UV_ISOLATED) :]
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
    if prog == "node":
        return args == ["--test"]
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
    choices = [
        command
        for lock, command in (
            ("pnpm-lock.yaml", "pnpm test"),
            ("yarn.lock", "yarn test"),
            ("package-lock.json", "npm test"),
        )
        if (root / lock).is_file() and not (root / lock).is_symlink()
    ]
    if choices:
        return choices[0] if len(choices) == 1 else None
    # The built-in test runner needs no package manager. Do not skip a pretest/posttest lifecycle hook.
    if test.strip() == "node --test" and not {"pretest", "posttest"}.intersection(scripts):
        return "node --test"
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


def focused_tests(changed: list[str], observed: set[str], request: str) -> set[str]:
    """A file seen while exploring only justifies narrowing a run when it covers the edited module.

    An explicit test path in the request takes priority. Otherwise a change spanning
    multiple modules or a test with an unrelated name falls back to project discovery.
    """
    if FULL_SUITE.search(request):
        return set()
    tests = {p for p in observed if PYTEST_FILE.fullmatch(Path(p).name)}
    named = {p for p in tests if re.search(rf"(?<![\w./-])(?:\./)?{re.escape(p)}(?![\w/-])", request)}
    if named:
        return named
    paths = [Path(p) for p in changed]
    if len(paths) == 1 and PYTEST_FILE.fullmatch(paths[0].name):
        return {changed[0]}
    modules = {p.parent.name if p.stem == "__init__" else p.stem for p in paths}
    if len(modules) != 1:
        return set()
    name = modules.pop()
    return {p for p in tests if Path(p).stem in {f"test_{name}", f"{name}_test"}}


def pytest_command(root: Path) -> str:
    """Use an existing project environment, or build an isolated one entirely from the local cache."""
    if not (root / "uv.lock").is_file():
        return "python3 -m pytest"
    venv = root / ".venv"
    prepared = not venv.is_symlink() and (venv / "bin" / "pytest").is_file()
    flags = "--no-sync" if prepared else " ".join(UV_ISOLATED)
    return f"uv run {flags} python -m pytest"


def _project_check(root: Path, paths: list[str], tests: set[str], *, before_edit: bool = False) -> Plan | None:
    """Offer one conventional command. Before any edit the project type must be unambiguous."""
    root = root.resolve()
    if too_broad(root) or any(not (root / p).resolve().is_relative_to(root) for p in paths):
        return None
    suffixes = {Path(p).suffix.lower() for p in paths}
    if not suffixes and not before_edit:
        return None
    choices: list[str] = []
    if suffixes <= {".py", ".pyi"} and not any(
        (folder / runner).is_file() for folder in (root, root / "tests") for runner in ("runtests.py", "run_tests.py")
    ):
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
            runner = pytest_command(root)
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


# A named package may have an independent test command in a monorepo.
PACKAGE = re.compile(r"^(?:please\s+)?(?:in|under)\s+[`'\x22]?([\w./-]+)[`'\x22]?,?\s+(.+)", re.I | re.S)
TEST_PACKAGE = re.compile(
    r"^(?:please\s+)?(?:re-?run|run|execute)\s+(?:all\s+)?(?:the\s+)?tests\s+(?:in|under)\s+"
    r"[`'\x22]?([\w./-]+?)[`'\x22]?(?:[.!]?$|,?\s+(?:and|then)\s+)",
    re.I,
)
REPRODUCE = re.compile(r"\bfix\b.+\b(?:failures?|failing tests?)\b.+\brun (?:its|the) tests\b", re.I)


def package_folder(root: Path, name: str) -> Path | None:
    if not local_target(name, root) or name.startswith((".", "-")) or ":" in name:
        return None
    child = root / name
    return child if child.is_dir() and child.resolve() == child and not too_broad(child) else None


def requested_check(root: Path, request: str) -> Plan | None:
    """Restrict pre-edit checks to an explicit test request and one unambiguous project."""
    root = root.resolve()
    if SKIP.search(request) or CUSTOM_RUNNER.search(request) or too_broad(root):
        return None
    if match := TEST_PACKAGE.match(request.strip()):
        package = match[1]
    elif (prefix := PACKAGE.match(request.strip())) and (
        START_WITH_TESTS.match(prefix[2]) or REPRODUCE.search(prefix[2])
    ):
        package = prefix[1]
    elif START_WITH_TESTS.match(request.strip()):
        return _project_check(root, [], set(), before_edit=True)
    else:
        return None
    child = package_folder(root, package.removeprefix("./"))
    if child is not None and (plan := _project_check(child, [], set(), before_edit=True)):
        return replace(plan, directory=child.relative_to(root).as_posix())
    return None


def project_check(root: Path, paths: list[str], tests: set[str], *, before_edit: bool = False) -> Plan | None:
    """Choose the closest package shared by the changes. Never run tests inside a linked directory."""
    root = root.resolve()
    if before_edit or not paths or too_broad(root):
        return _project_check(root, paths, tests, before_edit=before_edit)
    targets = [root / path for path in paths]
    if any(not p.is_relative_to(root) or p.resolve() != p for p in targets):
        return None
    for parent in targets[0].parents:
        if parent == root:
            break
        if not all(path.is_relative_to(parent) for path in targets):
            continue
        if not any(
            (parent / name).is_file()
            for name in ("package.json", "Cargo.toml", "go.mod", "pytest.ini", "pyproject.toml")
        ):
            continue
        rel = parent.relative_to(root).as_posix()
        if package_folder(root, rel) is None:
            return None
        below = [p.relative_to(parent).as_posix() for p in targets]
        seen = {(root / t).relative_to(parent).as_posix() for t in tests if (root / t).is_relative_to(parent)}
        if plan := _project_check(parent, below, seen):
            return replace(plan, directory=rel)
        break
    return _project_check(root, paths, tests)
