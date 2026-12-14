"""Check which behavior the measured wheel and the renamed release share, without model calls.

Run from a full checkout with `uv run --frozen python benchmarks/defaults.py`. This compares
specific code and settings. The packages have different identities, session and index locations,
environment variables and user interfaces. Reproducing a score still requires the measured wheel.
"""

import ast
import os
import sys
import tempfile
from dataclasses import asdict
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

from results import FOLLOWUP, PLAN
from variants.restore import export, fingerprint

RELEASE = "f0062f8554487e4b4846ac2f89f22567d798eb85"
MEASURED = PLAN["packages"][FOLLOWUP["arm"]]


def policy(package: Path) -> dict[str, str]:
    """Compare the loop, decisions, generation cues and abilities. Preserve every prompt literal."""
    paths = ["runtime.py", "settings.py", "decisions.py", "prompts.py", "state.py", "verification.py"]
    # The package hint in search/__init__ and skipped cache names in locate/index changed.
    excepted = {"abilities/search/__init__.py", "abilities/search/locate/index.py"}
    paths.extend(p.relative_to(package).as_posix() for p in (package / "abilities").rglob("*.py"))
    trees = {}
    for name in sorted(set(paths) - excepted):
        tree = ast.parse((package / name).read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module and node.module.split(".")[0] == package.name:
                node.module = "agent" + node.module[len(package.name) :]
            if isinstance(
                node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
            ) and ast.get_docstring(node):
                del node.body[0]
        trees[name] = ast.dump(tree)
    return trees


def settings(package: Path, work: Path) -> dict:
    """Parse normal CLI defaults and build both clients offline, with no operator overrides."""
    with patch.object(sys, "path", [str(package.parent), *sys.path]):
        cli = import_module(package.name + ".cli")
        if Path(cli.__file__).parent != package:
            raise RuntimeError("Run this check in a fresh interpreter")
        args = cli.parser().parse_args(["--no-session", "--cwd", str(work), "-p", "Read the project"])
        rt = cli.build(args, None)
        return {
            "decision": rt.s1.name,
            "generator": rt.s2.ref,
            "effort": rt.s2.effort,
            "thinking": rt.s2.thinking,
            "settings": asdict(rt.settings),
        }


def main():
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        before, after = root / "measured/src/callosum", root / "release/src/drexon"
        for package, rev in ((before, MEASURED["revision"]), (after, RELEASE)):
            export(package.parents[1], rev, "src", "pyproject.toml")
        if fingerprint(before) != MEASURED["sha256"]:
            raise ValueError("Measured Python sources differ from the recorded wheel")
        old, new = policy(before), policy(after)
        if old != new:
            changed = sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
            raise ValueError(f"Review these controller changes: {changed}")
        work = root / "project"
        work.mkdir()
        with patch.dict(
            os.environ, {"HOME": str(root), "DREX_API_KEY": "unused", "ANTHROPIC_API_KEY": "unused"}, clear=True
        ):
            previous, current = settings(before, work), settings(after, work)
        if previous != current:
            raise ValueError("The active settings differ")
        print(f"Matched {len(old)} modules and {len(current['settings'])} headless settings")
        print(f"Matched models {current['decision']} and {current['generator']}, including effort and thinking")


if __name__ == "__main__":
    main()
