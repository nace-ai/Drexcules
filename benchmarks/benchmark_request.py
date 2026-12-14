"""Make one agent request from a local copy of Verified or Terminal-Bench. Never load the grading data."""

import argparse
import json
import re
from pathlib import Path

from results import HERE, PANELS

VERIFIED = {task for name, panel in PANELS.items() if name.startswith("swe-") for task in panel["tasks"]}
TERMINAL = {task for name, panel in PANELS.items() if name.startswith("tb-") for task in panel["tasks"]}


def issue(source: Path, task: str) -> str:
    if source.suffix != ".parquet" or not source.is_file():
        raise ValueError("Supply the pinned Verified test split as a Parquet file")
    try:
        import duckdb
    except ImportError as exc:
        raise ValueError("Install DuckDB in the preparation environment") from exc

    with duckdb.connect() as con:
        rows = con.execute(
            "SELECT problem_statement FROM read_parquet(?) WHERE instance_id = ? LIMIT 2",
            [str(source.resolve()), task],
        ).fetchall()
    if len(rows) != 1 or not isinstance(rows[0][0], str) or not rows[0][0].strip():
        raise ValueError(f"Expected one nonempty problem statement for {task}")
    wrapper = (HERE / "verified-prompt.txt").read_text(encoding="utf-8").removesuffix("\n")
    return wrapper.replace("{issue}", rows[0][0].strip())


def instruction(source: Path, task: str) -> str:
    # Harbor omits the leading canary comments and blank lines. Preserve the rest, including the final newline.
    content = (source / task / "instruction.md").read_text(encoding="utf-8")
    lines = iter(content.splitlines(keepends=True))
    for line in lines:
        if not re.fullmatch(r"(?:<!--.*canary.*-->|#.*canary.*)", line.strip(), re.I):
            while not line.strip():
                line = next(lines, "")
                if not line:
                    raise ValueError(f"Missing instruction for {task}")
            return line + "".join(lines)
    raise ValueError(f"Missing instruction for {task}")


def request(source: Path, task: str) -> dict:
    if task in VERIFIED:
        text, timeout = issue(source, task), 1500
    elif task in TERMINAL:
        text, timeout = instruction(source, task), 3600
    else:
        raise ValueError(f"Task absent from the plan: {task}")
    return {"prompt": text, "timeout": timeout, "say": [], "single": True}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=sorted(VERIFIED | TERMINAL))
    parser.add_argument("source", type=Path, help="Verified test Parquet file or Terminal-Bench tasks directory")
    args = parser.parse_args()
    try:
        print(json.dumps(request(args.source, args.task)))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
