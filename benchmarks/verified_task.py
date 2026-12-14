"""Reconstruct a Verified checkout, collect the agent's patch or prepare a separate grader."""

import argparse
import csv
import hashlib
import json
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from benchmark_request import VERIFIED
from git_commands import git
from results import HERE

SPLIT_SHA256 = "a45b1fe4e2f0c8390b2b2938ac83e92ed5979000856808f3679c07812e9e6dcd"


def bases():
    with (HERE / "verified-bases.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    indexed = {r["task"]: (r["repo"], r["base_commit"]) for r in rows}
    if len(rows) != len(indexed) or indexed.keys() != VERIFIED:
        raise ValueError("Verified checkouts disagree with the plan")
    for task, (repo, sha) in indexed.items():
        if not re.fullmatch(r"[a-f0-9]{40}", sha) or not task.startswith(repo.replace("/", "__") + "-"):
            raise ValueError(f"Invalid checkout for {task}")
    return indexed


def checkout(task: str, source: Path, work: Path):
    """Fetch just the base and its history from a local clone. Never expose the source clone to the worker."""
    repo, base = bases()[task]
    if not source.is_dir() or git(source, "cat-file", "-t", base) != "commit":
        raise ValueError(f"Need a local clone of {repo} with commit {base}")
    work.mkdir()
    git(work, "init", "-q", "--template=", "-b", "main")
    git(
        work,
        "-c",
        "protocol.allow=never",
        "-c",
        "protocol.file.allow=always",
        "fetch",
        "-q",
        "--no-tags",
        "--no-recurse-submodules",
        str(source.resolve()),
        base,
    )
    git(work, "checkout", "-q", "-B", "main", "FETCH_HEAD")
    git(work, "config", "user.name", "heval")
    git(work, "config", "user.email", "heval@localhost")
    if git(work, "rev-parse", "HEAD") != base or git(work, "status", "--porcelain"):
        raise ValueError("Checkout does not match the requested base")


def prediction(task: str, work: Path):
    """Run inside the isolated worker after the agent stops, with its own Git index left intact."""
    base = bases()[task][1]
    folder = work / ".git"
    if folder.is_symlink() or not folder.is_dir() or git(work, "rev-parse", "--show-prefix"):
        raise ValueError("Expected a dedicated Verified checkout")
    with tempfile.TemporaryDirectory() as tmp:
        index = Path(tmp) / "index"
        source = folder / "index"
        if source.is_symlink():
            raise ValueError("Expected a regular Git index")
        if source.is_file():
            shutil.copyfile(source, index)
        env = {"GIT_INDEX_FILE": str(index.resolve())}
        # Include untracked files, deletions, staged edits, changes to HEAD and binary data.
        git(work, "add", "-A", **env)
        patch = git(work, "diff", "--cached", "--binary", "--no-ext-diff", "--no-textconv", base, raw=True, **env)
    return [{"instance_id": task, "model_name_or_path": "heval", "model_patch": patch}]


def grader(task: str, split: Path):
    """Run exclusively on the grader. This output includes the reference solution and tests."""
    with split.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SPLIT_SHA256:
            raise ValueError("Use the exact pinned Verified test split")
    import duckdb

    with duckdb.connect() as con:
        result = con.execute("SELECT * FROM read_parquet(?) WHERE instance_id = ?", [str(split.resolve()), task])
        names = [d[0] for d in result.description]
        rows = [dict(zip(names, row, strict=True)) for row in result.fetchall()]
    if len(rows) != 1 or (rows[0]["repo"], rows[0]["base_commit"]) != bases()[task]:
        raise ValueError("Verified instance differs from the recorded checkout")
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="operation", required=True)
    prepare = actions.add_parser("checkout", help="create a new work directory from a local Git clone")
    collect = actions.add_parser("prediction", help="write preds.json to stdout inside the isolated worker")
    evaluate = actions.add_parser("grader", help="write instance.json with answer keys, only on the separate grader")
    for command in (prepare, collect, evaluate):
        command.add_argument("task", choices=sorted(VERIFIED))
    prepare.add_argument("source", type=Path)
    prepare.add_argument("work", type=Path)
    collect.add_argument("work", type=Path)
    evaluate.add_argument("split", type=Path)
    args = parser.parse_args()
    try:
        if args.operation == "checkout":
            checkout(args.task, args.source, args.work)
        elif args.operation == "prediction":
            print(json.dumps(prediction(args.task, args.work)))
        else:
            print(json.dumps(grader(args.task, args.split)))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
