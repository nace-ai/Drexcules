"""Recompute the benchmark reports from the bundled ledgers. Offline, read-only by default."""

import argparse
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPORTS = (
    "accounting",
    "verified",
    "terminal",
    "context_report",
    "source_report",
    "pilots",
    "constraints",
    "citations",
    "experiments",
    "synchronized",
    "report",
    "comparison",
    "readme",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true", help="Update generated Markdown, including tables in README.md")
    options = parser.parse_args()
    print("Checking code search, indexes and guard decisions", flush=True)
    subprocess.run([sys.executable, "-B", HERE / "test_measurements.py"], cwd=HERE.parent, check=True)
    for name in REPORTS:
        script = HERE / f"{name}.py"
        args = [] if options.write else ["--check"]
        print(f"Running {script.name} {' '.join(args)}".rstrip(), flush=True)
        result = subprocess.run([sys.executable, "-B", script, *args], cwd=HERE.parent)
        if result.returncode:
            raise SystemExit(f"Failed at {script.name} (exit {result.returncode})")
    verb = "Updated" if options.write else "Verified"
    print(f"{verb} {len(REPORTS)} reports from local data.")


if __name__ == "__main__":
    main()
