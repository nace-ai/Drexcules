"""Render the release comparisons in the project README from the full matched trial data."""

import argparse

from report import LABEL, SUITES, avg, interactions, score, table
from results import HERE, comparable, group, latest, measured

START = "<!-- scores:start -->"
END = "<!-- scores:end -->"
COMPARATORS = ("current", "baseline", "pi")
MODELS = (("sonnet", "Claude Sonnet 5.5 · medium"), ("ds", "DeepSeek V4.1 Flash · high"))


def outcome(rows):
    passed, efficiency, cost, seconds, _ = score(rows)
    return f"**{passed}** · {efficiency}/USD<br>{cost} USD · {seconds} s"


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


def workloads():
    for name, panels in SUITES.items():
        if panels[0] == "tb-fast":
            yield "Terminal-Bench 4.1, partial (`e5003e8`)", panels
        else:
            yield name, panels
        if panels == ("swe-24", "swe-12"):
            yield "↳ 24 issues × 2", ("swe-24",)
            yield "↳ 12 issues × 4", ("swe-12",)


def render(data):
    yield "Each cell shows **passes/attempts** and passes per dollar, then mean model cost and wall time per attempt. Failures and timeouts count. Repetitions of an issue share the same tests. Compare agents within a row."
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
        yield from table(["Workload", *(LABEL[a] for a in COMPARATORS)], summary)
    yield "### While the agent is working"
    yield ""
    yield "These four everyday coding tasks include follow-up messages or a stuck process. Each cell gives median seconds among successful attempts with a timing, then the pass count."
    yield ""
    yield "Progress measures time from the message to the next reply. Changing tasks measures time from the correction until the agent stops the command or starts its next generation. The last two scenarios measure the full task."
    yield ""
    yield from table(["Scenario", "Generator", *(LABEL[a] for a in COMPARATORS)], response_times(data))
    yield "### Requests and tokens"
    yield ""
    yield "The [full comparison](benchmarks/measurements.md) includes total spend, tokens, cache usage, requests to each model, paired intervals and response times for mid-task messages. The [version comparison](benchmarks/measurements.md#what-changed-since-the-frozen-run) keeps every attempt before and after iteration. The [request audit](benchmarks/routing.md) checks those counts against individual API calls. The [ablations](benchmarks/ablations.md) isolate search, stopping and context settings. The [Verified diagnostics](benchmarks/verified.md) separate failures by test outcome and file coverage."
    yield ""
    yield "<details>"
    yield "<summary>Mean requests and tokens per attempt, including failures</summary>"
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
                        LABEL[arm],
                        avg(trials, "s1_requests", 1),
                        avg(trials, "s2_requests", 1),
                        *(avg(trials, col, 0) for col in ("s1_input", "s1_output", "s2_input", "s2_output")),
                    ]
                )
    yield from table(
        ["Workload", "Generator", "Agent", "S1 calls", "S2 calls", "S1 in", "S1 out", "S2 in", "S2 out"], lines
    )
    yield "</details>"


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
    rendered = update(doc, comparable(latest(measured())))
    if args.check:
        if doc != rendered:
            raise SystemExit("Stale README. Run python benchmarks/readme.py")
    else:
        path.write_text(rendered, encoding="utf8")


if __name__ == "__main__":
    main()
