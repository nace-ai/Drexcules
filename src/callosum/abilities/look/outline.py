"""A short path from a plain-language question to a definition, without a project index.

Use the same local snapshot as the excerpt search. First compare the files by the names
they define. Then choose between definitions in the strongest file. A miss costs at
most two batches, independent of the number of files and folders in the project.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

from callosum.system1.protocol import ChoiceAnswer, ChoiceQuestion, NoulAnswer, NoulQuestion, Question

if TYPE_CHECKING:
    from callosum.abilities.look.scout import Chunk
    from callosum.system1.client import System1

FILES = 16  # one decision batch
SYMBOLS = 80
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
    probability, index = max(scores, key=lambda pair: pair[0])
    if probability < 0.5:
        return []
    path = files[index]
    entries = by_file[path]
    if len(entries) == 1:
        return [replace(entries[0], p=probability)]
    if not allowance.take():
        return []
    question = ChoiceQuestion(
        instructions="Which of the listed definitions is the closest match to where the requested behavior is implemented?",
        criteria={str(i): c.name[:125] for i, c in enumerate(entries)},
    )
    ranked = await s1.ask(f"Question: {task[:TASK_CHARS]}\n\nFile: {path[:240]}", {"choose": question})
    answer = ranked.answers.get("choose")
    if not isinstance(answer, ChoiceAnswer):
        return []
    # An option wins even when the score is diffuse. Only show a plausible winner,
    # with nearby alternatives. These scores are conditional on choosing this file.
    options = answer.probabilities or {answer.choice: answer.confidence or 0.0}
    return [
        replace(entries[int(key)], p=probability * p)
        for key, p in sorted(options.items(), key=lambda pair: -pair[1])[:3]
        if p >= 0.12 and key in question.criteria
    ]
