"""Additional comparisons with the same task weights as in the previous README."""

from statistics import mean, median

from results import ARMS, PANELS, group

INTERACTIVE = {"steer", "status", "add_info", "hang"}


def subsets(data):
    """Use the same task IDs for each arm, including in slices selected by previous behavior."""
    for key in ("code", "locr", "loc2", "doc", "doc2", "edits", "bigh", "bighw", "reword"):
        rows = [t for t in data if t.panel == key]
        yield PANELS[key]["title"], rows
        if key == "code":
            yield "Without interruptions or hang", [t for t in rows if t.task not in INTERACTIVE]


def per_pass(rows, label):
    by_task = group(rows, "task")

    def subtotal(col):
        return sum(mean(getattr(t, col) for t in ts) for ts in by_task.values())

    return [
        label,
        f"{sum(t.passed for t in rows)}/{len(rows)}",
        f"{subtotal('usd'):.4f}",
        f"{subtotal('s1_usd'):.4f}",
        f"{subtotal('seconds'):.1f}",
        f"{subtotal('s1_requests'):.1f}",
        f"{subtotal('s2_requests'):.1f}",
    ]


def verified_rounds(data):
    """Reconstruct the two 48-attempt Verified sets by repetition number."""
    sizes = {"swe-24": 1, "swe-12": 2}
    for round_number in (1, 2):
        yield [t for t in data if t.panel in sizes and (t.rep - 1) // sizes[t.panel] + 1 == round_number]


def matched_by_route(data, title, panels, select, labels, reference="baseline"):
    """Select trial keys once for all arms, even when different agents used different routes."""
    for (model,), rows in group((r for r in data if r.panel in panels), "model").items():
        for label, predicate in select:
            keys = {(t.task, t.rep) for t in rows if t.arm == reference and predicate(t)}
            if not keys:
                continue
            for arm in ARMS:
                subset = [r for r in rows if r.arm == arm and (r.task, r.rep) in keys]
                if len(subset) != len(keys):
                    raise ValueError("Mismatched splits")
                yield [
                    title,
                    labels[model],
                    label,
                    labels[arm],
                    f"{sum(t.passed for t in subset)}/{len(subset)}",
                    f"{mean(t.usd for t in subset):.5f}",
                    f"{median(t.seconds for t in subset):.1f}",
                    f"{mean(t.s1_requests for t in subset):.1f}",
                    f"{mean(t.s2_requests for t in subset):.1f}",
                ]


def additional(data, table, labels, paired):
    yield "## One pass through each local panel"
    yield ""
    yield "For comparison with the previous README, take the mean over repetitions of each task, then sum those means. Seconds are cumulative agent wall time, with no concurrency discount. Only the pass column counts all repetitions."
    yield ""
    yield from table(
        ["Panel", "Model", "Harness", "Passed", "Total $", "S1 $", "Seconds", "S1 requests", "S2 requests"],
        (
            [name, labels[model], *per_pass(trials, labels[arm])]
            for name, rows in subsets(data)
            for (model, arm), trials in group(rows, "model", "arm").items()
        ),
    )
    yield "## Everyday coding without interruptions or a hang"
    yield ""
    yield "Paired differences on the other ten tasks use the same units and intervals as above."
    yield ""
    ordinary = [t for t in data if t.panel == "code" and t.task not in INTERACTIVE]
    yield from table(
        ["Model", "Compared with", "Success (pp)", "Δ passes/$", "Cost (%)", "Wall (%)"],
        (
            [labels[model], labels[arm], *paired(rows, arm)]
            for (model,), rows in group(ordinary, "model").items()
            for arm in ARMS[1:]
        ),
    )
    yield "## Two rounds on the original 36 Verified issues"
    yield ""
    yield "Each round uses one attempt on each of 24 issues and two on each of the other 12. These are splits by repetition number of runs on the same builds. The runner groups attempts by issue, so the rounds can overlap in time."
    yield ""
    rounds = list(verified_rounds(data))
    yield from table(
        ["Round", "Harness", "Passed", "Mean $", "Mean s", "S1 requests", "S2 requests"],
        (
            [
                i,
                labels[arm],
                f"{sum(t.passed for t in r)}/{len(r)}",
                f"{mean(t.usd for t in r):.5f}",
                f"{mean(t.seconds for t in r):.1f}",
                f"{mean(t.s1_requests for t in r):.1f}",
                f"{mean(t.s2_requests for t in r):.1f}",
            ]
            for i, rows in enumerate(rounds, 1)
            for (arm,), r in group(rows, "arm").items()
        ),
    )
    yield "## Differences within panels"
    yield ""
    yield "These use the paired changes and units above. The two rounds are separate views of the original Verified issues."
    yield ""
    subsets_by_name = [
        (PANELS[p]["title"], [t for t in data if t.panel == p])
        for p in ("locr", "loc2", "doc", "doc2", "swe-24", "swe-12", "tb-fast", "tb-ext")
    ]
    subsets_by_name.extend((f"Verified round {i}", rows) for i, rows in enumerate(rounds, 1))
    yield from table(
        ["Workload", "Model", "Compared with", "Success (pp)", "Δ passes/$", "Cost (%)", "Wall (%)"],
        (
            [title, labels[model], labels[arm], *paired(rows, arm)]
            for title, subset in subsets_by_name
            for (model,), rows in group(subset, "model").items()
            for arm in ARMS[1:]
        ),
    )
    yield "## Where the previous default walked the tree"
    yield ""
    yield "Each triplet is grouped by whether **the baseline** actually took the expensive search path on that attempt. The matching issue, model and repetition are then used for every arm. These are observational splits. Harder tasks can also prompt a walk."
    yield ""
    split = [("Walk", lambda t: t.walks > 0), ("No walk", lambda t: not t.walks)]
    yield from table(
        [
            "Workload",
            "Model",
            "Previous route",
            "Harness",
            "Passed",
            "Mean $",
            "Median s",
            "S1 requests",
            "S2 requests",
        ],
        (
            row
            for name, panels in [
                ("Location A", ("locr",)),
                ("Location B", ("loc2",)),
                ("Verified 36", ("swe-24", "swe-12")),
                ("Verified 13", ("swe-light",)),
                ("Verified 24", ("swe-extra",)),
            ]
            for row in matched_by_route(data, name, panels, split, labels)
        ),
    )
    yield "## Search confidence on the matched attempts"
    yield ""
    yield "Each group uses Callosum’s **first recorded keyword ranking** in the attempt. A missing ranking can mean that direct lookups already supplied enough information. The confidence split is observational. It does not measure the effect of imposing a search strategy."
    yield ""
    routes = [
        ("Confident", lambda t: t.first_confident),
        ("Uncertain", lambda t: not t.first_confident and t.uncertain),
        ("No rating", lambda t: not (t.confident or t.uncertain)),
    ]
    yield from table(
        ["Workload", "Model", "First ranking", "Harness", "Passed", "Mean $", "Median s", "S1 requests", "S2 requests"],
        (
            row
            for name, panels in [
                ("Location A", ("locr",)),
                ("Location B", ("loc2",)),
                ("Verified 36", ("swe-24", "swe-12")),
                ("Verified 13", ("swe-light",)),
                ("Verified 24", ("swe-extra",)),
            ]
            for row in matched_by_route(data, name, panels, routes, labels, reference="current")
        ),
    )
