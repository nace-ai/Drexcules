"""Time local candidate generation on archived Verified base commits. No models or grading."""

import argparse
import asyncio
import csv
import hashlib
import importlib.util
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import asdict
from pathlib import Path
from statistics import median
from time import perf_counter

from benchmark_request import issue
from prepare import git, snapshot

HERE = Path(__file__).resolve().parent
CASES = list(csv.DictReader((HERE / "search-cases.csv").read_text(encoding="utf-8").splitlines()))
COLUMNS = ["task", "mode", "build", "seconds", "processes", "target_rank", "shortlist_sha256"]
BEFORE = "9209878"
BEFORE_HASH = "5f40b38e1106ec72b263726eaaf9e43952dd645ece6317b94d6baf347002402f"


def previous(folder):
    """Load only the reviewed pre-change scout module. Its imports use the installed harness."""
    source = subprocess.check_output(["git", "show", f"{BEFORE}:src/callosum/abilities/look/scout.py"], cwd=HERE)
    if hashlib.sha256(source).hexdigest() != BEFORE_HASH:
        raise ValueError("Unexpected pre-change scout")
    return load_scout(folder / "previous_scout.py", source)


def load_scout(path: Path, source: bytes):
    """Load a reviewed search variant in a fresh temporary directory."""
    path.write_bytes(source)
    spec = importlib.util.spec_from_file_location(path.stem, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


async def run(split: Path, snapshots: Path, folder: Path):
    from callosum.abilities.look import scout

    rg = scout.RG
    if not rg:
        raise SystemExit("Install ripgrep for the comparison.")
    counter = 0

    def audit(event, args):
        nonlocal counter
        if event == "subprocess.Popen":
            counter += 1

    sys.addaudithook(audit)
    old = previous(folder)
    output = csv.writer(sys.stdout, lineterminator="\n")
    output.writerow(COLUMNS)
    os.environ["GIT_CEILING_DIRECTORIES"] = str(snapshots)
    for i, case in enumerate(CASES):
        root = snapshots / case["task"]
        if not root.is_dir() or (root / ".git").exists():
            raise ValueError(f"Expected an unpacked source archive at {root}")
        prompt = issue(split, case["task"])
        for j, mode in enumerate(("rg", "fallback") if i % 2 else ("fallback", "rg")):
            builds = (("before", old), ("after", scout))
            for label, lib in builds if (i // 2 + j) % 2 else builds[::-1]:
                lib.RG = rg if mode == "rg" else None
                terms = lib.terms(lib.subject(prompt), root)
                counter = 0
                start = perf_counter()
                *_, paths = await asyncio.wait_for(lib._shortlist(root, terms), timeout=30)
                seconds = perf_counter() - start
                references = case["reference_paths"].split()
                rank = next((k for k, p in enumerate(paths, 1) if p in references), 0)
                fingerprint = hashlib.sha256("\n".join(paths).encode()).hexdigest()
                output.writerow([case["task"], mode, label, f"{seconds:.6f}", counter, rank, fingerprint])
                sys.stdout.flush()


def summary(source: Path):
    with source.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    expected = {(r["task"], mode, build) for r in CASES for mode in ["rg", "fallback"] for build in ["before", "after"]}
    if len(rows) != len(expected) or {(r["task"], r["mode"], r["build"]) for r in rows} != expected:
        raise ValueError("Incomplete or mismatched measurements")
    for row in rows:
        if not (
            math.isfinite(float(row["seconds"]))
            and float(row["seconds"]) > 0
            and int(row["processes"]) >= 0
            and 0 <= int(row["target_rank"]) <= 24
            and re.fullmatch(r"[a-f0-9]{64}", row["shortlist_sha256"])
        ):
            raise ValueError(f"Invalid measurement for {row['task']}")
    for mode in ("rg", "fallback"):
        for build in ("before", "after"):
            group = [r for r in rows if r["mode"] == mode and r["build"] == build]
            ranks = [int(r["target_rank"]) for r in group]
            elapsed = median(float(r["seconds"]) for r in group)
            procs = median(int(r["processes"]) for r in group)
            print(
                f"{mode} {build} · {elapsed:.3f}s median · {procs:g} processes · {ranks.count(1)}/{len(group)} first · {sum(k > 0 for k in ranks)} listed"
            )
        identical = sum(
            len({r["shortlist_sha256"] for r in rows if r["task"] == c["task"] and r["mode"] == mode}) == 1
            for c in CASES
        )
        print(f"{identical}/{len(CASES)} identical ordered lists")


def django_tree(source: Path):
    revision = git(source, "rev-parse", "--verify", "HEAD^{tree}")
    if revision != "d62cf932ec2f41050c64ceae57b862c1b83a277d":
        raise ValueError("Expected the Django work directory built by prepare.py qa_router")
    return revision


def related(source: Path):
    """Time ranking of many references in one file with the first 100 lines already in context."""
    from callosum.abilities.look.engine import Seen
    from callosum.abilities.look.matches import Matches
    from callosum.abilities.related import candidates

    class Observed(Seen):
        checks = 0

        def _stamp(self, path):
            self.checks += 1
            return super()._stamp(path)

    cases = {
        "django/db/models/base.py": ["Field", "models", "field", "fields"],
        "tests/invalid_models_tests/test_models.py": ["models"],
        "tests/migrations/test_operations.py": ["models", "operations", "fields"],
    }
    revision = django_tree(source)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        for path, terms in cases.items():
            contents = subprocess.check_output(["git", "-C", source, "show", f"{revision}:{path}"])
            (work / path).parent.mkdir(parents=True, exist_ok=True)
            (work / path).write_bytes(contents)
            found = Matches()
            lines = contents.decode().splitlines()
            for term in terms:
                pattern = re.compile(rf"\b{term}\b")
                for n, line in enumerate(lines, 1):
                    if pattern.search(line):
                        found.record(term, path, n)
            seen = Observed(work)
            seen.add(path, 1, 100)
            seen.checks = 0
            start = perf_counter()
            items = candidates(work, found, seen, set(terms), {})
            elapsed = perf_counter() - start
            digest = hashlib.sha256(json.dumps([asdict(item) for item in items], sort_keys=True).encode()).hexdigest()
            print(path, found.count, len(items), digest, seen.checks, f"{elapsed:.6f}", sep=",")


def tree(source: Path):
    """Time the index written by an explicit tree walk, in a disposable copy of the local Django case."""
    from callosum.abilities.search.locate import index
    from callosum.abilities.search.locate.lexical import Lexical

    revision = django_tree(source)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "django"
        snapshot(source, revision, work)
        for stage in ("first", "unchanged"):
            start = perf_counter()
            idx = index.build(work, report=lambda _: None)
            built = perf_counter()
            db = Lexical(idx, work)
            db.open().close()
            finished = perf_counter()
            if git(work, "status", "--porcelain=v1"):
                raise ValueError("The code index changed Git status")
            print(
                ",".join(
                    map(
                        str,
                        [
                            stage,
                            len(idx.files),
                            sum(len(f.chunks) for f in idx.files.values()),
                            db.total,
                            (idx.home / index.INDEX_FILE).stat().st_size,
                            db.path.stat().st_size,
                            f"{built - start:.4f}",
                            f"{finished - built:.4f}",
                            f"{finished - start:.4f}",
                        ],
                    )
                ),
                flush=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--tree", type=Path, metavar="WORK", help="measure the optional index on a copy of the qa_router fixture"
    )
    mode.add_argument("--related", type=Path, metavar="WORK", help="time related code ranking on qa_router")
    mode.add_argument(
        "--run", nargs=2, type=Path, metavar=("VERIFIED_PARQUET", "SNAPSHOTS"), help="time both builds and emit CSV"
    )
    parser.add_argument("--file", type=Path, default=HERE / "search-revised.csv", help="read a recorded measurement")
    args = parser.parse_args()
    if args.tree:
        tree(args.tree)
    elif args.related:
        related(args.related)
    elif args.run:
        with tempfile.TemporaryDirectory() as tmp:
            asyncio.run(run(args.run[0], args.run[1].resolve(), Path(tmp)))
    else:
        summary(args.file)
