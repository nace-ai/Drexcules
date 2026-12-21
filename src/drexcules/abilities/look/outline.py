"""A short path from a plain-language question to a definition, without a project index.

Use the same local snapshot as the excerpt search. First compare the files by the names
they define. Choose symbols in up to two likely files together. A miss costs at most
two batches, independent of the number of files and folders in the project.
"""

from __future__ import annotations

import ast
import re
import textwrap
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from drexcules.python_source import parse_source
from drexcules.system1.protocol import ChoiceAnswer, ChoiceQuestion, NoulAnswer, NoulQuestion, Question

if TYPE_CHECKING:
    from drexcules.abilities.look.scout import Chunk
    from drexcules.system1.client import System1

FILES = 16  # one decision batch
SYMBOLS = 80
SECOND_FILE = 0.65
FILE_CHARS = 1400
TASK_CHARS = 1200
LOCATE = re.compile(
    r"\b(?:where (?:in|do|does|is|are|can|would|should|will|to)|which (?:file|class|method|function|module)"
    r"|locate|point me to|find (?:the )?(?:code|place|function|method|implementation))\b",
    re.I,
)


@dataclass
class Allowance:
    """Shared between concurrent readers for one user request. Claim a batch before awaiting I/O."""

    remaining: int = 8

    def take(self, n: int = 1) -> bool:
        if self.remaining < n:
            return False
        self.remaining -= n
        return True


def called_names(chunk: Chunk, available: set[str]) -> list[str]:
    """Named Python calls in a complete excerpt, without imports, execution or guesses about dispatch."""
    if not available or not chunk.path.endswith((".py", ".pyi")) or len(chunk.text) > 24_000:
        return []
    try:
        tree = parse_source(textwrap.dedent(chunk.text))
    except (SyntaxError, ValueError, RecursionError):
        return []
    return sorted(
        {
            node.func.id
            for node in ast.walk(tree)
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in available
        }
    )


def criteria(group: list[Chunk], other: list[Chunk]) -> dict[str, str]:
    """Give the decision the relevant call names as well as each definition name."""
    available = {item.name.split(" ", 1)[1] for item in other if item.name.startswith(("def ", "class "))}
    options = {}
    for n, c in enumerate(group):
        label = c.name
        if called := called_names(c, available):
            label += " (calls " + ", ".join(called[:3]) + ")"
        options[str(n)] = label[:125]
    return options


async def select(
    task: str, source: list[Chunk], s1: System1, allowance: Allowance, exclude: list[Chunk]
) -> list[Chunk]:
    """Return a short ranked list from the same source already parsed for lexical scoring."""
    excluded = {(c.path, c.start) for c in exclude}
    by_file: dict[str, list[Chunk]] = {}
    for c in source:
        if c.name == "module code" or c.name.endswith("(cont.)") or (c.path, c.start) in excluded:
            continue
        if len(by_file) == FILES and c.path not in by_file:
            continue
        items = by_file.setdefault(c.path, [])
        if len(items) < SYMBOLS:
            items.append(c)
    if sum(map(len, by_file.values())) < 6 or not allowance.take():
        return []
    files = list(by_file)
    cards = [
        f"[{i}] {path[:240]}:\n" + " ".join(c.name.removeprefix("def ") for c in by_file[path])[:FILE_CHARS]
        for i, path in enumerate(files)
    ]
    state = f"Question: {task[:TASK_CHARS]}\n\nDefinitions in the project (file, then symbols):\n" + "\n".join(cards)
    questions: dict[str, Question] = {
        str(i): NoulQuestion(
            instructions=f"Does one of the definitions listed in file [{i}] implement the behavior the question asks about?"
        )
        for i in range(len(files))
    }
    ranked = await s1.ask(state, questions)
    scores = [(a.noul, i) for i in range(len(files)) if isinstance(a := ranked.answers.get(str(i)), NoulAnswer)]
    if not scores:
        return []
    scores.sort(key=lambda pair: -pair[0])
    probability, index = scores[0]
    if probability < 0.5:
        return []
    path = files[index]
    entries = by_file[path]
    if len(entries) == 1:
        return [replace(entries[0], p=probability)]
    if not allowance.take():
        return []
    # A definition and its caller can both answer a location question. Ask about
    # both in the same round, without broadening fallback searches for an edit.
    pair = len(scores) > 1 and scores[1][0] >= SECOND_FILE and not exclude and len(task) <= 480 and LOCATE.search(task)
    choices: dict[str, Question] = {}
    matches = []
    for k, (score, i) in enumerate(scores[:2] if pair else scores[:1]):
        group = by_file[files[i]]
        if len(group) == 1:
            matches.append(replace(group[0], p=score))
            continue
        key = "choose" if not k else "choose_other"
        where = f" in {files[i][:240]}" if pair else ""
        other = by_file[files[scores[1 - k][1]]] if pair else []
        choices[key] = ChoiceQuestion(
            instructions=f"Which of the listed definitions{where} is the closest match to where the requested behavior is implemented?",
            criteria=criteria(group, other),
        )
    prompt = f"Question: {task[:TASK_CHARS]}"
    if not pair:
        prompt += f"\n\nFile: {path[:240]}"
    ranked = await s1.ask(prompt, choices)
    for key, question in choices.items():
        answer = ranked.answers.get(key)
        if not isinstance(answer, ChoiceAnswer) or not isinstance(question, ChoiceQuestion):
            continue
        # An option wins even when scores are diffuse. Keep plausible matches
        # and weight each conditional probability by its file's probability.
        score, i = scores[0 if key == "choose" else 1]
        group = by_file[files[i]]
        options = answer.probabilities or {answer.choice: answer.confidence or 0.0}
        matches.extend(
            replace(group[int(n)], p=score * p)
            for n, p in sorted(options.items(), key=lambda pair: -pair[1])[:3]
            if p >= 0.12 and n in question.criteria
        )
    return sorted(matches, key=lambda c: -c.score)[:3]
