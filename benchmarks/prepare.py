"""Prepare a local benchmark case. No network access or agent execution."""

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
MANIFEST = tomllib.loads((HERE / "cases.toml").read_text(encoding="utf-8"))
CASES = MANIFEST["cases"]
CALL = "99c55e866b7d02df350fea998244793d77fdfd52"
DJANGO = "4884a87e022056eda10534c13d74e49b8cdda632"
BUG_TREE = "7dc2480142624612250de8309e4db072fe282577"


def git(repo: Path, *args: str, **env: str) -> str:
    clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    clean.update(env, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    return subprocess.check_output(["git", "-C", repo, *args], env=clean, text=True).strip()


def snapshot(repo: Path, sha: str, out: Path):
    """Use only the pinned tree. Leave the source's index, refs and worktree untouched."""
    expected = git(repo, "rev-parse", "--verify", sha + "^{tree}")
    out.mkdir()
    with tempfile.TemporaryDirectory() as tmp:
        index = str(Path(tmp) / "index")
        git(repo, "read-tree", sha, GIT_INDEX_FILE=index)
        git(repo, "checkout-index", "-a", GIT_WORK_TREE=str(out.resolve()), GIT_INDEX_FILE=index)
    git(out, "init", "-q", "--template=", "-b", "main")
    commit(out, "base" if sha == DJANGO else "callosum", expected)


def commit(folder: Path, message: str, expected: str):
    git(folder, "add", "-f", ".")
    if git(folder, "write-tree") != expected:
        raise ValueError("The extracted fixture differs from the pinned tree")
    git(folder, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "-qm", message)


def seed_regression(folder: Path):
    """Recreate the single failing edit in the isolated test copy of the historical agent."""
    file = folder / "src/callosum/guard.py"
    old = file.read_text()
    target = "and all(_segment_safe("
    if old.count(target) != 1:
        raise ValueError("Missing the original guard expression")
    file.write_text(old.replace(target, "and any(_segment_safe("))
    commit(folder, "guard: read each command of a chain", BUG_TREE)


def papers(folder: Path):
    expected = {}
    for line in (HERE / "papers.sha256").read_text().splitlines():
        digest, name = line.split("  ")
        expected[name] = digest
    actual = {p.name for p in folder.iterdir() if p.name != ".callosum_workspace"}
    if actual != expected.keys():
        raise ValueError("Supply exactly the PDFs listed in papers.sha256")
    for name, wanted in expected.items():
        with (folder / name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != wanted:
                raise ValueError(f"Wrong PDF checksum for {name}")


def populate(source: str, destination: Path, original: Path | None):
    if source in MANIFEST["files"]:
        destination.mkdir()
        for name, data in MANIFEST["files"][source].items():
            path = destination / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data.encode())
            if path.suffix == ".sh":
                path.chmod(0o755)
    elif source in ("callosum_main", "callosum_bug"):
        snapshot(HERE.parent, CALL, destination)
        if source == "callosum_bug":
            seed_regression(destination)
    elif original is None:
        raise ValueError(f"Provide --source for {source}")
    elif source == "django":
        snapshot(original, DJANGO, destination)
    elif source in ("office", "bigpapers", "bigpapers_warm"):
        if destination.is_relative_to(original):
            raise ValueError("Choose a destination outside the source folder")
        if any(p.is_symlink() for p in original.rglob("*")):
            raise ValueError("Use a fixture without symlinks")
        if source == "office":
            if not original.with_name(original.name + ".answers.json").is_file():
                raise ValueError("Missing answer key. Generate the original with make_drive.py")
            if sum(p.is_file() for p in original.rglob("*")) != 104:
                raise ValueError("Use a pristine copy of the 104-file drive")
        else:
            papers(original)
            if source == "bigpapers_warm" and not (original / ".callosum_workspace/index.sqlite").is_file():
                raise ValueError("Build the index with python -m callosum.workspace on the source folder first")
        exclude = None if source == "bigpapers_warm" else shutil.ignore_patterns(".callosum_workspace")
        shutil.copytree(original, destination, ignore=exclude)
    else:
        raise ValueError(f"Unknown source {source}")


def prepare(task: str, output: Path, source: Path | None = None, port: int | None = None):
    spec = CASES[task]
    if task == "server" and (not port or not 1024 <= port <= 65535):
        raise ValueError("Set --port to a free local port from 1024 through 65535")
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Use a new output folder. Already exists at {output}")
    output = output.resolve()
    source = source.resolve() if source else None
    if source and output.is_relative_to(source):
        raise ValueError("Choose a destination outside the source folder")
    output.mkdir(mode=0o700, parents=True)
    populate(spec["source"], output / "work", source)
    request = {"prompt": spec["prompt"].format(port=port), "say": spec.get("say", []), "timeout": 600}
    with (output / "request.json").open("x", encoding="utf-8") as stream:
        json.dump(request, stream, indent=2, ensure_ascii=False)
        stream.write("\n")
    (output / "check.sh").write_text("#!/bin/sh\nset -eu\n" + spec["check"] + "\n")
    print(f"Prepared {task} in {output}")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("task", choices=CASES)
    p.add_argument("output", type=Path, help="New directory for work/, request.json and check.sh")
    p.add_argument("--port", type=int, help="Free local port for the server task")
    p.add_argument("--source", type=Path, help="Django repository, generated office drive or paper folder")
    args = p.parse_args()
    try:
        prepare(args.task, args.output, args.source, args.port)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    main()
