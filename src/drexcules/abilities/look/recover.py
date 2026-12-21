"""Recover a simple lookup from a held shell call. Never evaluate or execute the command."""

from __future__ import annotations

import re
import shlex
from pathlib import Path

from drexcules.abilities.look import engine
from drexcules.secret_files import secret
from drexcules.workspace.job import too_broad


def local(root: Path, value: str) -> str | None:
    """Accept only literal paths in this project, without following links outside it."""
    try:
        project = root.resolve()
        path = (project / value).resolve(strict=True)
        rel = path.relative_to(project).as_posix()
        if secret(value) or secret(str(path)) or any(s.startswith(".") for s in path.relative_to(project).parts):
            return None
        if path.is_dir() and too_broad(path):
            return None
        return rel if path.is_file() or path.is_dir() else None
    except (OSError, RuntimeError, ValueError):
        return None


def hints(args: list[str], program: str) -> tuple[list[str], list[str], bool, int] | None:
    """Extract literal clues only. Never evaluate a pattern from a command as a regular expression."""
    flags = ""
    context = 3
    operands = []
    while args:
        arg = args.pop(0)
        if arg == "--":
            operands.extend(args)
            break
        if re.fullmatch(r"-[nFrRHhwE]+", arg):
            flags += arg[1:]
        elif match := re.fullmatch(r"-[ABC](\d{0,4})", arg):
            length = match[1] or (args.pop(0) if args else "")
            if not re.fullmatch(r"\d{1,4}", length):
                return None
            context = min(12, max(context, int(length)))
        elif arg.startswith("-"):
            return None
        else:
            operands.append(arg)
    if not 1 <= len(operands) <= 5 or not 1 <= len(operands[0]) <= 160:
        return None
    query, *paths = operands
    if "F" in flags:
        terms = [query]
    else:
        sep = "|" if program == "rg" or "E" in flags else r"\|"
        terms = [term.removeprefix("^") for term in query.split(sep)]
        if any(re.search(r"[\\^*+?{}\[\]|]", term) for term in terms):
            return None
    word = "w" in flags
    if len(terms) > 4 or any(not t.strip() or (word and not t.isidentifier()) for t in terms):
        return None
    return list(dict.fromkeys(terms)), paths or ["."], word, context


async def evidence(root: Path, command: str, budget: int) -> engine.Looked | None:
    """Keep the original refusal. Offer matching project lines as a separate observation."""
    if len(command) > 1024 or re.search(r"[\x00\r\n`$<>;]", command):
        return None
    base = Path(".")
    if cd := re.match(r"^\s*cd\s+([-\w./]+)\s*&&\s*", command):
        folder = local(root, cd[1])
        if folder is None or not (root / folder).is_dir():
            return None
        base = Path(folder)
        command = command[cd.end() :]
    if "&" in command:
        return None
    # Only look through a final display limit. The shell never interprets the string.
    brief = re.sub(r"\s*\|\s*(?:head(?:\s+-(?:n\s*)?\d+)?|sed\s+-n\s+1,\d+p)\s*$", "", command)
    try:
        lexer = shlex.shlex(brief, posix=True, punctuation_chars="|")
        lexer.whitespace_split = True
        lexer.commenters = ""
        words = list(lexer)
    except ValueError:
        return None
    if not words or any(not w.strip("|") for w in words):
        return None
    if words[:2] == ["git", "grep"]:
        words.pop(0)
    program, *args = words
    out = engine.Looked()
    if program in ("rg", "grep"):
        if (spec := hints(args, program)) is None:
            return None
        terms, paths, word, context = spec
        scope = []
        for path in paths:
            if path.startswith("-") or (name := local(root, str(base / path))) is None:
                return None
            scope.append(name)
        found = await engine.exact_matches(root, terms, word=word, scope=tuple(dict.fromkeys(scope)))
        hits: dict[str, list[int]] = {}
        for matches in found.hits.values():
            for path, lines in matches.items():
                hits.setdefault(path, []).extend(lines)
        label = "literal hints: " + " | ".join(terms)[:120]
        if not hits and not found.partial:
            # This is evidence about our literal scan only. It cannot
            # establish absence for an arbitrary shell pattern.
            return engine.Looked(notes=[f"{label} — no lines found in files scanned under {', '.join(scope)[:256]}."])
        if hits:
            if found.partial:
                out.notes.append("Scan incomplete. Narrow the lookup for more results.")
            engine.add_windows(
                root,
                {p: sorted(set(lines)) for p, lines in hits.items()},
                label,
                terms,
                budget,
                out,
                word=word,
                pad=context,
            )
    else:
        start, end = 1, None
        if program == "cat" and len(args) == 1:
            end = engine.RANGE_LINES
        elif program == "head" and (m := re.fullmatch(r"(-(?:n\s*)?(\d{1,5})\s+)?(.+)", " ".join(args))):
            args = [m[3]]
            end = int(m[2] or 10)
        elif (
            program == "sed"
            and len(args) == 3
            and args[0] == "-n"
            and (m := re.fullmatch(r"(\d{1,7}),(\d{1,7})p", args[1]))
        ):
            start, end = int(m[1]), int(m[2])
            args = args[2:]
        elif program == "ls":
            args = [a for a in args if not re.fullmatch("-[lhaAF1]+", a)] or ["."]
        else:
            return None
        if len(args) != 1 or (path := local(root, str(base / args[0]))) is None:
            return None
        if program == "ls" and (root / path).is_dir():
            return engine.Looked(notes=[engine.listing(root, path)])
        if part := engine.place(root, path, start, end):
            out.parts.append(part)
    return out if out.parts else None
