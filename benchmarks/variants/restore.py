"""Restore pilot packages from a full Git clone. Check every source fingerprint if called without arguments."""

import argparse
import hashlib
import io
import os
import subprocess
import tarfile
import tempfile
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
BUILDS = tomllib.loads((HERE / "builds.toml").read_text(encoding="utf-8"))


def fingerprint(package: Path) -> str:
    """Digest sorted pairs of module path and lowercase file digest. Works on an installed package too."""
    digest = hashlib.sha256()
    for name in sorted(p.relative_to(package).as_posix() for p in package.rglob("*.py")):
        sha = hashlib.sha256((package / name).read_bytes()).hexdigest()
        digest.update(f"{name}\0{sha}\n".encode())
    return digest.hexdigest()


def export(folder: Path, revision: str, *files: str):
    data = subprocess.check_output(["git", "archive", revision, "--", *files], cwd=HERE.parents[1])
    with tarfile.open(fileobj=io.BytesIO(data)) as tar:
        tar.extractall(folder, filter="data")


def restore(label: str, folder: Path):
    spec = BUILDS[label]
    folder = folder.resolve()
    folder.mkdir()
    export(folder, spec["revision"], "src", "README.md", "LICENSE", "pyproject.toml", "uv.lock")
    if "take" in spec:
        export(folder, spec["take"], *spec["files"])
    if "patch" in spec:
        # The destination might itself live below another working tree.
        clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        clean["GIT_CEILING_DIRECTORIES"] = str(folder.parent)
        subprocess.run(["git", "apply", "--no-index", str(HERE / spec["patch"])], cwd=folder, env=clean, check=True)
    if fingerprint(folder / "src/callosum") != spec["sha256"]:
        raise ValueError(f"Source mismatch for {label}. Do not use this copy.")
    return spec.get("flags", [])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name", choices=BUILDS, nargs="?")
    parser.add_argument("destination", type=Path, nargs="?", help="a new folder")
    args = parser.parse_args()
    if args.name and args.destination:
        flags = restore(args.name, args.destination)
        print(f"Verified {args.name} in {args.destination}")
        if flags:
            print("Use additional flags", *flags)
    elif not args.name and not args.destination:
        with tempfile.TemporaryDirectory() as tmp:
            for arm in BUILDS:
                restore(arm, Path(tmp) / arm)
        print(f"Verified {len(BUILDS)} build labels")
    else:
        parser.error("Supply both a build label and destination, or neither.")


if __name__ == "__main__":
    main()
