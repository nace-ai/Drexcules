"""Replay System 1 source location without generating an answer or executing project code."""

import argparse
import asyncio
import json
import os
import tomllib
from pathlib import Path
from time import perf_counter

from benchmark_request import issue
from results import HERE

CASES = tomllib.loads((HERE / "locations.toml").read_text(encoding="utf-8"))
BUDGET = 6000  # Historical standalone comparison. Same size as the controller’s search action.


def budget(initial: bool) -> int:
    """Read the orientation limit from the installed harness without starting either model."""
    if not initial:
        return BUDGET
    from callosum.cli import parser

    return parser().get_default("scout_budget")


def prompt(task: str, spec: dict, split: Path | None) -> str:
    if "prompt" in spec:
        return spec["prompt"]
    if split is None:
        raise ValueError("Supply the pinned Verified split for issue searches")
    # No test relay runs in the search-only experiment.
    return issue(split, task).rsplit("\n## Environment\nThe repository is checked out", 1)[0].rstrip()


def hits(parts, ranges) -> tuple[int, int]:
    """An excerpt must overlap a target range on disk. A filename alone is insufficient."""
    matched = [any(p.path == path and p.start <= end and p.end >= start for path, start, end in ranges) for p in parts]
    return int(any(matched)), int(any(matched[:1]))


async def measure(root: Path, text: str, system, walk: bool, indexes: dict, chars: int) -> dict:
    from callosum.abilities.look.scout import scout

    setup = 0.0
    probability = None
    if walk:
        from callosum.abilities.search import CODE, opened
        from callosum.abilities.search.client import DecisionClient
        from callosum.abilities.search.locate import index
        from callosum.abilities.search.locate.search import search

        if root not in indexes:
            start = perf_counter()
            indexes[root] = index.build(root, report=lambda _: None)
            setup = perf_counter() - start
        client = DecisionClient(system.backend, usage=system.usage)
        start = perf_counter()
        result = await search(indexes[root], root, text, client, CODE, lexical=True)
        parts = opened(root, indexes[root], result, chars).parts
    else:
        start = perf_counter()
        found = await scout(root, text, system, chars)
        parts = found.chunks
        probability = 0 if found.s1_failed else max((p.p or 0 for p in found.pool), default=0)
    return dict(seconds=round(perf_counter() - start, 6), index_s=round(setup, 6), confidence=probability, parts=parts)


async def locate(task, spec, root, text, walk, indexes, env=None, *, initial=False):
    from callosum.system1.client import from_env

    if walk and initial:
        raise ValueError("The default budget applies only to the initial scout")
    if not root.is_dir() or (root / ".git").exists():
        raise ValueError(f"Expected an unpacked source archive at {root}")
    s1 = from_env(env=env or dict(os.environ))
    try:
        record = await measure(root, text, s1, walk, indexes, budget(initial))
    finally:
        if close := getattr(s1, "aclose", None):
            await close()
    shown, first = hits(record.pop("parts"), spec["ranges"])
    return dict(
        task=task,
        method="walk" if walk else "initial" if initial else "scout",
        **record,
        shown=shown,
        first=first,
        asks=s1.usage.asks,
        failures=s1.usage.failed,
        input=s1.usage.input_tokens,
        output=s1.usage.output_tokens,
    )


async def run(args):
    indexes = {}
    if args.panel == "verified" and not args.split:
        raise ValueError("--split is required for Verified")
    os.environ["GIT_CEILING_DIRECTORIES"] = str(args.sources.resolve())
    for task, spec in CASES.items():
        if ("base" in spec) != (args.panel == "verified"):
            continue
        root = (args.sources / (task if "base" in spec else spec["repository"] + "_repo")).resolve()
        text = prompt(task, spec, args.split)
        print(
            json.dumps(await locate(task, spec, root, text, args.walk, indexes, initial=args.default_budget)),
            flush=True,
        )
        if "base" in spec:
            indexes.clear()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panel", choices=["plain", "verified"])
    parser.add_argument("sources", type=Path)
    parser.add_argument("--split", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--default-budget", action="store_true", help="Use the installed revision’s orientation budget")
    mode.add_argument("--walk", action="store_true", help="Run the standalone tree walk, which can incur many requests")
    asyncio.run(run(parser.parse_args()))
