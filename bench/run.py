"""Run the everyday tasks: each attempt prepared fresh, metered, run and graded, one row of results.csv each.

    uv run --with aiohttp==3.14.5 --with httpx==0.28.1 python bench/run.py --models sonnet --reps 3 \
        --django ~/src/django

DREX_API_KEY and OPENROUTER_API_KEY stay in this process and the meter's; the agent sees only the meter's one-time
token. Attempts run one at a time. This runner is not a sandbox: run it in a disposable machine or container
(bench/AGENTS.md).
"""

import argparse
import csv
import json
import os
import re
import signal
import socket
import subprocess
import sys
import time
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASKS = list(tomllib.loads((HERE / "tasks.toml").read_text())["cases"])
COLUMNS = (HERE / "reference.csv").read_text().splitlines()[0].split(",")
KEYS = ("DREX_API_KEY", "NACE_API_KEY", "OPENROUTER_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY")
GRADE_S = 180


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def stop_listeners(port: int) -> None:
    """A server the agent left running (the server task asks for one) would hold the port for the next attempt."""
    out = subprocess.run(["lsof", "-ti", f"tcp:{port}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout
    for pid in out.split():
        if int(pid) != os.getpid():
            os.kill(int(pid), signal.SIGTERM)


def answer_s(events: list[dict]) -> float | None:
    """How long the user waited for a reply to their follow-up: from it to the agent's next message."""
    users = [e for e in events if e.get("type") == "user"]
    if len(users) < 2:
        return None
    asked = users[1]["t"]
    reply = next((e["t"] for e in events if e.get("type") == "agent" and e["t"] > asked), None)
    return round(reply - asked, 3) if reply is not None else None


def attempt(args, task: str, model: str, agent: str, rep: int, folder: Path) -> dict:
    port = free_port() if task == "server" else None
    prepare = [sys.executable, str(HERE / "prepare.py"), task, str(folder / "task")]
    prepare += ["--port", str(port)] if port else []
    prepare += ["--source", str(args.django)] if args.django else []
    subprocess.run(prepare, check=True, stdout=subprocess.DEVNULL)
    work = folder / "task" / "work"

    meter = subprocess.Popen(
        [sys.executable, str(HERE / "meter.py"), agent, model, str(folder / "meter")],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        ready = meter.stdout.readline()
        if not ready.startswith("ready"):
            raise RuntimeError(f"The meter did not start: {ready}")
        worker = [sys.executable, str(HERE / "worker.py"), agent, model, str(work)]
        worker += ["--gateway", str(folder / "meter" / "worker.json")]
        if binary := args.binary.get(agent):
            worker += ["--binary", binary]
        with (folder / "task" / "request.json").open() as request, (folder / "events.jsonl").open("w") as events:
            done = subprocess.run(worker, stdin=request, stdout=events, stderr=subprocess.PIPE, text=True)
        elapsed = re.search(r"Worker elapsed ([0-9.]+)s", done.stderr)
        if elapsed is None:
            raise RuntimeError(f"The worker failed: {done.stderr[-2000:]}")
    finally:
        meter.send_signal(signal.SIGINT)
        tail = meter.communicate(timeout=60)[0]
        if port:
            stop_listeners(port)
    if meter.returncode:
        raise RuntimeError(f"The meter could not account for every request: {tail[-1000:]}")

    # The grader: the workspace as the agent left it, no model keys, a separate time limit.
    env = {k: v for k, v in os.environ.items() if k not in KEYS}
    env.update(CHECKS=str(HERE / "checks"), EVENTS=str(folder / "events.jsonl"), PORT=str(port or ""))
    try:
        graded = subprocess.run(
            ["sh", str(folder / "task" / "check.sh")], cwd=work, env=env, timeout=GRADE_S, capture_output=True
        )
        passed = int(graded.returncode == 0)
    except subprocess.TimeoutExpired:
        passed = 0
    if port:
        stop_listeners(port)

    with (folder / "meter" / "requests.csv").open(newline="") as f:
        requests = list(csv.DictReader(f))
    from accounting import read  # bench/ is on the path: this script's own folder

    rows = [read(r) for r in requests]
    drex = [r for r in rows if r.route == "drex"]
    generator = [r for r in rows if r.route != "drex"]
    events = [json.loads(line) for line in (folder / "events.jsonl").read_text().splitlines() if line.startswith("{")]
    waited = answer_s(events)
    return {
        "panel": "everyday",
        "task": task,
        "model": model,
        "agent": agent,
        "rep": rep,
        "passed": passed,
        "seconds": elapsed.group(1),
        "answer_s": "" if waited is None else waited,
        "s1_requests": len(drex),
        "s1_input": sum(r.input for r in drex),
        "s2_requests": len(generator),
        "s2_input": sum(r.input for r in generator),
        "s2_output": sum(r.output for r in generator),
        "cost_usd": f"{sum(r.usd for r in rows):.9f}",
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--tasks", nargs="+", default=TASKS, choices=TASKS)
    p.add_argument("--models", nargs="+", default=["sonnet"], choices=["sonnet", "ds"])
    p.add_argument("--agents", nargs="+", default=["drexcules", "pi"], choices=["drexcules", "callosum", "pi"])
    p.add_argument("--reps", type=int, default=3)
    p.add_argument("--django", type=Path, help="a Django clone, for qa_router and qa_csrf")
    p.add_argument("--binary", nargs="*", default=[], metavar="AGENT=PATH", help="an agent's executable")
    p.add_argument("--out", type=Path, default=HERE / "work")
    args = p.parse_args()
    args.binary = dict(b.split("=", 1) for b in args.binary)
    if {"qa_router", "qa_csrf"} & set(args.tasks) and not args.django:
        p.error("qa_router and qa_csrf need --django, a Django clone")
    sys.path.insert(0, str(HERE))
    results = args.out / "results.csv"
    args.out.mkdir(parents=True, exist_ok=True)
    done = set()
    if results.exists():  # a run picks up where it stopped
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
                            f"{task:11} {model:6} {agent:9} rep {rep}: {'pass' if row['passed'] else 'FAIL'}, "
                            f"{float(row['seconds']):.1f} s, ${float(row['cost_usd']):.5f}",
                            flush=True,
                        )
    print(f"\nResults in {results}. Compare with: python bench/score.py {results}")


if __name__ == "__main__":
    main()
