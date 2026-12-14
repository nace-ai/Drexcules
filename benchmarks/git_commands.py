"""Git operations shared by the offline benchmark preparation and collection tools."""

import os
import subprocess
from pathlib import Path


def git(repo: Path, *args: str, raw: bool = False, **env: str) -> str:
    clean = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    clean.update(env, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    output = subprocess.check_output(
        ["git", "-C", repo, *args], env=clean, text=True, encoding="utf-8", errors="replace" if raw else "strict"
    )
    return output if raw else output.strip()
