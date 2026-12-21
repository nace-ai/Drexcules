"""Read simple command boundaries and quoted words without evaluating shell input.

A failed parse is not evidence that a command is safe. Callers handle it explicitly.
"""

import re
import shlex

from drexcules.names import setting

OPERATORS = {"&&", "||", ";", "|", "&", "|&"}
REDIRECTS = {">", ">>", ">|", "&>", "&>>"}
HEREDOC = re.compile(r"<<-?\s*(['\"]?)([A-Za-z_][A-Za-z0-9_]*)\1")


def allowed_programs() -> set[str]:
    return {p.strip() for p in setting("ALLOW").split(",") if p.strip()}


def strip_heredocs(command: str, *, bodies: list[str] | None = None) -> str | None:
    """The command with each heredoc's body removed (the body is input text, not shell). None: unterminated."""
    lines, out, i = command.split("\n"), [], 0
    while i < len(lines):
        line = lines[i]
        out.append(line)
        i += 1
        for match in HEREDOC.finditer(line):
            first, end = i, match.group(2)
            while i < len(lines) and lines[i].strip() != end:
                if not match.group(1) and ("$" in lines[i] or "`" in lines[i]):
                    return None  # an unquoted heredoc performs expansion
                i += 1
            if i >= len(lines):
                return None
            if bodies is not None:
                bodies.append("\n".join(lines[first:i]))
            i += 1
    return "\n".join(out)


def split_commands(text: str) -> list[list[str]] | None:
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


def sed_targets(args: list[str]) -> list[str]:
    """Filename arguments in an in-place sed command."""
    words, scripted, skip = [], False, False
    for a in args:
        if skip:
            skip = False
        elif a in ("-e", "-f", "--expression", "--file"):
            scripted, skip = True, True
        elif a and not a.startswith("-"):
            words.append(a)
    files = words if scripted else words[1:]  # without -e the first word is the script
    return files
