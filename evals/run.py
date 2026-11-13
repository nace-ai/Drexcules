"""Callosum against the classic loop on the same tasks, the same System 2 and the same tools.

    uv run python evals/run.py                       # every task, both modes, 2 repeats
    uv run python evals/run.py -t hang -t steer -n 3 -m anthropic/claude-sonnet-5-5

Each run copies a task's repo to a fresh folder, runs `callosum -p ... --json` there (with the task's scripted user
messages, if any), then runs the task's check in that folder. Results go to evals/results/<stamp>.jsonl and a summary
table is printed. Modes: `callosum` (System 1 at threshold 0.5) and `classic` (no System 1: the model's own loop, with
a standard coding-agent prompt and a 120 s command timeout).
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import json
import os
import shutil
import statistics
import sys
import tempfile
import time
import tomllib
from pathlib import Path

ROOT = Path(__file__).parent
MODES = {"callosum": ["--threshold", "0.5"], "classic": ["--classic"]}


def load(name: str) -> dict:
    task = tomllib.loads((ROOT / "tasks" / name / "task.toml").read_text())
    task["name"] = name
    return task


def metrics(events: list[dict], task: dict) -> dict:
    fin = next((e for e in reversed(events) if e.get("type") == "finished"), {})
    users = [e for e in events if e.get("type") == "user"]
    out = {
        k: fin.get(k)
        for k in (
            "elapsed",
            "steps",
            "s2_calls",
            "s2_input_tokens",
            "s2_output_tokens",
            "s2_cache_read_tokens",
            "s2_cost_usd",
            "s1_asks",
            "s1_ms",
            "moves",
            "stopped",
        )
    }
    if events:
        out["wall"] = events[-1]["t"]
    agent = [e for e in events if e.get("type") == "agent"]
    out["first_word"] = agent[0]["t"] if agent else None
    out["final"] = agent[-1]["text"][:1500] if agent else ""
    out["killed"] = sum(1 for e in events if e.get("type") == "tool_done" and e.get("status") == "killed")
    out["detached"] = sum(1 for e in events if e.get("type") == "tool_detached")
    out["decisions"] = [(e["name"], e["action"], e["fallback"]) for e in events if e.get("type") == "decision"]
    if task.get("say") and len(users) > 1:
        said = users[1]["t"]
        after = [e for e in agent if e["t"] > said]
        out["answer_latency"] = round(after[0]["t"] - said, 2) if after else None
        # when the work changed course: a command stopped, or System 2's next step began, after the message
        moved = [
            e
            for e in events
            if e["t"] > said
            and (e.get("type") == "s2_start" or (e.get("type") == "tool_done" and e.get("status") == "killed"))
        ]
        out["react_latency"] = round(moved[0]["t"] - said, 2) if moved else None
    return out


LOCKS: dict[str, asyncio.Lock] = {}


async def one(task: dict, mode: str, rep: int, model: str, port: int, out: Path, sem: asyncio.Semaphore) -> dict:
    # runs of one task never overlap: System 2 may `pkill bench.sh` and hit another run's process
    async with LOCKS.setdefault(task["name"], asyncio.Lock()), sem:
        work = Path(tempfile.mkdtemp(prefix="callosum-eval-"))
        shutil.copytree(ROOT / "tasks" / task["name"] / "repo", work, dirs_exist_ok=True)
        events_path = out.parent / f"{out.stem}-{task['name']}-{mode}-{rep}.events.jsonl"
        cmd = [
            "uv",
            "run",
            "--project",
            str(ROOT.parent),
            "callosum",
            "--json",
            "--cwd",
            str(work),
            "-m",
            model,
            *MODES[mode],
            "-p",
            task["prompt"].format(port=port),
        ]
        for seconds, text in task.get("say", []):
            cmd += ["--say", f"{seconds}:{text}"]
        started = time.monotonic()
        with events_path.open("w") as sink:
            proc = await asyncio.create_subprocess_exec(*cmd, stdout=sink, stderr=asyncio.subprocess.PIPE)
            try:
                _, err = await asyncio.wait_for(proc.communicate(), task.get("timeout", 600))
            except TimeoutError:
                proc.kill()
                err = b"eval timeout"
        events = [json.loads(line) for line in events_path.read_text().splitlines() if line.startswith("{")]
        env = {**os.environ, "EVENTS": str(events_path), "TASK": str(ROOT / "tasks" / task["name"]), "PORT": str(port)}
        check = await asyncio.create_subprocess_shell(
            task["check"], cwd=work, env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
        )
        check_out, _ = await check.communicate()
        result = {
            "task": task["name"],
            "mode": mode,
            "rep": rep,
            "model": model,
            "pass": check.returncode == 0,
            "check_output": check_out.decode(errors="replace")[-800:],
            "harness_seconds": time.monotonic() - started,
            "stderr": err.decode(errors="replace")[-800:] if proc.returncode else "",
            **metrics(events, task),
        }
        with out.open("a") as f:
            f.write(json.dumps(result) + "\n")
        mark = "PASS" if result["pass"] else "FAIL"
        print(
            f"{mark} {task['name']:<9} {mode:<8} #{rep} {result.get('wall') or 0:6.1f}s "
            f"S2 {result.get('s2_calls')} calls ${result.get('s2_cost_usd') or 0:.4f}  S1 {result.get('s1_asks')} asks"
            + "".join(
                f"  {k} {result[k + '_latency']:.1f}s" for k in ("answer", "react") if result.get(k + "_latency")
            ),
            flush=True,
        )
        shutil.rmtree(work, ignore_errors=True)
        kill = await asyncio.create_subprocess_shell(f"lsof -ti :{port} | xargs kill 2>/dev/null")  # servers left up
        await kill.wait()
        return result


def table(results: list[dict]) -> str:
    def med(xs):
        xs = [x for x in xs if x is not None]
        return statistics.median(xs) if xs else None

    def f(x, fmt):
        return "–" if x is None else format(x, fmt)

    def m(rs, key, fmt):
        return f(med(r.get(key) for r in rs), fmt)

    rows = [
        "| task | mode | pass | wall s (median) | S2 calls | S2 $ | S2 out tok | S1 asks | answer s | react s |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]
    tasks = sorted({r["task"] for r in results}, key=lambda t: [r["task"] for r in results].index(t))
    for t in tasks:
        for mode in MODES:
            rs = [r for r in results if r["task"] == t and r["mode"] == mode]
            if not rs:
                continue
            rows.append(
                f"| {t} | {mode} | {sum(r['pass'] for r in rs)}/{len(rs)} | {m(rs, 'wall', '.1f')} | "
                f"{m(rs, 's2_calls', '.1f')} | {m(rs, 's2_cost_usd', '.4f')} | {m(rs, 's2_output_tokens', '.0f')} | "
                f"{m(rs, 's1_asks', '.0f')} | {m(rs, 'answer_latency', '.1f')} | {m(rs, 'react_latency', '.1f')} |"
            )
    for mode in MODES:
        rs = [r for r in results if r["mode"] == mode]
        if rs:
            rows.append(
                f"| **all** | {mode} | {sum(r['pass'] for r in rs)}/{len(rs)} | "
                f"{sum(r.get('wall') or 0 for r in rs):.0f} total | {sum(r.get('s2_calls') or 0 for r in rs)} | "
                f"{sum(r.get('s2_cost_usd') or 0 for r in rs):.4f} | "
                f"{sum(r.get('s2_output_tokens') or 0 for r in rs)} | {sum(r.get('s1_asks') or 0 for r in rs)} | | |"
            )
    return "\n".join(rows)


async def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("-t", "--task", action="append", help="task name (repeatable; default all)")
    p.add_argument("-n", "--repeats", type=int, default=2)
    p.add_argument("-m", "--model", default="anthropic/claude-haiku-5-5")
    p.add_argument("--mode", action="append", choices=list(MODES))
    p.add_argument("-j", "--jobs", type=int, default=8)
    p.add_argument("--summarize", type=Path, help="print the table for an existing results file")
    args = p.parse_args()
    if args.summarize:
        print(table([json.loads(line) for line in args.summarize.read_text().splitlines()]))
        return
    names = args.task or sorted(d.name for d in (ROOT / "tasks").iterdir() if (d / "task.toml").exists())
    tasks = [load(n) for n in names]
    out = ROOT / "results" / f"{datetime.datetime.now():%Y%m%d-%H%M%S}.jsonl"
    out.parent.mkdir(exist_ok=True)
    sem = asyncio.Semaphore(args.jobs)
    runs, port = [], 18700
    for rep in range(args.repeats):
        for task in tasks:
            for mode in args.mode or list(MODES):
                port += 1
                runs.append(one(task, mode, rep, args.model, port, out, sem))
    results = await asyncio.gather(*runs)
    print(f"\n{out}\n")
    print(table(results))


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
