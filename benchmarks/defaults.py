"""Check which behavior the measured wheel and the renamed release share, without model calls.

Run from a full checkout with `uv run --frozen python benchmarks/defaults.py`. This compares
specific code and settings. The packages have different identities, session and index locations,
environment variables and user interfaces. Reproducing a score still requires the measured wheel.
"""

import argparse
import ast
import os
import sys
import tempfile
from dataclasses import asdict
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

from results import FOLLOWUP, HERE, PLAN
from variants.restore import export, fingerprint
from worker import MODELS, command

RELEASE = "f0062f8554487e4b4846ac2f89f22567d798eb85"
MEASURED = PLAN["packages"][FOLLOWUP["arm"]]


def policy(package: Path) -> dict[str, str]:
    """Compare the loop, decisions, generation cues and abilities. Preserve every prompt literal."""
    paths = {p.relative_to(package).as_posix() for p in package.rglob("*.py")}
    # Exclude entry points and storage, environment and setup differences. Compare client settings below.
    excepted = {
        "__init__.py",
        "cli.py",
        "demo.py",
        "doctor.py",
        "names.py",
        "commands.py",
        "environment.py",
        "changes.py",
        "images.py",
        "sessions.py",
        "python_source.py",
        "llm/prices.py",
        "abilities/search/__init__.py",
        "abilities/search/locate/index.py",
        "workspace/index.py",
        "workspace/extract.py",
        "workspace/tools.py",
    }
    # The only non-import literals normalized are the package-specific Python launch commands.
    launches = {
        "tools.py": f"from {package.name}.pytool import *; import runpy; runpy.run_path(",
        "workspace/job.py": f"{package.name}.workspace",
    }
    trees = {}
    for name in sorted(paths - excepted):
        if name.startswith("tui/"):
            continue
        tree = ast.parse((package / name).read_text(encoding="utf-8"))
        # Both client factories read the new environment variable names. Exercise them below.
        factory = {"system1/client.py": "from_env", "system2.py": "from_ref"}.get(name)
        if factory:
            tree.body = [
                node
                for node in tree.body
                if not (isinstance(node, ast.FunctionDef) and node.name == factory)
                and not (isinstance(node, ast.ImportFrom) and node.module == f"{package.name}.names")
            ]
        for node in ast.walk(tree):
            if isinstance(node, ast.Constant) and name in launches and node.value == launches[name]:
                node.value = node.value.replace(package.name + ".", "agent.", 1)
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
        job = {"prompt": "Read the project", "say": []}
        runs = {"default": ["-p", job["prompt"]]}
        runs.update({model: command(package.name, model, job)[1:] for model in MODELS})
        results = {}
        for key, flags in runs.items():
            args = cli.parser().parse_args(["--no-session", "--cwd", str(work), *flags])
            rt = cli.build(args, None)
            results[key] = {
                "decision": rt.s1.name,
                "attempts": rt.s1.attempts,
                "timeout": rt.s1.timeout_s,
                "hedge": rt.s1.hedge_s,
                "generator": rt.s2.ref,
                "provider": rt.s2.api,
                "max_output_tokens": rt.s2.max_output_tokens,
                "effort": rt.s2.effort,
                "thinking": rt.s2.thinking,
                "settings": asdict(rt.settings),
            }
        return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--checkout", action="store_true", help="compare the current checkout instead of the pinned rename"
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        before, after = root / "measured/src/callosum", root / "release/src/drexon"
        export(before.parents[1], MEASURED["revision"], "src", "pyproject.toml")
        if args.checkout:
            after = HERE.parent / "src/drexon"
        else:
            export(after.parents[1], RELEASE, "src", "pyproject.toml")
        if fingerprint(before) != MEASURED["sha256"]:
            raise ValueError("Measured Python sources differ from the recorded wheel")
        if (before / "llm/prices.toml").read_bytes() != (after / "llm/prices.toml").read_bytes():
            raise ValueError("The bundled price table differs")
        old, new = policy(before), policy(after)
        if old != new:
            changed = sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k))
            raise ValueError(f"Review these controller changes: {changed}")
        work = root / "project"
        work.mkdir()
        with patch.dict(
            os.environ,
            {
                "HOME": str(root),
                "DREX_API_KEY": "unused",
                "ANTHROPIC_API_KEY": "unused",
                "OPENROUTER_API_KEY": "unused",
            },
            clear=True,
        ):
            previous, current = settings(before, work), settings(after, work)
        if previous != current:
            raise ValueError("The active settings differ")
        defaults = current["default"]
        print(f"Matched {len(old)} modules, the price table and {len(defaults['settings'])} headless settings")
        print(f"Matched default models {defaults['decision']} and {defaults['generator']}")
        for key, (ref, effort) in MODELS.items():
            if current[key]["generator"] != ref or current[key]["effort"] != effort:
                raise ValueError(f"Worker configuration mismatch for {key}")
            print(f"Matched worker configuration for {ref} at {effort} effort")


if __name__ == "__main__":
    main()
