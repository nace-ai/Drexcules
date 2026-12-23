"""Run the Verified issues: each attempt checked out fresh, metered, run with the swe-exec bridge, collected, graded.

    uv run --with aiohttp==3.14.5 --with httpx==0.28.1 --with duckdb python bench/verified/run.py \
        --split test.parquet --sources ~/src --reps 1

`--sources` holds a full clone of each repository, named as the repository (django, pytest, sympy, ...). Grading
uses the official harness (`swebench==4.1.0`, through uvx) and Docker. Rows go to results.csv, in the columns of
bench/reference.csv, panel `verified`.
"""

import argparse
import csv
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
BENCH = HERE.parent
sys.path[:0] = [str(HERE), str(BENCH)]
import task as verified  # noqa: E402
from accounting import read  # noqa: E402

GRADE_S = 1800
COLUMNS = (BENCH / "reference.csv").read_text().splitlines()[0].split(",")


def image(task: str) -> str:
    return f"swebench/sweb.eval.x86_64.{task.replace('__', '_1776_')}:latest".lower()


def grade(task: str, split: Path, preds: Path, folder: Path) -> int:
    """The official evaluation, in a folder of its own: the agent never sees the split or the logs."""
    run_id = f"bench-{int(time.time() * 1000)}"
    (folder / "instance.json").write_text(json.dumps(verified.grader(task, split), default=str))
    subprocess.run(
        [
            "uvx",
            "--python",
            "3.13",
            "--from",
            "swebench==4.1.0",
            "python",
            "-m",
            "swebench.harness.run_evaluation",
            "--dataset_name",
            "instance.json",
            "--split",
            "test",
            "--instance_ids",
            task,
            "--predictions_path",
            str(preds),
            "--max_workers",
            "1",
            "--timeout",
            str(GRADE_S),
            "--cache_level",
            "instance",
            "--namespace",
            "swebench",
            "--run_id",
            run_id,
        ],
        cwd=folder,
        check=True,
        capture_output=True,
    )
    report = folder / "logs" / "run_evaluation" / run_id / "bench" / task / "report.json"
    if not report.is_file():  # an empty patch is never evaluated: it is a failure
        return 0
    return int(json.loads(report.read_text())[task]["resolved"])


def attempt(args, task: str, model: str, agent: str, rep: int, folder: Path) -> dict:
    repo, base = verified.bases()[task]
    folder.mkdir(parents=True)
    work = folder / "work"
    verified.checkout(task, args.sources / repo.split("/")[1], work)
    (folder / "request.json").write_text(json.dumps(verified.request(task, args.split)))
    subprocess.run(
        ["docker", "pull", "--platform", "linux/amd64", "-q", image(task)], check=True, stdout=subprocess.DEVNULL
    )

    meter = subprocess.Popen(
        [sys.executable, str(BENCH / "meter.py"), agent, model, str(folder / "meter")],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        if not (ready := meter.stdout.readline()).startswith("ready"):
            raise RuntimeError(f"The meter did not start: {ready}")
        env = {
            **os.environ,
            "PATH": f"{HERE}{os.pathsep}{os.environ['PATH']}",
            "SWE_EXEC_IMAGE": image(task),
            "SWE_EXEC_BASE": base,
            f"{agent.upper()}_ALLOW": "swe-exec",
        }
        worker = [
            sys.executable,
            str(BENCH / "worker.py"),
            agent,
            model,
            str(work),
            "--gateway",
            str(folder / "meter" / "worker.json"),
        ]
        if binary := args.binary.get(agent):
            worker += ["--binary", binary]
        with (folder / "request.json").open() as request, (folder / "events.jsonl").open("w") as events:
            done = subprocess.run(worker, stdin=request, stdout=events, stderr=subprocess.PIPE, text=True, env=env)
        if (elapsed := re.search(r"Worker elapsed ([0-9.]+)s", done.stderr)) is None:
            raise RuntimeError(f"The worker failed: {done.stderr[-2000:]}")
    finally:
        meter.send_signal(signal.SIGINT)
        tail = meter.communicate(timeout=60)[0]
    if meter.returncode:
        raise RuntimeError(f"The meter could not account for every request: {tail[-1000:]}")

    preds = folder / "preds.json"
    preds.write_text(json.dumps(verified.prediction(task, work)))
    with tempfile.TemporaryDirectory() as grading:
        passed = grade(task, args.split, preds, Path(grading))

    with (folder / "meter" / "requests.csv").open(newline="") as f:
        rows = [read(r) for r in csv.DictReader(f)]
    drex = [r for r in rows if r.route == "drex"]
    generator = [r for r in rows if r.route != "drex"]
    return {
        "panel": "verified",
        "task": task,
        "model": model,
        "agent": agent,
        "rep": rep,
        "passed": passed,
        "seconds": elapsed.group(1),
        "answer_s": "",
        "s1_requests": len(drex),
        "s1_input": sum(r.input for r in drex),
        "s2_requests": len(generator),
        "s2_input": sum(r.input for r in generator),
        "s2_output": sum(r.output for r in generator),
        "cost_usd": f"{sum(r.usd for r in rows):.9f}",
    }


def main() -> None:
    tasks = sorted(verified.bases())
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--split", type=Path, required=True, help="the pinned Verified test split, as Parquet")
    p.add_argument("--sources", type=Path, required=True, help="a folder of full clones, one per repository")
    p.add_argument("--tasks", nargs="+", default=tasks, choices=tasks)
    p.add_argument("--models", nargs="+", default=["sonnet"], choices=["sonnet", "ds"])
    p.add_argument("--agents", nargs="+", default=["drexcules", "pi"], choices=["drexcules", "callosum", "pi"])
    p.add_argument("--reps", type=int, default=1)
    p.add_argument("--binary", nargs="*", default=[], metavar="AGENT=PATH", help="an agent's executable")
    p.add_argument("--out", type=Path, default=BENCH / "work" / "verified")
    args = p.parse_args()
    args.binary = dict(b.split("=", 1) for b in args.binary)
    args.split, args.sources = args.split.resolve(), args.sources.resolve()
    if missing := [k for k in ("DREX_API_KEY", "OPENROUTER_API_KEY") if not os.environ.get(k)]:
        p.error("Missing: " + ", ".join(missing))
    results = args.out / "results.csv"
    args.out.mkdir(parents=True, exist_ok=True)
    done = set()
    if results.exists():
        with results.open(newline="") as f:
            done = {(r["task"], r["model"], r["agent"], int(r["rep"])) for r in csv.DictReader(f)}
    new = not results.exists()
    with results.open("a", newline="") as f:
        writer = csv.DictWriter(f, COLUMNS, lineterminator="\n")
        if new:
            writer.writeheader()
        for rep in range(1, args.reps + 1):
            for model in args.models:
                for task in args.tasks:
                    for agent in args.agents:
                        if (task, model, agent, rep) in done:
                            continue
                        folder = args.out / "attempts" / f"{model}-{agent}-{task}-{rep}-{int(time.time())}"
                        row = attempt(args, task, model, agent, rep, folder)
                        writer.writerow(row)
                        f.flush()
                        print(
                            f"{task:34} {agent:9} rep {rep}: {'resolved' if row['passed'] else 'FAIL'}, "
                            f"{float(row['seconds']):.1f} s, ${float(row['cost_usd']):.5f}",
                            flush=True,
                        )
    print(f"\nResults in {results}. Compare with: python bench/score.py {results}")


if __name__ == "__main__":
    main()
