"""What System 1 decided in an eval: per question, how often each action, how often it fell back, how fast.

    uv run python evals/analyze.py evals/results/<stamp>.jsonl
"""

from __future__ import annotations

import collections
import json
import statistics
import sys
from pathlib import Path


def main(results: Path) -> None:
    actions: dict[str, collections.Counter] = collections.defaultdict(collections.Counter)
    latency: dict[str, list[float]] = collections.defaultdict(list)
    kept = dropped = 0
    for events_path in sorted(results.parent.glob(f"{results.stem}-*-callosum-*.events.jsonl")):
        for line in events_path.read_text().splitlines():
            e = json.loads(line)
            if e.get("type") != "decision":
                continue
            actions[e["name"]][e["action"] + (" (fallback)" if e["fallback"] else "")] += 1
            if e["latency_ms"]:
                latency[e["name"]].append(e["latency_ms"])
        finished = [json.loads(x) for x in events_path.read_text().splitlines() if '"finished"' in x]
        if finished:
            moves = finished[-1].get("moves", {})
            kept += moves.get("act", 0)
            dropped += moves.get("speculation_cancelled", 0)
    print("| question | decisions | actions | median ms | p90 ms |\n|---|---|---|---|---|")
    for name, counts in actions.items():
        ms = sorted(latency[name])
        p90 = ms[int(0.9 * (len(ms) - 1))] if ms else 0
        spread = ", ".join(f"{k} {v}" for k, v in counts.most_common())
        print(f"| {name} | {sum(counts.values())} | {spread} | {statistics.median(ms) if ms else 0:.0f} | {p90:.0f} |")
    if kept + dropped:
        print(f"\nspeculative act generations: {kept} kept, {dropped} dropped ({kept / (kept + dropped):.0%} kept)")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
