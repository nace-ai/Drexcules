# /// script
# requires-python = ">=3.12"
# dependencies = ["duckdb>=1.1"]
# ///
"""One SWE-bench Verified issue: its checkout, the agent's request, the agent's patch and the grader's input.

    uv run bench/verified/task.py checkout   django__django-16315 ~/src/django  WORK
    uv run bench/verified/task.py request    django__django-16315 test.parquet  > request.json
    uv run bench/verified/task.py prediction django__django-16315 WORK          > preds.json
    uv run bench/verified/task.py grader     django__django-16315 test.parquet  > instance.json

`test.parquet` is the Verified test split at the pinned revision (bench/AGENTS.md). `request` reads only the issue's
problem statement from it. `grader` reads the reference patch and tests: run it only where the agent cannot read.
"""

import argparse
import csv
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SPLIT_SHA256 = "a45b1fe4e2f0c8390b2b2938ac83e92ed5979000856808f3679c07812e9e6dcd"
TIMEOUT_S = 1500


def bases() -> dict[str, tuple[str, str]]:
    with (HERE / "tasks.csv").open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    indexed = {r["task"]: (r["repo"], r["base_commit"]) for r in rows}
    for task, (repo, sha) in indexed.items():
        if not re.fullmatch(r"[a-f0-9]{40}", sha) or not task.startswith(repo.replace("/", "__") + "-"):
            raise ValueError(f"Invalid checkout for {task}")
    return indexed


def git(repo: Path, *args: str, raw: bool = False, **env: str) -> str:
    clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    clean.update(env, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    out = subprocess.check_output(
        ["git", "-C", repo, *args], env=clean, text=True, encoding="utf-8", errors="replace" if raw else "strict"
    )
    return out if raw else out.strip()


def checkout(task: str, source: Path, work: Path) -> None:
    """The base commit and its history, fetched from a local clone. The clone itself stays out of the worker."""
    repo, base = bases()[task]
    if not source.is_dir() or git(source, "cat-file", "-t", base) != "commit":
        raise ValueError(f"Need a local clone of {repo} with commit {base}")
    work.mkdir()
    git(work, "init", "-q", "--template=", "-b", "main")
    fetch = ("-c", "protocol.allow=never", "-c", "protocol.file.allow=always", "fetch", "-q", "--no-tags")
    git(work, *fetch, "--no-recurse-submodules", str(source.resolve()), base)
    git(work, "checkout", "-q", "-B", "main", "FETCH_HEAD")
    git(work, "config", "user.name", "heval")
    git(work, "config", "user.email", "heval@localhost")
    if git(work, "rev-parse", "HEAD") != base or git(work, "status", "--porcelain"):
        raise ValueError("Checkout does not match the requested base")


def rows(split: Path, task: str, columns: str = "*") -> list[dict]:
    if split.suffix != ".parquet" or not split.is_file():
        raise ValueError("Supply the pinned Verified test split as a Parquet file")
    import duckdb

    with duckdb.connect() as con:
        result = con.execute(f"SELECT {columns} FROM read_parquet(?) WHERE instance_id = ?", [str(split), task])
        names = [d[0] for d in result.description]
        return [dict(zip(names, row, strict=True)) for row in result.fetchall()]


def request(task: str, split: Path) -> dict:
    found = rows(split, task, "problem_statement")
    if len(found) != 1 or not str(found[0]["problem_statement"]).strip():
        raise ValueError(f"Expected one nonempty problem statement for {task}")
    wrapper = (HERE / "prompt.txt").read_text(encoding="utf-8").removesuffix("\n")
    prompt = wrapper.replace("{issue}", found[0]["problem_statement"].strip())
    return {"prompt": prompt, "timeout": TIMEOUT_S, "say": [], "single": True}


def patch(work: Path, base: str) -> str:
    """Everything the agent changed against the base: untracked files, deletions, staged edits, its commits, binary
    data. The agent's own index is left as it was."""
    folder = work / ".git"
    if folder.is_symlink() or not folder.is_dir() or git(work, "rev-parse", "--show-prefix"):
        raise ValueError("Expected a dedicated Verified checkout")
    with tempfile.TemporaryDirectory() as tmp:
        index = Path(tmp) / "index"
        if (folder / "index").is_symlink():
            raise ValueError("Expected a regular Git index")
        if (folder / "index").is_file():
            shutil.copyfile(folder / "index", index)
        env = {"GIT_INDEX_FILE": str(index.resolve())}
        git(work, "add", "-A", **env)
        return git(work, "diff", "--cached", "--binary", "--no-ext-diff", "--no-textconv", base, raw=True, **env)


def prediction(task: str, work: Path) -> list[dict]:
    return [{"instance_id": task, "model_name_or_path": "bench", "model_patch": patch(work, bases()[task][1])}]


def grader(task: str, split: Path) -> list[dict]:
    with split.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SPLIT_SHA256:
            raise ValueError("Use the exact pinned Verified test split")
    found = rows(split, task)
    if len(found) != 1 or (found[0]["repo"], found[0]["base_commit"]) != bases()[task]:
        raise ValueError("Verified instance differs from the recorded checkout")
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    actions = parser.add_subparsers(dest="operation", required=True)
    commands = {name: actions.add_parser(name) for name in ("checkout", "request", "prediction", "grader")}
    for command in commands.values():
        command.add_argument("task", choices=sorted(bases()))
    commands["checkout"].add_argument("source", type=Path)
    commands["checkout"].add_argument("work", type=Path)
    for name in ("request", "grader"):
        commands[name].add_argument("split", type=Path)
    commands["prediction"].add_argument("work", type=Path)
    args = parser.parse_args()
    try:
        if args.operation == "checkout":
            checkout(args.task, args.source, args.work)
        elif args.operation == "request":
            print(json.dumps(request(args.task, args.split)))
        elif args.operation == "prediction":
            print(json.dumps(prediction(args.task, args.work)))
        else:
            print(json.dumps(grader(args.task, args.split), default=str))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
