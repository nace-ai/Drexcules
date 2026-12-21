"""Check release contents and run the bare wheel outside the checkout, without model credentials."""

import json
import os
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import zipfile
from email.parser import BytesParser
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROJECT = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
PACKAGE = f"{PROJECT['name']}-{PROJECT['version']}"


def contents(folder: Path) -> Path:
    source = folder / f"{PACKAGE}.tar.gz"
    wheel = folder / f"{PACKAGE}-py3-none-any.whl"
    required = {"drexcules/llm/prices.toml", "drexcules/tui/styles.tcss", "drexcules/__main__.py"}
    license_text = (ROOT / "LICENSE").read_bytes()
    if not license_text.strip():
        raise ValueError("Empty project license")
    with tarfile.open(source) as archive:
        code = set()
        for member in archive.getmembers():
            name = Path(member.name).relative_to(PACKAGE)
            if not member.isfile() or ".." in name.parts:
                raise ValueError(f"Unexpected source entry {name}")
            if name.parts[0] == "src":
                code.add(name.relative_to("src").as_posix())
            elif name.parts[0] != "tests" and name.as_posix() not in {
                ".gitignore",
                "LICENSE",
                "pyproject.toml",
                "README.md",
                "PKG-INFO",
                "uv.lock",
            }:
                raise ValueError(f"Unexpected source entry {name}")
            if name.name.startswith(".env") or "__pycache__" in name.parts:
                raise ValueError(f"Local file in archive {name}")
        if archive.extractfile(f"{PACKAGE}/LICENSE").read() != license_text:
            raise ValueError("Source license differs from LICENSE")
        source_metadata = BytesParser().parsebytes(archive.extractfile(f"{PACKAGE}/PKG-INFO").read())
    with zipfile.ZipFile(wheel) as archive:
        dist = f"{PACKAGE}.dist-info/"
        packaged = {name for name in archive.namelist() if not name.startswith(dist)}
        if code != packaged or not required.issubset(code):
            raise ValueError("Check package data in both distributions")
        for name in packaged:
            if not name.startswith("drexcules/") or (not name.endswith(".py") and name not in required):
                raise ValueError(f"Unexpected wheel entry {name}")
        metadata = BytesParser().parsebytes(archive.read(dist + "METADATA"))
        if metadata["Name"] != PROJECT["name"] or metadata["Version"] != PROJECT["version"]:
            raise ValueError("Distribution identity differs from the client manifest")
        if archive.read(dist + "licenses/LICENSE") != license_text:
            raise ValueError("Wheel license differs from LICENSE")
        for info in (source_metadata, metadata):
            if info["License-Expression"] != PROJECT["license"] or info["License-File"] != "LICENSE":
                raise ValueError("Distribution license metadata differs from pyproject.toml")
    return wheel


def smoke(wheel: Path, folder: Path):
    env = folder / "venv"
    subprocess.run(["uv", "venv", "--python", sys.executable, env], check=True)
    python = env / "bin/python"
    cli = env / "bin/drexcules"
    subprocess.run(["uv", "pip", "install", "--python", python, wheel], check=True)
    work = folder / "empty"
    work.mkdir()
    clean = {"HOME": str(folder), "PATH": f"{env}/bin{os.pathsep}{os.defpath}", "TERM": "dumb", "PYTHONUTF8": "1"}

    def check(*cmd, expected=0):
        result = subprocess.run(cmd, env=clean, cwd=work, stdout=subprocess.PIPE, text=True, timeout=45)
        if result.returncode != expected:
            raise ValueError(f"Unexpected exit code {result.returncode} running {cmd[0]} {cmd[1]}")
        return result.stdout

    if check(cli, "--version").strip() != f"drexcules {PROJECT['version']}":
        raise ValueError("Version mismatch")
    status = json.loads(check(cli, "--doctor", "--json", expected=1))
    if not status["offline"] or status["ok"]:
        raise ValueError("Expected missing credentials in a fresh install")
    if not any(row["name"] == "Tree walk" and "[walk]" in row["detail"] for row in status["checks"]):
        raise ValueError("Unexpected tree walk dependencies in the base wheel")
    check(
        python,
        "-I",
        "-c",
        "import asyncio, importlib.util, pathlib\n"
        "from drexcules.abilities.look.scout import scout\n"
        "assert not any(importlib.util.find_spec(m) for m in ('numpy','scipy','networkx'))\n"
        "pathlib.Path('demo.py').write_text('def silver_birch(): return 5')\n"
        "found = asyncio.run(scout(pathlib.Path.cwd(), 'Find silver_birch', None))\n"
        "assert any(c.path == 'demo.py' for c in found.chunks)\n"
        "pathlib.Path('demo.py').unlink()",
    )
    stream = check(python, "-I", "-m", "drexcules", "--demo", "--json")
    events = [json.loads(line) for line in stream.splitlines()]
    ids = {e["id"] for e in events if e["type"] == "tool_start" and e.get("owner") == "check"}
    checks = [e["ok"] for e in events if e["type"] == "tool_done" and e["id"] in ids]
    if checks != [False, True] or events[-1].get("s2_calls") != 1 or events[-1].get("stopped") or list(work.iterdir()):
        raise ValueError(f"Installed demo failed its isolated repair. Check outcomes {checks}")


if __name__ == "__main__":
    path = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "dist"
    with tempfile.TemporaryDirectory() as tmp:
        smoke(contents(path), Path(tmp))
    print(f"{PACKAGE} source, wheel and isolated repair passed")
