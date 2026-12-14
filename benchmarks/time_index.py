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
from contextlib import closing
from pathlib import Path

from prepare import papers


def inspect_index(folder: Path) -> dict:
    index = folder.resolve() / ".callosum_workspace/index.sqlite"
    with closing(sqlite3.connect(index.as_uri() + "?mode=ro", uri=True)) as con:
        states = dict(con.execute("SELECT state, count(*) FROM files GROUP BY state"))
        digest = hashlib.sha256()
        pages = 0
        for entry in con.execute(
            "SELECT path, page, title, body FROM passages WHERE page>0 ORDER BY path, page, rowid"
        ):
            digest.update(json.dumps(entry, separators=(",", ":"), ensure_ascii=False).encode())
            digest.update(b"\n")
            pages += 1
    return {"states": states, "passages": pages, "sha256": digest.hexdigest()}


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
    args = parser.parse_args()
    papers(args.source)
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "papers"
        shutil.copytree(args.source, target, ignore=shutil.ignore_patterns(".callosum_workspace"))
        print(json.dumps(measure(target, [str(args.python.absolute())])))


if __name__ == "__main__":
    main()
