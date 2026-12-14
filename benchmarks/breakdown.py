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
    yield "Each matched set is grouped by whether **the baseline** actually took the expensive search path on that attempt. The matching issue, model and repetition are then used for every arm. These are observational splits. Harder tasks can also prompt a walk."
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
    yield "## When the generator chooses a different tool"
    yield ""
    yield "An edit cue asks for an edit or a write. A tool batch with a different action and neither of those tools counts as off cue. A pure lookup can supply missing evidence and keeps the cue. The denominator includes all edit cues, including replies with no tool."
    yield ""
    yield from table(
        ["Workload", "Model", "Harness", "Off cue on edits", "Off cue on any step", "Held lookups", "Other holds"],
        (
            [
                title,
                labels[model],
                labels[arm],
                f"{sum(t.off_edit for t in r)}/{sum(t.edit_cues for t in r)}",
                sum(t.off_cue for t in r),
                sum(t.held_lookups for t in r),
                sum(t.held_actions for t in r),
            ]
            for title, panels in [
                ("Coding", ("code",)),
                ("Location", ("locr", "loc2")),
                ("Verified 36", ("swe-24", "swe-12")),
                ("Verified 13", ("swe-light",)),
                ("Verified 24", ("swe-extra",)),
                ("Terminal-Bench", ("tb-fast", "tb-ext")),
            ]
            for (model, arm), r in group(
                [t for t in data if t.panel in panels and t.arm != "pi"], "model", "arm"
            ).items()
        ),
    )
    yield "## Package paths in pi’s tool calls"
    yield ""
    yield "An explicit path under `node_modules/@earendil-works/pi-*` in a tool argument is evidence that pi referred to its own installation. This count misses indirect references. It cannot tell whether the file was opened successfully. The three follow-ups rephrase `loc2_q05`, `loc2_q01` and `qa_watch`, in that order."
    yield ""
    yield from table(
        ["Wording", "Model", "Passed", "Package reference", "Misses with that reference"],
        (
            [
                title,
                labels[model],
                f"{sum(t.passed for t in r)}/{len(r)}",
                sum(t.pi_package for t in r),
                sum(t.pi_package and not t.passed for t in r),
            ]
            for title, test in [
                ("Location A", lambda t: t.panel == "locr"),
                ("Original three", lambda t: t.task in ("loc2_q05", "loc2_q01", "qa_watch")),
                ("Rephrased three", lambda t: t.panel == "reword"),
            ]
            for (model,), r in group([t for t in data if t.arm == "pi" and test(t)], "model").items()
        ),
    )
    yield "## Network-related commands on offline Verified"
    yield ""
    yield "Count attempts containing a generated shell or Python command mentioning common fetch tools, package installs or HTTP client calls. The final column requires a connection error in an associated result. The [patterns](signals.py) can miss indirect attempts and count local commands, examples or blocked calls. They do not establish intent or successful access. The sandbox restricted all agents to the model and test relays."
    yield ""
    yield from table(
        ["Panel", "Model", "Harness", "Attempts", "With marker", "Matching commands", "With connection error"],
        (
            [
                PANELS[panel]["title"],
                labels[model],
                labels[arm],
                len(r),
                sum(bool(t.fetch_markers) for t in r),
                sum(t.fetch_markers for t in r),
                sum(bool(t.connect_errors) for t in r),
            ]
            for (panel, model, arm), r in group(
                [t for t in data if t.panel.startswith("swe-")], "panel", "model", "arm"
            ).items()
        ),
    )
    yield "## Live context compaction on Terminal-Bench"
    yield ""
    yield "Each row sums changes across attempts. Before is the last input plus its generated output. After is the next recorded input, including any new tool results. The two token columns use only events with a subsequent measured prompt. Removing reasoning from replay affects older steps. Previous charges stand. Prompt cache writes and reads overlap ordinary work, so these numbers alone cannot establish a dollar saving."
    yield ""
    yield from table(
        [
            "Model",
            "Harness",
            "Runs affected",
            "Events",
            "Tool chars removed",
            "Reasoning steps removed",
            "Matched events",
            "Before",
            "After",
            "After cached",
            "After written",
        ],
        (
            [
                labels[model],
                labels[arm],
                f"{sum(t.compactions > 0 for t in r)}/{len(r)}",
                *(
                    sum(getattr(t, name) for t in r)
                    for name in (
                        "compactions",
                        "removed_chars",
                        "removed_steps",
                        "next_prompts",
                        "before_input",
                        "after_input",
                        "after_cached",
                        "after_written",
                    )
                ),
            ]
            for (model, arm), r in group(
                [t for t in data if t.panel.startswith("tb-") and t.arm != "pi"], "model", "arm"
            ).items()
        ),
    )
    yield from terminal_checks(data, table, labels)


# Reconstruct the earlier README's five Sonnet and two DeepSeek cases from the original
# task-level costs. Both sets are fixed independently of the new attempt outcomes.
LONG = {"music-harmony", "interleaved-vigenere"}
EXPENSIVE = {"ds": LONG, "sonnet": LONG | {"cad-model", "intrastat-meldung", "mp-checkpoint-consolidation"}}


def terminal_slices(data, labels):
    for model, tasks in EXPENSIVE.items():
        trials = [t for t in data if t.model == model and t.panel.startswith("tb-")]
        for selected, name in [(True, "Earlier outliers"), (False, "Remaining tasks")]:
            for arm in ARMS:
                rows = [t for t in trials if (t.task in tasks) == selected and t.arm == arm]
                if not rows:
                    continue
                fractions = [t.tests_fraction for t in rows if t.tests_fraction is not None]
                yield [
                    labels[model],
                    name,
                    labels[arm],
                    len({t.task for t in rows}),
                    f"{sum(t.passed for t in rows)}/{len(rows)}",
                    f"{mean(fractions):.3f}" if fractions else "—",
                    f"{mean(t.usd for t in rows):.4f}",
                    f"{mean(t.seconds for t in rows):.1f}",
                    f"{mean(t.s1_requests for t in rows):.1f}",
                    f"{mean(t.s2_requests for t in rows):.1f}",
                    sum(t.timeout for t in rows),
                ]


def receipts(data, labels):
    terminal = [r for r in data if r.panel.startswith("tb-")]
    for (model,), rows in group(terminal, "model").items():
        for arm in ("current", "candidate", "baseline"):
            for flag in (True, False):
                source = [r for r in rows if r.arm == arm and bool(r.receipts) == flag]
                if not source:
                    continue
                other = {(r.task, r.rep): r for r in rows if r.arm == "pi"}
                controls = [other[(r.task, r.rep)] for r in source]
                ratios = [r.s2_requests / p.s2_requests for r, p in zip(source, controls, strict=True) if p.s2_requests]
                yield [
                    labels[model],
                    labels[arm],
                    "Yes" if flag else "No",
                    len(source),
                    sum(r.passed for r in source),
                    sum(r.passed for r in controls),
                    sum(r.passed > p.passed for r, p in zip(source, controls, strict=True)),
                    sum(r.passed < p.passed for r, p in zip(source, controls, strict=True)),
                    f"{median(ratios):.2f}" if ratios else "—",
                ]


def terminal_checks(data, table, labels):
    yield "## Sensitivity to long Terminal-Bench tasks"
    yield ""
    yield (
        "We reconstructed the earlier README’s outliers from the largest increases in cost relative to pi "
        "by task on the historical runs. DeepSeek includes `interleaved-vigenere` and `music-harmony`. "
        "Sonnet adds `cad-model`, `intrastat-meldung` and `mp-checkpoint-consolidation`. "
        "No outlier had all four builds at the cutoff, so the matched report cannot estimate "
        "their effect. The [coverage table](terminal.md) lists all available results. "
        "Fraction, cost, wall time and requests are means per attempt. "
        "The fraction uses only submissions with verifier data."
    )
    yield ""
    yield from table(
        ["Model", "Subset", "Harness", "Tasks", "Passed", "Fraction", "USD", "Wall s", "S1 req", "S2 req", "Timeouts"],
        terminal_slices(data, labels),
    )
    yield "## Terminal-Bench receipts"
    yield ""
    yield (
        "A receipt summarizes the observed changes and checks without an extra generation. Each group "
        "uses the same task, model and repetition for pi. Only agent and only pi count disagreements. "
        "The final column is the median ratio of agent to pi generator requests over pairs with a nonzero denominator. "
        "Timeouts can prevent receipts. These are outcomes of a trajectory, so this split cannot measure the "
        "causal effect of stopping early. See the [stopping experiments](README.md#single-setting-comparisons)."
    )
    yield ""
    yield from table(
        ["Model", "Agent", "Receipt", "Pairs", "Agent passed", "pi passed", "Only agent", "Only pi", "S2 req ratio"],
        receipts(data, labels),
    )
