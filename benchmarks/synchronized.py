"""Test sensitivity to the launch window on a separate matched set of local attempts."""

import argparse
import csv
from statistics import median

from report import LABEL, SUITES, avg, by_model, paired, score, table, total
from results import FOLLOWUP, HERE, PLAN, expected, group, latest, measured, read

PLAN_SYNC = PLAN["synchronized"]
ARMS = PLAN_SYNC["arms"]
PANELS = PLAN_SYNC["panels"]
WORKLOADS = {k: v for k, v in SUITES.items() if set(v) <= set(PANELS)}
COLUMNS = ["panel", "task", "model", *[f"{a}_us" for a in ARMS]]


def design():
    return [key for key in expected() if key[0] in PANELS and key[3] in ARMS and key[4] <= PLAN_SYNC["repetitions"]]


def load(trials, starts):
    """Each arm starts once per prompt and model. The first launch has offset zero."""
    keys = design()
    if len(keys) != len(trials) or set(keys) != {t.key for t in trials}:
        raise ValueError("Mismatched synchronized trials")
    if any(t.missing for t in trials):
        raise ValueError("Missing model usage")
    remaining = {key[:3] for key in keys}
    with starts.open(encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        if next(reader, None) != COLUMNS:
            raise ValueError("Unexpected launch format")
        spreads = []
        for panel, task, model, *elapsed in reader:
            key = (panel, task, model)
            offsets = list(map(int, elapsed))
            if key not in remaining or len(offsets) != len(ARMS) or min(offsets) != 0:
                raise ValueError(f"Invalid launch offsets for {key}")
            remaining.remove(key)
            spreads.append(max(offsets) / 1000)
    if remaining:
        raise ValueError(f"Missing launches for {min(remaining)}")
    return spreads


def summary(rows):
    for title, model, subset in by_model(rows, WORKLOADS):
        arms = group(subset, "arm")
        for arm in ARMS:
            cell = arms[(arm,)]
            yield [
                title,
                model,
                LABEL[arm],
                *score(cell),
                avg(cell, "fixed_usd", 5),
                f"{avg(cell, 's1_requests', 1)} / {avg(cell, 's2_requests', 1)}",
                f"{avg(cell, 's1_input', 0)} / {avg(cell, 's2_input', 0)}",
                f"{avg(cell, 's1_output', 0)} / {avg(cell, 's2_output', 0)}",
                avg(cell, "cache_read", 0),
                int(total(cell, "rate_limited")),
            ]


def render(primary, rows, spreads):
    rev = PLAN_SYNC["revision"]
    if rev != FOLLOWUP.get("revision"):
        raise ValueError("The timing check must use the same revision as the final local evaluation")
    yield "# Starting all three agents together"
    yield ""
    yield "Did the difference in start times between the primary runs change the comparisons?"
    yield f"We ran one extra attempt per agent in {len(spreads)} matched groups on the local tasks."
    yield "Each group used the same prompt, generator, effort and original checker. We rotated launch"
    yield "order and waited for the entire group to finish before starting another. Each process used"
    yield "a separate working copy, home, port and session. These attempts stay outside all primary scores."
    yield ""
    yield f"Callosum ran at [`{rev[:7]}`](https://github.com/nace-ai/callosum/commit/{rev}),"
    yield "the same revision as the [final local evaluation](followup.csv). The two controls used the"
    yield "same versions as in the original evaluation. We fixed all revisions before this check."
    yield f"The median spread from first to last launch was {median(spreads):.1f} ms. The maximum"
    yield f"was {max(spreads):.1f} ms. These are monotonic offsets just before starting each process."
    yield "Provider routing, cache state, shared resources and random sampling can still differ."
    yield "One repeat across agents gives little precision. This check covers no paper or coding benchmarks"
    yield "outside the listed local cases."
    yield ""
    yield "[Plan](plan.toml) · [Launch offsets](starts.csv) · [Individual attempts](synchronized.csv)"
    yield ""
    yield "## Cost, completion and usage"
    yield ""
    yield "Costs include failures and both systems. Pairs show System 1 / System 2. Costs, requests and"
    yield "tokens are means per attempt. Cached reads are included in System 2 input. The last column"
    yield "counts all HTTP 429 responses in the row. [Fixed prices](README.md#measurement) hold usage constant."
    yield ""
    yield from table(
        [
            "Workload",
            "Generator",
            "Agent",
            "Pass",
            "Pass/$",
            "$",
            "Mean s",
            "Median s",
            "Fixed $",
            "Requests",
            "Input",
            "Output",
            "Cached reads",
            "429s",
        ],
        summary(rows),
    )
    yield "## Same comparison, different launch window"
    yield ""
    yield "Differences use Callosum minus the indicated control. Positive pass differences mean more"
    yield "successes. Negative cost and time differences mean less spent and faster completion. We use"
    yield "the same [paired task bootstrap](README.md#measurement) as the main report. Primary rows have"
    yield "three attempts per prompt. Together rows have one. This comparison cannot isolate a time effect."
    yield ""
    yield from table(
        ["Workload", "Generator", "Control", "Launch", "Pass, pp", "Pass/$", "Cost, %", "Mean time, %"],
        (
            [title, model, LABEL[other], label, *paired(trials, other)]
            for title, model, subset in by_model(rows, WORKLOADS)
            for other in ARMS[1:]
            for label, trials in (
                ("Primary", [t for t in primary if t.panel in WORKLOADS[title] and t.model == subset[0].model]),
                ("Together", subset),
            )
        ),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    rows = read(HERE / "synchronized.csv", check_plan=False)
    spreads = load(rows, HERE / "starts.csv")
    text = "\n".join(render(latest(measured()), rows, spreads))
    target = HERE / "synchronized.md"
    if args.check:
        if text != target.read_text(encoding="utf-8"):
            raise SystemExit("Stale results. Run python benchmarks/synchronized.py")
    else:
        target.write_text(text, encoding="utf-8")
    print(f"{len(rows)} attempts, {len(spreads)} launch groups")


if __name__ == "__main__":
    main()
