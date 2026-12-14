"""Measure an unindexed copy of the paper folder, retaining the source directory unchanged."""

import argparse
import hashlib
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import closing, contextmanager
from pathlib import Path

from prepare import papers


@contextmanager
def entries(folder: Path):
    index = folder.resolve() / ".callosum_workspace/index.sqlite"
    with closing(sqlite3.connect(index.as_uri() + "?mode=ro", uri=True)) as con:
        states = dict(con.execute("SELECT state, count(*) FROM files GROUP BY state"))
        yield (
            states,
            con.execute("SELECT path, page, title, body FROM passages WHERE page>0 ORDER BY path, page, rowid"),
        )


def inspect_index(folder: Path) -> dict:
    with entries(folder) as (states, rows):
        digest = hashlib.sha256()
        pages = 0
        for entry in rows:
            digest.update(json.dumps(entry, separators=(",", ":"), ensure_ascii=False).encode())
            digest.update(b"\n")
            pages += 1
    return {"states": states, "passages": pages, "sha256": digest.hexdigest()}


def changes(before: Path, after: Path) -> list[dict]:
    """Compare the same passages in order. Avoid writing any extracted text."""
    result = []
    with entries(before) as (_, previous), entries(after) as (_, current):
        for a, b in zip(previous, current, strict=True):
            if a == b:
                continue
            if a[:2] != b[:2]:
                raise ValueError(f"Passages out of alignment at {a[:2]!r} and {b[:2]!r}")
            result.append(
                dict(
                    paper=a[0],
                    page=a[1],
                    changed_title=int(a[2] != b[2]),
                    before_chars=len(a[3]),
                    after_chars=len(b[3]),
                    before_sha256=hashlib.sha256(a[3].encode()).hexdigest(),
                    after_sha256=hashlib.sha256(b[3].encode()).hexdigest(),
                )
            )
    return result


def measure(folder: Path, command: list[str]) -> dict:
    if (folder / ".callosum_workspace").exists():
        raise ValueError("Use a new folder without an existing index")
    started = time.monotonic()
    p = subprocess.run(
        [*command, "-m", "callosum.workspace", str(folder.resolve())],
        cwd=folder,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        timeout=1200,
        check=True,
    )
    seconds = time.monotonic() - started
    glimpse = re.search(r"glimpsed: the first page of (\d+) PDFs in ([\d.]+)s", p.stdout)
    if not glimpse:
        raise ValueError("No first-page timing in the index log")
    return {
        "full_s": round(seconds, 3),
        "first_s": float(glimpse[2]),
        "first": int(glimpse[1]),
        **inspect_index(folder),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="the versioned PDFs listed in papers.sha256")
    parser.add_argument("--python", type=Path, default=Path(sys.executable), help="interpreter with Callosum installed")
    parser.add_argument("--compare-with", type=Path, help="also build with a previous interpreter and compare passages")
    args = parser.parse_args()
    papers(args.source)
    with tempfile.TemporaryDirectory() as tmp:

        def fresh(label: str, python: Path):
            target = Path(tmp) / label
            shutil.copytree(args.source, target, ignore=shutil.ignore_patterns(".callosum_workspace"))
            return target, measure(target, [str(python.absolute())])

        current, stats = fresh("current", args.python)
        if args.compare_with:
            previous, baseline = fresh("previous", args.compare_with)
            stats = dict(current=stats, baseline=baseline, changes=changes(previous, current))
        print(json.dumps(stats))


if __name__ == "__main__":
    main()
