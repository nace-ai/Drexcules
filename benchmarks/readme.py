"""Compare the latest Callosum defaults and pi in the project README."""

import argparse

from report import LABEL, LEDGER_LABEL, SUITES, avg, interactions, ratio, table, total
from results import COMPARATORS, FOLLOWUP, HERE, group, headline, measured

START = "<!-- scores:start -->"
END = "<!-- scores:end -->"
MODELS = (("sonnet", "Claude Sonnet 5.5 · medium"), ("ds", "DeepSeek V4.1 Flash · high"))


def outcome(rows):
    passed = sum(r.passed for r in rows)
    cost = total(rows, "usd")
    efficiency = ratio(passed, cost, 0 if passed >= 100 * cost else 2) + "/&#36;" if cost else "—"
    cents = f"{100 * cost / len(rows):.3f}".rstrip("0").rstrip(".")
    if cost and cents == "0":
        cents = "&lt;0.001"
    return f"**{passed}/{len(rows)}**&ensp;{efficiency}<br>{cents}¢&ensp;{avg(rows, 'seconds', 1)}s"


def response_times(data):
    scenarios = {
        "status": "Ask for progress during a test",
        "steer": "Stop a job and change tasks",
        "hang": "Fix a hanging test",
        "add_info": "Finish with an added requirement",
    }
    cells = {}
    for task, model, name, passed, timed, duration in interactions(data):
        if name not in {LABEL[a] for a in COMPARATORS}:
            continue
        time = f"{duration} s" if timed else "—"
        cells.setdefault((task, model), {})[name] = f"{time} ({passed})"
    for task, scenario in scenarios.items():
        for model in ("ds", "sonnet"):
            if entries := cells.get((task, LABEL[model])):
                yield [scenario, LABEL[model], *(entries[LABEL[a]] for a in COMPARATORS)]


# Keep the two comparison tables legible on narrow displays.
SHORT_TITLES = {
    "Reworded prompts": "Prompt variants",
    "Document edits": "Doc edits",
    "Papers, preindexed": "Papers, warm",
    "Verified, additional 24": "Verified, 24 new",
}


def workloads():
    for name, panels in SUITES.items():
        if any(panel in FOLLOWUP["exclude"] for panel in panels):
            continue
        yield SHORT_TITLES.get(name, name), panels
        if panels == ("swe-24", "swe-12"):
            yield "↳ 24 issues × 2", ("swe-24",)
            yield "↳ 12 issues × 4", ("swe-12",)


def render(data):
    data = headline(data)
    yield "Each cell shows **passes/attempts** and passes per dollar, then mean cost in US cents and wall time per attempt. Failures and timeouts count. “Warm” starts with the paper index already built. Repetitions of an issue share the same tests. Compare agents within a row."
    yield ""
    for model, title in MODELS:
        yield "### " + title
        yield ""
        summary = []
        for name, panels in workloads():
            subset = [t for t in data if t.model == model and t.panel in panels]
            if not subset:
                continue
            agents = group(subset, "arm")
            summary.append([name, *(outcome(agents[arm,]) for arm in COMPARATORS)])
        yield from table(["Task set", *(LEDGER_LABEL[a] for a in COMPARATORS)], summary)
    yield "<details>"
    yield "<summary>How quickly did the agent respond during a task?</summary>"
    yield ""
    yield "These four everyday coding tasks include follow-up messages or a stuck process. Each cell gives median seconds among successful attempts with a timing, then the pass count."
    yield ""
    yield "Progress measures time from the message to the next reply. Changing tasks measures time from the correction until the agent stops the command or starts its next generation. The last two scenarios measure the full task."
    yield ""
    yield from table(["Scenario", "Generator", *(LEDGER_LABEL[a] for a in COMPARATORS)], response_times(data))
    yield "</details>"
    yield ""
    yield "<details>"
    yield "<summary>Model requests and tokens per attempt</summary>"
    yield ""
    yield "Means include failed attempts and retries. S1 counts decision model requests and S2 counts generator requests. pi uses the generator alone. Input includes cache reads and writes."
    yield ""
    lines = []
    for name, panels in workloads():
        for model, _ in MODELS:
            rows = [r for r in data if r.panel in panels and r.model == model]
            if not rows:
                continue
            arms = group(rows, "arm")
            for arm in COMPARATORS:
                trials = arms[arm,]
                lines.append(
                    [
                        name,
                        LABEL[model],
                        LEDGER_LABEL[arm],
                        avg(trials, "s1_requests", 1),
                        avg(trials, "s2_requests", 1),
                        *(avg(trials, col, 0) for col in ("s1_input", "s1_output", "s2_input", "s2_output")),
                    ]
                )
    yield from table(
        ["Workload", "Generator", "Agent", "S1 calls", "S2 calls", "S1 in", "S1 out", "S2 in", "S2 out"], lines
    )
    yield "</details>"
    yield ""
    yield "[Individual tasks, paired intervals and totals](benchmarks/comparison.md) · [Offline viewer](benchmarks/README.md#explore-individual-tasks) · [Request accounting](benchmarks/routing.md) · [Verified diagnostics](benchmarks/verified.md)"


def update(doc, rows):
    if doc.count(START) != 1 or doc.count(END) != 1 or doc.index(START) >= doc.index(END):
        raise ValueError("Missing or ambiguous score section")
    before = doc.partition(START)[0]
    after = doc.partition(END)[2]
    return f"{before}{START}\n\n" + "\n".join(render(rows)) + f"\n\n{END}{after}"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    args = p.parse_args()
    path = HERE.parent / "README.md"
    doc = path.read_text(encoding="utf8")
    rendered = update(doc, measured())
    if args.check:
        if doc != rendered:
            raise SystemExit("Stale README. Run python benchmarks/readme.py")
    else:
        path.write_text(rendered, encoding="utf8")


if __name__ == "__main__":
    main()
