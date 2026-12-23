"""Score attempts into the README's two results, and compare them with the reference run.

    python bench/score.py                                  # the reference run alone: the README's figures
    python bench/score.py bench/work/results.csv           # a new run, beside the reference

Each row of a results file is one attempt, in the columns of bench/reference.csv. Cost is what both systems cost:
the generator's charge, plus Drex's input tokens at the console's rate (Drex bills no output).
"""

import argparse
import csv
import statistics
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
REFERENCE = HERE / "reference.csv"
TITLES = {"everyday": "Everyday coding", "verified": "SWE-bench Verified, 24 held-out issues"}
MODELS = {"sonnet": "Sonnet", "ds": "DeepSeek"}
SAME = {"callosum": "drexcules"}


def read(path: Path) -> list[dict]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def summary(rows: list[dict]) -> dict:
    answers = [float(r["answer_s"]) for r in rows if r["task"] == "status" and r["answer_s"]]
    return {
        "attempts": len(rows),
        "passed": sum(int(r["passed"]) for r in rows),
        "s1_requests": sum(int(r["s1_requests"]) for r in rows),
        "s2_requests": sum(int(r["s2_requests"]) for r in rows),
        "cost_usd": sum(float(r["cost_usd"]) for r in rows),
        "mean_cents": 100 * statistics.fmean(float(r["cost_usd"]) for r in rows),
        "mean_seconds": statistics.fmean(float(r["seconds"]) for r in rows),
        "progress_reply_s": statistics.median(answers) if answers else None,
    }


def grouped(rows: list[dict]) -> dict[tuple[str, str, str], dict]:
    groups = defaultdict(list)
    for r in rows:
        groups[r["panel"], r["model"], r["agent"]].append(r)
    return {key: summary(group) for key, group in sorted(groups.items())}


def line(s: dict) -> str:
    reply = f", progress reply {s['progress_reply_s']:.2f} s" if s["progress_reply_s"] is not None else ""
    return (
        f"{s['passed']}/{s['attempts']} passed, {s['s2_requests']} generator and {s['s1_requests']} Drex requests, "
        f"${s['cost_usd']:.4f} ({s['mean_cents']:.3f}¢ an attempt), {s['mean_seconds']:.1f} s an attempt{reply}"
    )


def report(rows: list[dict], label: str) -> None:
    scores = grouped(rows)
    print(f"## {label}")
    for panel, model in sorted({(p, m) for p, m, _ in scores}):
        print(f"\n{TITLES.get(panel, panel)} · {MODELS.get(model, model)}")
        agents = {a: s for (p, m, a), s in scores.items() if (p, m) == (panel, model)}
        for agent, s in agents.items():
            print(f"  {agent:10} {line(s)}")
        if {"drexcules", "pi"} <= agents.keys() and agents["pi"]["cost_usd"]:
            saved = 1 - agents["drexcules"]["cost_usd"] / agents["pi"]["cost_usd"]
            print(f"  Drexcules's total cost is {saved:.1%} lower than pi's")
    print()


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("results", nargs="*", type=Path, help="results files of a new run")
    args = p.parse_args()
    reference = read(REFERENCE)
    if args.results:
        run = [r for path in args.results for r in read(path)]
        report(run, "This run")
        # The reference, limited to what this run measured, for a like-for-like comparison.
        # The measured revision installs as callosum: the reference's Drexcules rows are its.
        measured = {(r["panel"], r["task"], r["model"], SAME.get(r["agent"], r["agent"])) for r in run}
        report([r for r in reference if (r["panel"], r["task"], r["model"], r["agent"]) in measured], "Reference run")
    else:
        report(reference, "Reference run")


if __name__ == "__main__":
    main()
