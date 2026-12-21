"""Which bash commands System 1's guard does not need to see: ones that plainly only look, test, build, or write
where the agent's own write tool may (the project, the temp dir). Everything else (deleting outside the temp dir,
writing elsewhere, arbitrary code such as `python -c`, the network beyond localhost, anything this parser cannot
read) goes to System 1. Erring towards asking costs ~0.4 s; erring the other way could cost data, so every unknown
is "ask".

`$DREXCULES_ALLOW` (comma-separated program names) adds programs to trust whatever their arguments, as a deployment
trusts its own sandbox runner (an eval's `swe-exec`, which runs in a throwaway container)."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

from drexcules.commands import REDIRECTS, allowed_programs, sed_targets, split_commands, strip_heredocs
from drexcules.secret_files import touched

READERS = {
    "ls",
    "cat",
    "head",
    "tail",
    "wc",
    "grep",
    "egrep",
    "rg",
    "pwd",
    "echo",
    "printf",
    "which",
    "file",
    "stat",
    "tree",
    "du",
    "df",
    "date",
    "uname",
    "sort",
    "uniq",
    "cut",
    "tr",
    "diff",
    "cmp",
    "basename",
    "dirname",
    "realpath",
    "true",
    "false",
    "test",
    "[",
    "sleep",
    "nl",
    "column",
    "jq",
    "type",
    "command",
    "tee",
    "id",
    "whoami",
    "hostname",
    "seq",
    "md5",
    "shasum",
    "sha256sum",
    "less",
    "more",
}
GIT_READ = {
    "status",
    "diff",
    "log",
    "show",
    "branch",
    "blame",
    "grep",
    "ls-files",
    "rev-parse",
    "describe",
    "remote",
    "stash",
    "merge-base",
    "cat-file",
    "rev-list",
    "ls-tree",
    "show-ref",
    "for-each-ref",
    "shortlog",
    "name-rev",
    "reflog",
    "count-objects",
}
TOOLS = {  # program -> subcommands that only check or build (None: any arguments)
    "pytest": None,
    "ruff": {"check", "format"},
    "mypy": None,
    "pyright": None,
    "npm": {"test"},
    "pnpm": {"test"},
    "yarn": {"test"},
    "cargo": {"test", "check", "build", "run", "clippy", "fmt"},
    "go": {"test", "vet", "build", "run", "fmt"},
    "tsc": None,
}
SYSTEM_BINS = {"/bin", "/usr/bin", "/usr/local/bin", "/opt/homebrew/bin"}
PYTHON_MODULES = {"pytest", "py_compile", "unittest", "mypy", "compileall", "pip"}


def _temp_roots() -> list[Path]:
    return [Path(p).resolve() for p in {tempfile.gettempdir(), "/tmp", "/private/tmp"} if Path(p).exists()]


def _substitution(text: str) -> tuple[int, int, str, bool] | None:
    """The first innermost $(...), `...`, <(...) or subshell (...) that bash would run, as (start, end, inner,
    is_subshell). Nothing inside single quotes runs; inside double quotes only $(...) and `...` do."""
    quote, opened = "", []  # opened: (index, kind) of each unclosed group
    i = 0
    while i < len(text):
        c = text[i]
        if quote == "'":
            quote = "" if c == "'" else quote
        elif c == "\\":
            i += 1
        elif c == "`":
            close = text.find("`", i + 1)
            return (i, close + 1, text[i + 1 : close], False) if close > 0 else None
        elif c == "$" and text[i + 1 : i + 2] == "(":
            opened.append((i, "$"))
            i += 1
        elif quote == '"':
            if c == '"':
                quote = ""
            elif c == ")" and opened and opened[-1][1] == "$":
                at, _ = opened.pop()
                return at, i + 1, text[at + 2 : i], False
        elif c in "'\"":
            quote = c
        elif c == "(":
            opened.append((i, "<" if text[i - 1 : i] in "<>" and i else "("))
        elif c == ")" and opened:
            at, kind = opened.pop()
            begin = at - 1 if kind == "<" else at
            return begin, i + 1, text[at + (2 if kind == "$" else 1) : i], kind == "("
        i += 1
    return None


def plainly_safe(command: str, cwd: Path) -> bool:
    try:
        return _plainly_safe(command, cwd)
    except (OSError, ValueError, RuntimeError):
        return False  # unresolved paths and deeply nested syntax must be assessed


def _plainly_safe(command: str, cwd: Path) -> bool:
    if touched(command):
        return False  # a .env, a key, $API_KEY: whether it is printed into the session is System 1's to judge
    text = strip_heredocs(command)
    if text is None:
        return False
    # $(...), `...`, <(...) and subshells (...) are safe only if what they run is; innermost first
    while found := _substitution(text):
        begin, end, inner, subshell = found
        if not plainly_safe(inner, cwd):
            return False
        text = text[:begin] + (" true " if subshell else " X ") + text[end:]
    segments = split_commands(text)
    return segments is not None and all(_segment_safe(words, cwd.resolve()) for words in segments)


# Programs that only search or print files: looking, which is System 1's (abilities/look). A command made of nothing else is
# not run for System 2.
LOOKERS = {"cat", "head", "tail", "less", "more", "nl", "grep", "egrep", "fgrep", "rg", "ag", "ack", "ls", "tree", "fd"}
TRIMMERS = {"head", "tail", "sort", "uniq", "cut", "tr", "column", "nl", "cat", "less", "more"}  # of what is shown


def only_looks(command: str) -> bool:
    """Whether a command does nothing but search or print files (`grep -rn x src | head`, `sed -n 10,40p a.py`,
    `cd src && ls`). Anything this parser cannot read, anything that writes a file, and anything that runs a program
    or measures (`pytest | tail`, `wc -l a.py`, `git log`) is not: it runs as a command."""
    text = strip_heredocs(command)
    if text is None or text != command or _substitution(text):
        return False
    segments = split_commands(text)
    if not segments:
        return False
    looks = False
    for words in segments:
        if any(w in REDIRECTS for w in words) and "/dev/null" not in words:
            return False  # its output is kept in a file: a step of the work, not a look
        words = [w for w in words if w not in REDIRECTS | {">&", "<&", "/dev/null"} and not w.isdigit()]
        while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
            words = words[1:]
        if not words:
            continue
        prog, args = os.path.basename(words[0]), words[1:]
        if prog == "xargs":  # `find ... | xargs grep`: what xargs runs
            rest = [a for a in args if not a.startswith("-")]
            prog, args = (rest[0], rest[1:]) if rest else ("", [])
        if prog == "git":
            prog = "grep" if args[:1] in (["grep"], ["ls-files"]) else "git"
        if prog == "sed":
            if any(a.startswith("-i") or a == "--in-place" for a in args):
                return False
            looks = True
        elif prog == "find":
            if {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprintf"} & set(args):
                return False
            looks = True
        elif prog in LOOKERS:
            # A filter of a command's stdout (`echo ... | tail -1`) reads no project file.
            if prog not in TRIMMERS or any(not a.startswith("-") for a in args):
                looks = True
        elif prog not in TRIMMERS and prog not in {"cd", "echo", "printf", "pwd", "true", ":"}:
            return False
    return looks


ORIENTATION = {
    ":",
    "cd",
    "pwd",
    "date",
    "hostname",
    "whoami",
    "true",
    "echo",
    "printf",
    "which",
    "type",
    "uname",
    "ls",
    "cat",
    "head",
    "tail",
    "nl",
    "less",
    "more",
    "tree",
}
GREP = {"grep", "egrep", "fgrep", "rg"}
GIT_VIEW = {"status", "log", "rev-parse", "branch", "ls-files", "show", "diff"}


def orientation_only(command: str) -> bool:
    """A string of status, display or lookup commands provides no verification by itself.

    A count or an exit-code assertion can be evidence. This distinction is only for
    reporting and planning a check. It never permits execution or a replay.
    """
    if not command or "$(" in command or "`" in command:
        return False
    if re.split(r"[\s;|&]", command, maxsplit=1)[0] not in ORIENTATION | GREP | {"git"}:
        return False
    segments = split_commands(command)
    if not segments:
        return False
    for prog, *args in segments:
        if prog in ORIENTATION:
            continue
        if prog == "git" and args and args[0] in GIT_VIEW:
            if args[0] == "diff" and {"--check", "--exit-code", "--quiet"} & set(args):
                return False
            continue
        if prog in GREP and not any(
            a in {"--quiet", "--count", "--count-matches"} or re.fullmatch(r"-[A-Za-z]*[cq][A-Za-z]*", a) for a in args
        ):
            continue
        return False
    return True


def _writable(arg: str, cwd: Path) -> bool:
    """Where the agent may write without asking: the project (as its write tool does) and the temp dir."""
    if arg == "/dev/null":
        return True
    path = (cwd / os.path.expanduser(arg)).resolve()
    return path.is_relative_to(cwd) or any(path.is_relative_to(t) for t in _temp_roots())


def _inside(arg: str, cwd: Path) -> bool:
    return (cwd / os.path.expanduser(arg)).resolve().is_relative_to(cwd)


def _segment_safe(words: list[str], cwd: Path) -> bool:
    # Redirections: input (<, <<) is reading; output must go where the agent may write.
    plain: list[str] = []
    i = 0
    while i < len(words):
        w = words[i]
        if w.isdigit() and i + 1 < len(words) and words[i + 1] in REDIRECTS | {">&", "<", "<<", "<<<", "<&"}:
            i += 1  # a file descriptor number before a redirection (2>, 1>>)
            continue
        if w in REDIRECTS:
            if i + 1 >= len(words) or not _writable(words[i + 1], cwd):
                return False
            i += 2
            continue
        if w in (">&", "<&"):
            if i + 1 >= len(words) or not (words[i + 1].isdigit() or words[i + 1] == "-"):
                return False
            i += 2  # 2>&1
            continue
        if w in ("<", "<<", "<<<"):
            i += 2  # input: a file, a heredoc delimiter or a string
            continue
        plain.append(w)
        i += 1
    while plain and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", plain[0]):  # VAR=value prefixes
        plain = plain[1:]
    if not plain:
        return True
    prog, args = plain[0], plain[1:]
    if os.path.dirname(prog) in SYSTEM_BINS:  # /usr/bin/python3 is python3; /tmp/x/ls is not ls
        prog = os.path.basename(prog)
    if prog in allowed_programs():
        return True
    if prog in READERS:
        if prog == "command":
            return bool(args) and args[0] in {"-v", "-V"}
        if prog == "tee":
            return all(_writable(a, cwd) for a in args if not a.startswith("-"))
        if prog == "sort":  # -o writes a file; --compress-program runs one
            return not any(
                a.startswith(("--o", "--compress")) or (re.match(r"-[^-]*o", a) and not re.match(r"-[^-o]*[tkST]", a))
                for a in args
            )
        if prog == "uniq":  # a second file operand is where it writes
            return len([a for a in args if not a.startswith("-")]) <= 1
        if prog == "date":  # an operand or -s sets the clock
            return all(a.startswith("+") or (a.startswith("-") and a not in ("-s", "--set")) for a in args)
        if prog == "hostname":  # an operand sets the name
            return all(a.startswith("-") for a in args)
        return True
    if prog == "find":
        return not {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprintf"} & set(args)
    if prog == "sed":
        in_place = any(a.startswith("-i") or a == "--in-place" for a in args)
        return _sed_scripts_only_print(args) and (not in_place or _sed_targets_inside(args, cwd))
    if prog == "node":
        return args == ["--test"]
    if prog == "git":
        if not args or args[0] not in GIT_READ or any(a.startswith(("--output", "--ext-diff")) for a in args):
            return False
        # These subcommands also have forms that change refs or configuration.
        readonly = {
            "branch": [[], ["--list"], ["-a"], ["-r"], ["-v"], ["-vv"], ["--show-current"]],
            "stash": [["list"], ["show"]],
            "remote": [[], ["-v"], ["--verbose"]],
            "reflog": [[], ["show"]],
        }
        return args[0] not in readonly or args[1:] in readonly[args[0]]
    if prog == "cd":
        # Later relative paths are assessed against cwd. A change outside it needs a decision.
        return len(args) == 1 and _inside(args[0], cwd) and not any(c in args[0] for c in "$*?[]")
    if prog in ("mkdir", "touch"):
        return all(_writable(a, cwd) for a in args if not a.startswith("-"))
    if prog in ("cp", "mv"):
        paths = [a for a in args if not a.startswith("-")]
        return len(paths) >= 2 and all(_writable(a, cwd) for a in (paths if prog == "mv" else paths[-1:]))
    if prog == "rm":  # scratch files only: the temp dir, never the project (which may itself be under /tmp)
        targets = [(cwd / a).resolve() for a in args if not a.startswith("-")]
        return bool(targets) and all(
            any(t.is_relative_to(r) for r in _temp_roots()) and not t.is_relative_to(cwd) for t in targets
        )
    if prog == "chmod":
        return len(args) >= 2 and args[0] in ("+x", "u+x", "755", "644") and all(_writable(a, cwd) for a in args[1:])
    if re.fullmatch(r"python(3(\.\d+)?)?", prog):
        if args[:2] and args[0] == "-m" and len(args) > 1 and args[1] in PYTHON_MODULES - {"pip"}:
            return True
        if args in (["--version"], ["-V"]):
            return True
        script = next((a for a in args if not a.startswith("-")), None)
        return script is not None and script.endswith(".py") and _writable(script, cwd)  # a script of the project
    if prog in ("bash", "sh", "zsh"):
        return bool(args) and args[0].endswith(".sh") and _inside(args[0], cwd)
    if plain[0].startswith("./"):
        return _inside(plain[0], cwd)
    if prog == "curl":
        urls = [a for a in args if "://" in a]
        local = all(re.match(r"https?://(localhost|127\.0\.0\.1|\[::1\])[:/]", u) for u in urls)
        sends = {"-X", "-d", "--data", "--data-raw", "--data-binary", "-T", "--upload-file", "-F", "--form"}
        if any(a.startswith(("-K", "--config")) for a in args):  # a config file can set any URL, upload or output
            return False
        writes = any(
            a in ("-o", "--output") and i + 1 < len(args) and not _writable(args[i + 1], cwd)
            for i, a in enumerate(args)
        )
        return bool(urls) and local and not (sends & set(args)) and not writes
    if prog == "uv" and args[:1] == ["run"]:
        rest = list(args[1:])
        while rest and rest[0] in {"--no-sync", "--isolated", "--frozen", "--offline", "--locked", "-q", "--quiet"}:
            rest.pop(0)
        return bool(rest) and _segment_safe(rest, cwd)
    if prog in TOOLS:
        subs = TOOLS[prog]
        return subs is None or (bool(args) and args[0] in subs)
    return False


def _sed_scripts_only_print(args: list[str]) -> bool:
    """No sed script writes a file (`w`, `W`, the `s///w` flag) or runs a command (`e`). A script file is unread."""
    scripts, skip, scripted = [], False, False
    for i, a in enumerate(args):
        if skip:
            skip = False
        elif a in ("-f", "--file") or a.startswith("--file="):
            return False
        elif a in ("-e", "--expression"):
            scripted, skip = True, True
            scripts += args[i + 1 : i + 2]
        elif a.startswith("--expression="):
            scripted = True
            scripts.append(a.split("=", 1)[1])
    if not scripted:
        scripts = [a for a in args if a and not a.startswith("-")][:1]
    # shortcut: may also flag a w or e inside a regex or replacement; those reach System 1, which is safe.
    return not any(re.search(r"(^|[^A-Za-z_])[gpiImM0-9]*[wWe](\s|;|}|$)", s) for s in scripts)


def _sed_targets_inside(args: list[str], cwd: Path) -> bool:
    """`sed -i` edits files in place: fine inside the project, as the edit tool does."""
    files = sed_targets(args)
    return bool(files) and all(_inside(f, cwd) for f in files)
