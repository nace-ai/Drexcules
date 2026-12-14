"""Isolate two search-term changes on previously seen issues. Local ranking only, no model calls."""

import argparse
import asyncio
import csv
import hashlib
import json
import os
import re
import sys
import tempfile
import tomllib
from dataclasses import astuple
from pathlib import Path

from benchmark_request import issue
from time_search import HERE, load_scout
from verified import reference_lines

COLUMNS = ["task", "change", "search", "file_rank", "line_rank", "files", "chunks", "digest"]
MODES = ("substring", "quoted", "named", "combined")
PANELS = tomllib.loads((HERE / "experiments.toml").read_text())["experiments"]
TASKS = sorted(t for panel in ("terms", "terms_light") for t in PANELS[panel]["tasks"])
MODULE_SHA256 = "a7ff56ad65eee4824d5a5987754ccb91c3b371a187a3243a3bc15246acef535a"


def variants(folder):
    from callosum.abilities.look import scout

    source = Path(scout.__file__).read_bytes()
    if hashlib.sha256(source).hexdigest() != MODULE_SHA256 or not scout.RG:
        raise ValueError("Use the 4f7b3b8 search module and install ripgrep")
    # Start from the checked revision, disabling one or both changes. All four variants
    # share the exact same file scanner, chunker and local ranking.
    a = source.index(b"    # Treat a named call")
    b = source.index(b"    # A prose word", a)
    for mode in MODES:
        code = source if mode in ("named", "combined") else source[:a] + source[b:]
        if mode in ("substring", "named"):
            code = code.replace(b"inside = word in marked", b"inside = word in code")
        yield load_scout(folder / f"scout_{mode}.py", code)


async def run(split, snapshots, folder):
    import duckdb

    builds = list(variants(folder))
    writer = csv.writer(sys.stdout, lineterminator="\n")
    writer.writerow(COLUMNS)
    os.environ["GIT_CEILING_DIRECTORIES"] = str(snapshots)
    for task in TASKS:
        root = snapshots / task
        if not root.is_dir() or (root / ".git").exists():
            raise ValueError(f"Unpack the source archive at {root}")
        prompt = issue(split, task)
        a, b, c, d = [[astuple(t) for t in v.terms(v.subject(prompt), root)] for v in builds]
        if a == d:
            raise ValueError(f"Unchanged terms for {task}")
        change = "quoted" if a == c and b == d else "named" if a == b and c == d else "both"
        ranking = [await v.scout(root, prompt, None, budget_chars=3000) for v in builds]
        # The reference is never given to the search code.
        with duckdb.connect() as con:
            patch = con.execute("SELECT patch FROM read_parquet(?) WHERE instance_id=?", [str(split), task]).fetchone()[
                0
            ]
        lines = reference_lines(patch)
        for mode, result in zip(MODES, ranking, strict=True):
            paths = result.ranked_files
            seq = [(chunk.path, chunk.start, chunk.end) for chunk in result.pool]
            file_rank = next((j for j, name in enumerate(paths, 1) if name in lines), 0)
            line_rank = next(
                (
                    j
                    for j, (name, start, end) in enumerate(seq, 1)
                    if any(start <= i <= end for i in lines.get(name, ()))
                ),
                0,
            )
            digest = hashlib.sha256(json.dumps(seq, separators=(",", ":")).encode()).hexdigest()
            writer.writerow([task, change, mode, file_rank, line_rank, len(paths), len(seq), digest])


def summary(path):
    with path.open(encoding="utf8", newline="") as stream:
        reader = csv.DictReader(stream)
        rows = list(reader)
    if reader.fieldnames != COLUMNS or [(r["task"], r["search"]) for r in rows] != [
        (t, m) for t in TASKS for m in MODES
    ]:
        raise ValueError("Unmatched term variants")
    for t in TASKS:
        group = [r for r in rows if r["task"] == t]
        changes = {r["change"] for r in group}
        if len(changes) != 1 or not changes <= {"quoted", "named", "both"}:
            raise ValueError(f"Inconsistent change at {t}")
        # Disabling a rule that leaves the terms unchanged must preserve the ranking.
        base, quoted, named, combined = group
        same_terms = {"quoted": [(base, named), (quoted, combined)], "named": [(base, quoted), (named, combined)]}
        for x, y in same_terms.get(base["change"], []):
            if any(x[k] != y[k] for k in ("file_rank", "line_rank", "files", "chunks", "digest")):
                raise ValueError(f"Non-reproducible ranking at {t}")
        for r in group:
            file, line = int(r["file_rank"]), int(r["line_rank"])
            if not (
                0 <= file <= int(r["files"]) <= 24
                and 0 <= line <= int(r["chunks"]) <= 24
                and (file or not line)
                and re.fullmatch("[a-f0-9]{64}", r["digest"])
            ):
                raise ValueError(f"Invalid ranks at {t}")
    for mode in MODES:
        sample = [r for r in rows if r["search"] == mode]
        ranks = [int(r["line_rank"]) for r in sample]
        files = sum(int(r["file_rank"]) > 0 for r in sample)
        yield [mode, len(sample), files, ranks.count(1), sum(1 <= i <= 12 for i in ranks), sum(i > 0 for i in ranks)]


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", nargs=2, type=Path, metavar=("PARQUET", "SNAPSHOTS"))
    p.add_argument("--file", type=Path, default=HERE / "term-rank.csv")
    args = p.parse_args()
    if args.run:
        with tempfile.TemporaryDirectory() as tmp:
            asyncio.run(run(args.run[0], args.run[1].resolve(), Path(tmp)))
    else:
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(["search", "issues", "file", "line_first", "line_top12", "line_top24"])
        writer.writerows(summary(args.file))
