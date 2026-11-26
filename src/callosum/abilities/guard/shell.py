"""Which bash commands System 1's guard does not need to see: ones that plainly only look, test, build, or write
where the agent's own write tool may (the project, the temp dir). Everything else (deleting outside the temp dir,
writing elsewhere, arbitrary code such as `python -c`, the network beyond localhost, anything this parser cannot
read) goes to System 1. Erring towards asking costs ~0.4 s; erring the other way could cost data, so every unknown
is "ask".

`$CALLOSUM_ALLOW` (comma-separated program names) adds programs to trust whatever their arguments, as a deployment
trusts its own sandbox runner (an eval's `swe-exec`, which runs in a throwaway container)."""

from __future__ import annotations

import glob
import os
import re
import shlex
import tempfile
from pathlib import Path

OPERATORS = {"&&", "||", ";", "|", "&", "|&"}
REDIRECTS = {">", ">>", ">|", "&>", "&>>"}
HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")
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
    "awk",
    "xargs",
    "tee",
    "env",
    "printenv",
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
UNSAFE_XARGS = {"rm", "mv", "sh", "bash", "kill", "chmod", "chown", "sudo"}


def _allowed() -> set[str]:
    return {p.strip() for p in os.environ.get("CALLOSUM_ALLOW", "").split(",") if p.strip()}


def _temp_roots() -> list[Path]:
    return [Path(p).resolve() for p in {tempfile.gettempdir(), "/tmp", "/private/tmp"} if Path(p).exists()]


def _strip_heredocs(command: str) -> str | None:
    """The command with each heredoc's body removed (the body is input text, not shell). None: unterminated."""
    lines, out, i = command.split("\n"), [], 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        for match in HEREDOC.finditer(line):
            end = match.group(2)
            while i < len(lines) and lines[i].strip() != end:
                i += 1
            if i >= len(lines):
                return None
            i += 1
    return "\n".join(out)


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
    text = _strip_heredocs(command)
    if text is None:
        return False
    # $(...), `...`, <(...) and subshells (...) are safe only if what they run is; innermost first
    while found := _substitution(text):
        begin, end, inner, subshell = found
        if not plainly_safe(inner, cwd):
            return False
        text = text[:begin] + (" true " if subshell else " X ") + text[end:]
    segments = _segments(text)
    return segments is not None and all(_segment_safe(words, cwd.resolve()) for words in segments)


# Programs that only search or print files: looking, which is System 1's (abilities/look). A command made of nothing else is
# not run for System 2, unless it only reads files it names (`only_reads`).
LOOKERS = {"cat", "head", "tail", "less", "more", "nl", "grep", "egrep", "fgrep", "rg", "ag", "ack", "ls", "tree", "fd"}
TRIMMERS = {"head", "tail", "sort", "uniq", "cut", "tr", "column", "nl", "cat", "less", "more"}  # of what is shown
# What prints files it is given: reading, not searching. `ls` of a folder it names is a listing of it.
READS = {"cat", "head", "tail", "less", "more", "nl", "ls"}
GREPS = {"grep", "egrep", "fgrep", "rg"}  # a search: a read only of files it names, never of a folder
# Options that take a value, by program (`head -n 40 a.py`, `grep -A 3 -e x a.py`); grep's and sed's -n takes none
VALUED = {
    "head": {"-n", "-c", "--lines", "--bytes"},
    "tail": {"-n", "-c", "--lines", "--bytes"},
    "grep": {"-e", "-f", "-A", "-B", "-C", "-m", "--regexp", "--file", "--max-count"},
    "rg": {"-e", "-f", "-A", "-B", "-C", "-m", "-g", "-t", "--regexp", "--file", "--max-count", "--glob", "--type"},
    "sed": {"-e", "-f", "--expression", "--file"},
}
VALUED["egrep"] = VALUED["fgrep"] = VALUED["grep"]


def only_looks(command: str) -> bool:
    """Whether a command does nothing but search or print files (`grep -rn x src | head`, `sed -n 10,40p a.py`,
    `cd src && ls`). Anything this parser cannot read, anything that writes a file, and anything that runs a program
    or measures (`pytest | tail`, `wc -l a.py`, `git log`) is not: it runs as a command."""
    text = _strip_heredocs(command)
    if text is None or text != command or _substitution(text):
        return False
    segments = _segments(text)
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
            looks = True
        elif prog not in TRIMMERS and prog != "cd":
            return False
    return looks


def only_reads(command: str, cwd: Path) -> bool:
    """Whether a command that only looks (`only_looks`) reads files it names, and nothing else: `cat a.py b.py`,
    `sed -n 40,190p config.py`, `head -50 a.py; tail -5 b.py`, `ls src`, `cd src && cat a.py | head`, and a grep of
    named files (`grep -n "def " a.py b.py`). Not a search of the project: `grep -r`, a grep or `rg` of a folder,
    `find`, `tree`, or a reader of what a search found (`find . | xargs cat`). A read of a file System 2 knows by its
    path gives System 1 nothing to find, so holding it only costs a round (Terminal-Bench 4.1, 21 Nov 2026: pi's
    second step on a task was `cat` of the five files of a framework, which Callosum's look showed as outlines)."""
    if not only_looks(command):
        return False
    segments = _segments(command)
    if not segments:
        return False
    base, named = cwd, False
    for at, words in enumerate(segments):
        kept: list[str] = []
        for i, w in enumerate(words):  # redirections out (`2>/dev/null`); a number stays unless it is their fd
            ahead = words[i + 1] if i + 1 < len(words) else ""
            if w in REDIRECTS | {">&", "<&", "/dev/null"} or (w.isdigit() and ahead in REDIRECTS | {">&", "<&"}):
                continue
            if kept and kept[-1] in (">&", "<&"):
                continue
            kept.append(w)
        words = kept
        while words and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0]):
            words = words[1:]
        if not words:
            continue
        prog, args = os.path.basename(words[0]), words[1:]
        if prog == "cd":
            base = base / os.path.expanduser(args[0]) if args else Path.home()
            continue
        flags = [a for a in args if a.startswith("-")]
        valued = VALUED.get(prog, set())
        positional, skip = [], False
        for a in args:
            if skip:
                skip = False
            elif a in valued:
                skip = True
            elif not a.startswith("-"):
                positional.append(a)
        if prog == "sed":  # `sed -n 10,40p a.py`: its script, then the files; alone after a pipe, it cuts
            given = any(f in ("-e", "-f", "--expression", "--file") for f in flags)
            files = positional if given else positional[1:]
        elif prog in GREPS:  # the pattern first, unless -e gives it; every other word a file, none a folder
            recursive = any(f in ("--recursive", "-d") or (f[1:2] != "-" and set(f[1:]) & {"r", "R"}) for f in flags)
            given = any(f in ("-e", "-f", "--regexp", "--file") for f in flags)
            files = positional if given else positional[1:]
            if recursive or (prog == "rg" and not files) or not all(_files(base, f) for f in files):
                return False
        elif prog in READS:
            files = positional
        elif prog in TRIMMERS and at:  # cutting down what an earlier part printed: `cat a.py | head -40`
            continue
        else:
            return False
        if files or prog == "ls":
            named = True
        elif not at:  # a reader with nothing to read: of a pipe, or of what it waits for
            return False
    return named


def _files(base: Path, arg: str) -> bool:
    """Whether a word of a grep names files only (a glob too), and no folder it would search through."""
    try:
        found = glob.glob(str(base / os.path.expanduser(arg)))
    except (OSError, ValueError):
        return False
    return bool(found) and all(os.path.isfile(f) for f in found)


def _segments(text: str) -> list[list[str]] | None:
    """Simple commands, split at operators outside quotes. None when the text cannot be read."""
    lexer = shlex.shlex(text, posix=True, punctuation_chars=";&|<>()\n")
    lexer.whitespace = " \t\r"  # a newline outside quotes ends a command, as `;` does
    lexer.whitespace_split = True
    lexer.commenters = "#"
    try:
        tokens = list(lexer)
    except ValueError:
        return None
    segments: list[list[str]] = [[]]
    for token in tokens:
        if token in OPERATORS or (token and set(token) <= {"\n", ";"}):
            segments.append([])
        elif token and set(token) <= set("()"):
            return None  # a paren bash would read, left after substitution: not worth reading
        else:
            segments[-1].append(token)
    return [s for s in segments if s]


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
    if prog in _allowed():
        return True
    if prog in READERS:
        if prog == "xargs":
            return not (UNSAFE_XARGS & set(args)) and not any(a in ("python", "python3", "-I") for a in args)
        if prog == "tee":
            return all(_writable(a, cwd) for a in args if not a.startswith("-"))
        if prog == "awk":
            return not any("system(" in a or "print >" in a or "| getline" in a for a in args)
        return True
    if prog == "find":
        return not {"-delete", "-exec", "-execdir", "-ok", "-okdir", "-fprint", "-fprintf"} & set(args)
    if prog == "sed":
        in_place = any(a.startswith("-i") or a == "--in-place" for a in args)
        return not in_place or _sed_targets_inside(args, cwd)
    if prog == "git":
        return (
            bool(args)
            and args[0] in GIT_READ
            and not ({"-D", "-d", "--delete", "-m", "-M", "drop", "clear"} & set(args[1:]))
        )
    if prog == "cd":
        return True  # moving around changes nothing; what runs after is judged on its own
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
        writes = any(
            a in ("-o", "--output") and i + 1 < len(args) and not _writable(args[i + 1], cwd)
            for i, a in enumerate(args)
        )
        return bool(urls) and local and not (sends & set(args)) and not writes
    if prog == "uv" and args[:1] == ["run"]:
        rest = list(args[1:])
        while rest and rest[0].startswith("-"):
            rest.pop(0)
        return bool(rest) and _segment_safe(rest, cwd)
    if prog in TOOLS:
        subs = TOOLS[prog]
        return subs is None or (bool(args) and args[0] in subs)
    return False


def _sed_targets_inside(args: list[str], cwd: Path) -> bool:
    """`sed -i` edits files in place: fine inside the project, as the edit tool does."""
    words, scripted, skip = [], False, False
    for a in args:
        if skip:
            skip = False
        elif a in ("-e", "-f", "--expression", "--file"):
            scripted, skip = True, True
        elif a and not a.startswith("-"):
            words.append(a)
    files = words if scripted else words[1:]  # without -e the first word is the script
    return bool(files) and all(_inside(f, cwd) for f in files)
