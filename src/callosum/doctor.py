"""Offline startup diagnostics. Do not list endpoints, keys or session contents."""

from __future__ import annotations

import json
import os
import shutil
import textwrap
from pathlib import Path

from callosum import __version__
from callosum.llm.registry import PROVIDERS, ConfigError, resolve_endpoint
from callosum.system1.client import DEFAULT_MODEL as DEFAULT_DECISION
from callosum.system1.client import from_env
from callosum.system2 import DEFAULT_MODEL as DEFAULT_GENERATOR


def inspect(cwd: Path, system1: str | None, model: str | None, web_search: bool, *, walk: bool = False) -> dict:
    checks = []

    def add(name: str, detail: str, state: str = "ok") -> None:
        checks.append({"name": name, "state": state, "detail": detail})

    if cwd.is_dir() and os.access(cwd, os.R_OK | os.X_OK):
        add("Project", str(cwd.resolve()))
    else:
        add("Project", f"Cannot open {cwd}. Use --cwd with an existing directory.", "error")
    decision = system1 or os.getenv("CALLOSUM_SYSTEM1") or DEFAULT_DECISION
    generator = model or os.getenv("CALLOSUM_SYSTEM2") or DEFAULT_GENERATOR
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
                f"Keys found for {', '.join(alternatives)}. Select one with -m provider/model or CALLOSUM_SYSTEM2.",
                "info",
            )
    if shutil.which("bash"):
        add("Shell", "bash")
    else:
        add("Shell", "Install bash to run commands.", "error")
    if not shutil.which("rg"):
        add("Search", "Using the Python fallback. Install ripgrep for faster exact searches.", "info")
    if not shutil.which("git"):
        add("Changes", "Git is unavailable. Change tracking will use a folder snapshot where possible.", "info")
    from callosum.abilities.search import walk_issue
    from callosum.workspace.extract import missing, ocr_available

    if issue := walk_issue():
        add("Tree walk", issue if walk else "optional · install callosum[walk]", "error" if walk else "info")
    else:
        add("Tree walk", "enabled" if walk else "installed · opt in with --walk", "info")
    add("Documents", "optional · install callosum[workspace]" if missing() else "installed", "info")
    add("Scanned PDFs", "installed" if ocr_available() else "optional · install callosum[workspace,ocr]", "info")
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
    return textwrap.fill(
        text.replace("API Keys", "API\u00a0Keys"),
        width=max(40, shutil.get_terminal_size().columns),
        initial_indent=label,
        subsequent_indent=" " * len(label),
        break_long_words=False,
        break_on_hyphens=False,
    ).replace("API\u00a0Keys", "API Keys")


def startup_help(error: ConfigError, cwd: Path, system1: str | None, model: str | None) -> str:
    """Show both model requirements on a failed interactive launch. Never initiate a session."""
    checks = inspect(cwd, system1, model, web_search=False)["checks"]
    issues = [c for c in checks if c["name"] in ("System 1", "System 2") and c["state"] == "error"]
    if not any(str(error) in issue["detail"] for issue in issues):
        return str(error)
    lines = ["Connect the models to start a live session.", ""]
    lines.extend(_detail(f"  {issue['name']}   ", issue["detail"]) for issue in issues)
    lines.extend(_detail("  ", c["detail"]) for c in checks if c["name"] == "Other keys")
    lines.extend(["", "Try callosum --demo for an offline repair without credentials."])
    return "\n".join(lines)


def report(
    cwd: Path, system1: str | None, model: str | None, web_search: bool, *, as_json: bool, walk: bool = False
) -> int:
    result = inspect(cwd, system1, model, web_search, walk=walk)
    if as_json:
        print(json.dumps(result))
    else:
        print(f"Callosum {__version__}  ·  Offline setup check\n")
        for item in result["checks"]:
            mark = {"ok": "✓", "info": "·", "error": "!"}[item["state"]]
            prefix = f"  {mark}  {item['name']:<12} "
            # Preserve spaces in the project path so it can be copied literally.
            print(prefix + item["detail"] if item["name"] == "Project" else _detail(prefix, item["detail"]))
        print(
            "\nConfiguration looks ready."
            if result["ok"]
            else "\nResolve the items marked ! and run callosum --doctor again."
        )
        print("No requests sent. Key validity and server availability were not tested.")
    return 0 if result["ok"] else 1
