"""Prepare one everyday task: its workspace, the request for the worker and the grader's check. No network or model.

    python bench/prepare.py calc_bug /tmp/attempt/task
    python bench/prepare.py qa_router /tmp/attempt/task --source ~/src/django
    python bench/prepare.py server /tmp/attempt/task --port 8765

The output holds `work/` (the agent's workspace), `request.json` (for bench/worker.py) and
`check.sh` (for the grader, run in `work/` after the agent stops).
"""

import argparse
import json
import os
import subprocess
import tempfile
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
MANIFEST = tomllib.loads((HERE / "tasks.toml").read_text(encoding="utf-8"))
TASKS = MANIFEST["cases"]
# An earlier revision of this agent's own source, in this repository's history: the code tasks run on it.
AGENT_SOURCE = "99c55e866b7d02df350fea998244793d77fdfd52"
DJANGO = "4884a87e022056eda10534c13d74e49b8cdda632"
BUG_TREE = "7dc2480142624612250de8309e4db072fe282577"  # the agent's source with the seeded guard regression
TIMEOUT_S = 600


def git(repo: Path, *args: str, **env: str) -> str:
    clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    clean.update(env, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    return subprocess.check_output(["git", "-C", repo, *args], env=clean, text=True).strip()


def commit(folder: Path, message: str, expected: str) -> None:
    git(folder, "add", "-f", ".")
    if git(folder, "write-tree") != expected:
        raise ValueError("The extracted fixture differs from the pinned tree")
    git(folder, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", message)


def snapshot(repo: Path, sha: str, out: Path, message: str) -> None:
    """Only the pinned tree, as a new repository. The source's index, refs and worktree are left alone."""
    try:
        expected = git(repo, "rev-parse", "--verify", sha + "^{tree}")
    except subprocess.CalledProcessError:
        raise ValueError(f"{repo} has no commit {sha}: use a full clone") from None
    out.mkdir()
    with tempfile.TemporaryDirectory() as tmp:
        index = str(Path(tmp) / "index")
        git(repo, "read-tree", sha, GIT_INDEX_FILE=index)
        git(repo, "checkout-index", "-a", GIT_WORK_TREE=str(out.resolve()), GIT_INDEX_FILE=index)
    git(out, "init", "-q", "--template=", "-b", "main")
    commit(out, message, expected)


def seed_regression(folder: Path) -> None:
    """The one edit fix_guard asks the agent to find: a chain of commands read as safe if any part is."""
    file = folder / "src/callosum/guard.py"
    old = file.read_text()
    target = "and all(_segment_safe("
    if old.count(target) != 1:
        raise ValueError("Missing the original guard expression")
    file.write_text(old.replace(target, "and any(_segment_safe("))
    commit(folder, "guard: read each command of a chain", BUG_TREE)


def populate(source: str, destination: Path, django: Path | None) -> None:
    if source in MANIFEST["files"]:
        destination.mkdir()
        for name, data in MANIFEST["files"][source].items():
            path = destination / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data.encode())
            if path.suffix == ".sh":
                path.chmod(0o755)
    elif source in ("callosum_main", "callosum_bug"):
        snapshot(HERE.parent, AGENT_SOURCE, destination, "callosum")
        if source == "callosum_bug":
            seed_regression(destination)
    elif source == "django":
        if django is None:
            raise ValueError("Pass --source, a Django clone that has commit " + DJANGO)
        snapshot(django, DJANGO, destination, "base")
    else:
        raise ValueError(f"Unknown source {source}")


def prepare(task: str, output: Path, django: Path | None = None, port: int | None = None) -> None:
    spec = TASKS[task]
    if task == "server" and (not port or not 1024 <= port <= 65535):
        raise ValueError("Set --port to a free local port from 1024 through 65535")
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Use a new output folder: {output} exists")
    output = output.resolve()
    output.mkdir(mode=0o700, parents=True)
    populate(spec["source"], output / "work", django.resolve() if django else None)
    request = {"prompt": spec["prompt"].format(port=port), "say": spec.get("say", []), "timeout": TIMEOUT_S}
    (output / "request.json").write_text(json.dumps(request, indent=2, ensure_ascii=False) + "\n")
    (output / "check.sh").write_text("#!/bin/sh\nset -eu\n" + spec["check"] + "\n")


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("task", choices=TASKS)
    p.add_argument("output", type=Path, help="a new directory for work/, request.json and check.sh")
    p.add_argument("--port", type=int, help="a free local port, for the server task")
    p.add_argument("--source", type=Path, help="a Django clone, for qa_router and qa_csrf")
    args = p.parse_args()
    try:
        prepare(args.task, args.output, args.source, args.port)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        p.error(str(exc))
    print(f"Prepared {args.task} in {args.output}")


if __name__ == "__main__":
    main()
