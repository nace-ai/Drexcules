"""Offline startup diagnostics. Do not list endpoints, keys or session contents."""

from __future__ import annotations

import json
import os
import shutil
import textwrap
from pathlib import Path

from drexcules import __version__
from drexcules.environment import git_executable
from drexcules.llm.registry import PROVIDERS, ConfigError, resolve_endpoint
from drexcules.names import setting
from drexcules.system1.client import DEFAULT_MODEL as DEFAULT_DECISION
from drexcules.system1.client import from_env
from drexcules.system2 import DEFAULT_MODEL as DEFAULT_GENERATOR


def inspect(cwd: Path, system1: str | None, model: str | None, web_search: bool, *, walk: bool = False) -> dict:
    checks = []

    def add(name: str, detail: str, state: str = "ok") -> None:
        checks.append({"name": name, "state": state, "detail": detail})

    if cwd.is_dir() and os.access(cwd, os.R_OK | os.X_OK):
        add("Project", str(cwd.resolve()))
    else:
        add("Project", f"Cannot open {cwd}. Use --cwd with an existing directory.", "error")
    decision = system1 or setting("SYSTEM1") or DEFAULT_DECISION
    generator = model or setting("SYSTEM2") or DEFAULT_GENERATOR
    try:
        from_env(decision)  # constructs a backend without connecting to it
        add("System 1", f"{decision} · key set")
    except ConfigError as exc:
        add("System 1", f"{decision} · {exc}", "error")
    try:
        endpoint = resolve_endpoint(generator, os.environ)
        detail = "key set" if endpoint.api_key else "local endpoint"
        add("System 2", f"{endpoint.ref} · {detail}")
    except ConfigError as exc:
        add("System 2", f"{generator} · {exc}", "error")
        alternatives = [
            name
            for name, spec in PROVIDERS.items()
            if spec.api_key_env and os.environ.get(spec.api_key_env, "").strip() and name != generator.partition("/")[0]
        ]
        if alternatives:
            add(
                "Other keys",
                f"Keys found for {', '.join(alternatives)}. Select one with -m provider/model or DREXCULES_SYSTEM2.",
                "info",
            )
    if shutil.which("bash"):
        add("Shell", "bash")
    else:
        add("Shell", "Install bash to run commands.", "error")
    if not shutil.which("rg"):
        add("Search", "Using the Python fallback. Install ripgrep for faster exact searches.", "info")
    try:
        git_executable()
    except FileNotFoundError:
        add("Changes", "Git is unavailable. Change tracking will use a folder snapshot where possible.", "info")
    from drexcules.abilities.search import walk_issue
    from drexcules.workspace.extract import missing, ocr_available

    needed = missing()
    ocr = ocr_available()
    scans = "pymupdf" not in needed and ocr
    if issue := walk_issue():
        add("Tree walk", issue if walk else "optional · drexcules[walk]", "error" if walk else "info")
    else:
        add("Tree walk", "enabled" if walk else "installed · opt in with --walk", "info")
    add("Documents", "optional · drexcules[workspace]" if needed else "installed", "info")
    add("Scanned PDFs", "installed" if scans else "optional · drexcules[workspace,ocr]", "info")
    extras = {"workspace": not needed, "ocr": ocr, "walk": not issue}
    if not all(extras.values()):
        # Prefer a requested tree walk, otherwise suggest the first missing feature.
        upgrade = "walk" if walk and issue else next(name for name, present in extras.items() if not present)
        extras[upgrade] = True
        if extras["ocr"]:
            extras["workspace"] = True
        options = ",".join(name for name, include in extras.items() if include)
        add(
            "Extras",
            "Run from the Drexcules checkout. Include all extras you want to keep. "
            f"Example · uv tool install --force '.[{options}]'",
            "info",
        )
    if not web_search:
        add("Web search", "off · opt in with --web-search", "info")
    elif os.getenv("TAVILY_API_KEY", "").strip():
        add("Web search", "enabled · sends the current request to Tavily when selected", "info")
    else:
        add("Web search", "Set TAVILY_API_KEY to use --web-search.", "error")
    return {
        "version": __version__,
        "offline": True,
        "ok": all(item["state"] != "error" for item in checks),
        "checks": checks,
    }


def _detail(label: str, text: str) -> str:
    """Wrap long setup hints without breaking URLs or variable names."""
    width = max(34, shutil.get_terminal_size().columns)
    # Give links the full line in a split terminal, even if the label takes half a row.
    indent = len(label) if width - len(label) >= len("https://console.nace.ai/dashboard") else 1
    return textwrap.fill(
        text.replace("API Keys", "API\u00a0Keys"),
        width=width,
        initial_indent=label,
        subsequent_indent=" " * indent,
        break_long_words=False,
        break_on_hyphens=False,
    ).replace("API\u00a0Keys", "API Keys")


def startup_help(error: ConfigError, cwd: Path, system1: str | None, model: str | None) -> str:
    """Show both model requirements on a failed interactive launch. Never initiate a session."""
    checks = inspect(cwd, system1, model, web_search=False)["checks"]
    issues = [c for c in checks if c["name"] in ("System 1", "System 2") and c["state"] == "error"]
    if not any(str(error) in issue["detail"] for issue in issues):
        return str(error)
    lines = ["Connect the models.", ""]
    lines.extend(_detail(f"  {issue['name']}   ", issue["detail"]) for issue in issues)
    lines.extend(_detail("  ", c["detail"]) for c in checks if c["name"] == "Other keys")
    lines.extend(["", "Try drexcules --demo offline."])
    return "\n".join(lines)


def report(
    cwd: Path, system1: str | None, model: str | None, web_search: bool, *, as_json: bool, walk: bool = False
) -> int:
    result = inspect(cwd, system1, model, web_search, walk=walk)
    if as_json:
        print(json.dumps(result))
    else:
        print(f"Drexcules {__version__}  ·  Offline setup check\n")
        for item in result["checks"]:
            mark = {"ok": "✓", "info": "·", "error": "!"}[item["state"]]
            prefix = f"  {mark}  {item['name']:<12} "
            # Preserve spaces in the project path so it can be copied literally.
            print(prefix + item["detail"] if item["name"] == "Project" else _detail(prefix, item["detail"]))
        print(
            "\nConfiguration looks ready."
            if result["ok"]
            else "\nResolve the items marked ! and run drexcules --doctor again."
        )
        print("No requests sent. Key validity and server availability were not tested.")
    return 0 if result["ok"] else 1
