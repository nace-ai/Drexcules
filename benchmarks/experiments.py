"""Rebuild the supplementary experiments from their own matched attempts."""

import argparse
import csv
import tomllib
from collections.abc import Iterable
from statistics import mean
from typing import NamedTuple

import accounting
import patch_review
import relay
import stopping
from report import LEDGER_LABEL, avg, paired, score, table, total
from results import HERE, PANELS, Trial, group, read

PLAN = tomllib.loads((HERE / "experiments.toml").read_text(encoding="utf-8"))
EXPERIMENTS = PLAN["experiments"]
NAMES = {
    **LEDGER_LABEL,
    "control": "Control",
    "substring": "Substring",
    "callnames": "Named calls",
    "separate": "Separate request",
    "batched": "Batched",
    "compare": "Before and after",
    "candidate_walk": "Candidate with walk",
    "candidate_early": "Candidate 0.5",
    "candidate_never": "Candidate 1.01",
    "candidate_next": "Candidate Next",
    "retain": "Keep full context",
    "walk": "With walk",
    "early": "0.5",
    "review": "Review",
}


def design():
    """Preserve the repetition numbers in the logs, including the interrupted panel."""
    seen = set()
    for panel, spec in EXPERIMENTS.items():
        tasks = spec.get("tasks") or [task for p in spec["panels"] for task in PANELS[p]["tasks"]]
        first = spec.get("first", 1)
        for task in tasks:
            for model in spec["models"]:
                for rep in range(first, first + spec["repetitions"]):
                    for arm in spec["arms"]:
                        key = (panel, task, model, arm, rep)
                        if key in seen or arm not in PLAN["variants"]:
                            raise ValueError(f"Invalid experimental condition {key}")
                        seen.add(key)
                        yield key


def assemble(extra: Iterable[Trial]) -> list[Trial]:
    """Keep the plan order and reject missing, substituted or duplicate observations."""
    fresh = {}
    for row in extra:
        if row.key in fresh:
            raise ValueError(f"Duplicate additional attempt {row.key}")
        fresh[row.key] = row
    ordered = []
    for key in design():
        if key not in fresh:
            raise ValueError(f"Missing additional attempt {key}")
        ordered.append(fresh.pop(key))
    if fresh:
        raise ValueError(f"Unexpected additional attempt {min(fresh)}")
    return ordered


def walk_pairs(rows: list[Trial]):
    """Split by recorded results in the enabled arm, matching the exact issue on the same revision."""
    for base, enabled in (("current", "walk"), ("candidate", "candidate_walk")):
        partitions = {True: [], False: []}
        for issue, pair in group((r for r in rows if r.arm in (base, enabled)), "task", "model", "rep").items():
            choices = {t.arm: t for t in pair}
            if len(pair) != 2 or set(choices) != {base, enabled} or choices[base].walks:
                raise ValueError(f"Invalid walk comparison for {issue}")
            ref, alt = choices[base], choices[enabled]
            partitions[bool(alt.walks)].append((ref, alt))
        for used, pairs in partitions.items():
            if not pairs:
                continue
            for i, subset in enumerate(zip(*pairs, strict=True)):
                yield [
                    NAMES[subset[0].arm],
                    "Yes" if used else "No",
                    f"{sum(t.passed for t in subset)}/{len(pairs)}",
                    sum(pair[i].passed and not pair[1 - i].passed for pair in pairs),
                    int(total(subset, "s1_requests")),
                    int(total(subset, "rate_limited")),
                    avg(subset, "usd", 5),
                    avg(subset, "seconds", 1),
                ]


class Opening(NamedTuple):
    selection: int  # Per issue ID for the ordered (path, start, end) sequence. Zero means no reads.
    file: int
    line: int


def openings(data, path):
    """Attach the first lookup recorded in every matched term ablation."""
    remaining = {t.key for t in data if t.panel.startswith("terms")}
    records, locations = {}, {}
    with path.open(encoding="utf8", newline="") as stream:
        reader = csv.reader(stream)
        if next(reader, None) != ["panel", "task", "model", "arm", "rep", *Opening._fields]:
            raise ValueError("Unexpected opening columns")
        for panel, task, model, arm, rep, *counts in reader:
            key = (panel, task, model, arm, int(rep))
            if key not in remaining or len(counts) != 3:
                raise ValueError(f"Unexpected opening for {key}")
            remaining.remove(key)
            s, f, line = row = Opening(*map(int, counts))
            if s < 0 or not 0 <= line <= f <= int(s > 0):
                raise ValueError(f"Impossible reference overlap for {key}")
            if locations.setdefault((task, s), (f, line)) != (f, line):
                raise ValueError(f"Same excerpts gave different overlap for {task}")
            records[key] = row
    if remaining:
        raise ValueError(f"Missing opening for {min(remaining)}")
    return records


def evidence(ordered, records):
    def selection(trial):
        return records[trial.key].selection

    pairs = group((t for _, trials in ordered for t in trials), "task", "rep")
    different = sum(selection(a) != selection(b) for a, b in pairs.values())
    yield ""
    yield f"The ordered [opening excerpts](openings.csv) differed in {different}/{len(pairs)} matched attempts."
    yield "A selection ID stands for a sequence of paths and line ranges on one issue. Zero means no excerpts."
    yield "We stop at the first generation. File and line hits use the [reference patch](verified.md#did-the-first-lookup-reach-the-reference-change) after grading."
    yield "Repeat changes count issues where the same build showed different ranges across its two attempts."
    yield "Variation within a build also affects between-build comparisons. A line hit alone cannot establish the cause of a pass."
    yield ""

    def summary():
        for arm, trials in ordered:
            repeat = group(trials, "task")
            varied = sum(selection(a) != selection(b) for a, b in repeat.values())
            hits = [t for t in trials if records[t.key].line]
            misses = [t for t in trials if not records[t.key].line]
            yield [
                NAMES[arm],
                len(trials),
                f"{varied}/{len(repeat)}",
                sum(records[t.key].file for t in trials),
                len(hits),
                *(f"{sum(t.passed for t in ts)}/{len(ts)}" if ts else "—" for ts in (hits, misses)),
            ]

    yield from table(
        ["Build", "Attempts", "Repeat changes", "File", "Line", "Pass after line hit", "Pass after miss"],
        summary(),
    )
    yield "The pairs below share an issue, generator and repetition number. Even with identical opening"
    yield "ranges the decisions, later searches and generated output can differ. Grouping by the observed"
    yield "ranges is a diagnostic after the run. It cannot isolate a causal effect."
    yield ""

    def by_selection():
        for changed, label in [(False, "Same"), (True, "Different")]:
            sample = [(a, b) for a, b in pairs.values() if (selection(a) != selection(b)) == changed]
            for (arm,), trials in group((t for pair in sample for t in pair), "arm").items():
                yield [
                    label,
                    NAMES[arm],
                    f"{sum(t.passed for t in trials)}/{len(trials)}",
                    f"{total(trials, 'usd'):.5f}",
                    f"{total(trials, 'seconds'):.1f}",
                    f"{total(trials, 's1_requests'):.0f}",
                    f"{total(trials, 's2_requests'):.0f}",
                ]

    yield from table(
        ["Opening ranges", "Build", "Pass", "Total USD", "Total s", "S1 calls", "S2 calls"],
        by_selection(),
    )


def render(
    data: list[Trial], relay_counts=None, initial=None, continuations=None, reviews=None, calls=None
) -> Iterable[str]:
    yield "# Supplementary experiments"
    yield ""
    yield (
        f"The [plan](experiments.toml) covers {len(data)} [additional attempts](experiments.csv). "
        "None count in the primary report. Terminal-Bench [stopped early](terminal.md). "
        "The Terminal-Bench stopping comparison covers the earlier candidate only. "
        "Every ratio includes the cost of failures and timeouts."
    )
    yield ""
    yield (
        "Passes, walks and receipts are totals. Cost, requests and tokens are means per attempt. "
        "Test share averages reported verifier fractions and gives the sample count in parentheses. "
        "Requests count HTTP attempts. Input tokens include cache reads. The walk and stop conditions change "
        "only the indicated flags on the same build. Previous uses the earlier Drexon build with its own defaults. "
        "Frozen is the `e5003e8` build. pi uses the same generator with its own agent loop."
    )
    yield ""
    yield (
        "Differences subtract the alternative from the named reference. Ratios use the listed alternative as denominator. Brackets are 95% paired "
        "task bootstrap intervals. They preserve all attempts for a sampled task. These are small diagnostic "
        "sets, especially the three long tasks. Paired runs can still differ in time of day, provider, "
        "load and cache state. A difference between builds can reflect multiple changes."
    )
    yield ""
    for (panel, model), rows in group(data, "panel", "model").items():
        spec = EXPERIMENTS[panel]
        arms = group(rows, "arm")
        ordered = [(a, arms[(a,)]) for a in spec["arms"]]
        yield f"## {spec['title']} · {NAMES[model]}"
        if panel.startswith("terms"):
            base, changed = PLAN["term_builds"].values()
            yield ""
            yield (
                f"[The control](https://github.com/nace-ai/Drexon/commit/{base}) treated any substring of "
                f"pasted code as a code mention. [Named calls](https://github.com/nace-ai/Drexon/commit/{changed}) "
                "matches complete identifiers there and gives extra weight to function calls in the first line. "
                "We selected all issues in this panel whose ordered search terms or weights changed. "
                "This tests the two changes together. The issues were previously inspected. "
                "[Local ranking](README.md#which-search-terms-help) separates the rules before any model calls."
            )
        if panel.startswith("note"):
            base, changed = PLAN["note_builds"].values()
            yield ""
            yield (
                f"[Separate request](https://github.com/nace-ai/Drexon/commit/{base}) and "
                f"[Batched](https://github.com/nace-ai/Drexon/commit/{changed}) differ only in "
                "when short plain-text matches are ranked. The latter can ask up to four relevance "
                "questions alongside the next move. Both use the same 104-file drive."
            )
            if panel == "note_queries":
                yield "These six extra cases use simple [answer fragments](experiments.toml) and can accept a wrong explanation. They test specifically for loss of evidence from notes."
        if panel.startswith("before"):
            yield ""
            if panel == "before_edges":
                base, changed = (PLAN["edge_builds"][arm] for arm in spec["arms"])
                yield (
                    f"Compared with [the control](https://github.com/nace-ai/Drexon/commit/{base}), "
                    f"[the new cue](https://github.com/nace-ai/Drexon/commit/{changed}) asks the generator "
                    "to find where the first incorrect value appears and include one nearby input in a "
                    "requested reproduction. These are all eight of the 13 additional issues with explicit "
                    "instructions for a before and after check and edge cases but no qualifying Python example. "
                    "Earlier failures informed this change. The two builds share the same test protections."
                )
            elif panel == "before":
                base, changed = (PLAN["comparison"][arm] for arm in spec["arms"])
                yield (
                    f"We compared [the control](https://github.com/nace-ai/Drexon/commit/{base}) and "
                    f"[one extra instruction](https://github.com/nace-ai/Drexon/commit/{changed}) in the "
                    "first scheduled generation. The cue asks for a focused check before and after editing. "
                    "The ten issues are the cases from the original 49 with an explicit request for both steps, "
                    "a parseable Python example containing a call, and no Python traceback. The original "
                    "instruction required a traceback and an import statement. These are development cases."
                )
            else:
                yield (
                    "Matplotlib 24177 regressed during development. We reserved two further attempts per setting "
                    "on this issue alone. We keep them separate from the ten-issue comparison. Repeats on one "
                    "case cannot estimate variation across issues."
                )
        if panel == "finish":
            yield ""
            yield (
                "This [replication](stopping.md) uses two fresh attempts per setting and issue. "
                "Drexon uses the measured default of 0.90. Both settings use the same build. "
                "Only the confidence required to accept a stop changes. "
                "The first experiment with the frozen build used DeepSeek only."
            )
        if panel == "compaction":
            yield ""
            yield "We chose five tasks with a live DeepSeek compaction in both Previous and Candidate before the release runs. Three completed both settings before the cutoff. Both settings use fresh runs. The model can take a different path and never reach the threshold. All attempts count."
        if panel.startswith("stop"):
            yield ""
            yield "The candidate’s three alternatives ran three times per task. Only repetition three has separate controls on all four tasks. The first two compare a 0.50 threshold with disabling early exit (1.01) or asking for another step (Next). The third also includes the candidate’s 0.90 default, Previous and pi. No release run of this experiment completed."
        if panel == "walk":
            yield ""
            yield "Was there a tree walk result on the enabled run? We group both attempts by that observation. Unique passes count successes where the other setting on that build failed. S1 requests and HTTP 429s are totals. A flag can also change indexing and the local search path. The generator and decision model can give different replies on repeats, even without a walk. These groups help locate differences but cannot isolate a causal effect."
            yield ""
            yield from table(
                ["Setting", "Walk result", "Passed", "Unique passes", "S1 requests", "429s", "Mean $", "Mean s"],
                walk_pairs(rows),
            )
        if panel == "wording":
            pi = arms[("pi",)]
            yield ""
            yield (
                f"On the original wording, {sum(t.pi_package for t in pi)}/{len(pi)} pi attempts "
                "mentioned an installed pi package path in tool arguments. "
                f"Of those, {sum(t.pi_package and not t.passed for t in pi)} missed the answer check."
            )
        yield ""
        flags = [f"{NAMES[a]} uses `{' '.join(PLAN['variants'][a])}`" for a, _ in ordered if PLAN["variants"][a]]
        if flags:
            yield ". ".join(flags) + "."
            yield ""
        yield from table(
            ["Setting", "Passed", "Passes/$", "$", "Mean s", "Median s", "Drex $", "Walks", "Receipts", "Test share"],
            (
                [
                    NAMES[a],
                    *score(r),
                    avg(r, "s1_usd", 5),
                    int(total(r, "walks")),
                    int(total(r, "receipts")),
                    f"{mean(fractions):.3f} ({len(fractions)})" if fractions else "—",
                ]
                for a, r in ordered
                for fractions in [[t.tests_fraction for t in r if t.tests_fraction is not None]]
            ),
        )
        yield from table(
            ["Setting", "S1 requests", "S2 requests", "S1 in", "S1 out", "S2 in", "S2 out", "Cached input", "S2 $"],
            (
                [
                    NAMES[a],
                    avg(r, "s1_requests", 1),
                    avg(r, "s2_requests", 1),
                    *(avg(r, field, 0) for field in ("s1_input", "s1_output", "s2_input", "s2_output", "cache_read")),
                    avg(r, "s2_usd", 5),
                ]
                for a, r in ordered
            ),
        )
        if panel == "diff_review" and reviews is not None:
            yield from patch_review.describe(rows, reviews)
        if panel in stopping.DEFAULTS and continuations is not None:
            yield from stopping.describe(ordered, continuations, calls)
        if panel.startswith("terms") and initial is not None:
            yield from evidence(ordered, initial)
        if panel.startswith("before") and relay_counts is not None:
            yield "Each column counts [attempts](relay.csv). Cue means the extra instruction appeared in"
            yield "a generation. Edit requires a successful direct edit or write to a submitted non-test file."
            yield "Relay counts completed bash calls mentioning `swe-exec`, including failed checks."
            yield "Before requires a result before the first edit is scheduled. After requires a new"
            yield "call scheduled after the last edit ends. Calls in the same batch are scheduled together"
            yield "even if execution is serialized. Shell edits and unobserved calls can escape"
            yield "this [audit](relay.py). Both establishes ordering only. The two commands can test"
            yield "different things and neither need reproduce the bug."
            yield ""
            yield from table(
                ["Build", "Attempts", "Cue", "Edit", "Relay", "Before", "After", "Both"],
                ([NAMES[a], *relay.summary(group_rows, relay_counts)] for a, group_rows in ordered),
            )
        if panel == "before_repeat":
            continue
        yield from table(
            ["Reference", "Alternative", "Pass Δ (points)", "Passes/$ Δ", "Cost Δ (%)", "Time Δ (%)"],
            (
                [NAMES[ref], NAMES[a], *paired(rows, a, reference=ref)]
                for a, _ in ordered
                for ref in [spec.get("reference", "candidate" if a.startswith("candidate_") else "current")]
                if a != ref
            ),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    extra = read(HERE / "experiments.csv", check_plan=False)
    target = HERE / "ablations.md"
    data = assemble(extra)
    stop_runs = [t for t in data if t.panel in stopping.DEFAULTS]
    rendered = "\n".join(
        render(
            data,
            relay.load(data, HERE / "relay.csv"),
            openings(data, HERE / "openings.csv"),
            stopping.load(data, HERE / "stopping.csv"),
            patch_review.load(data, HERE / "review.csv"),
            accounting.load(HERE / "stopping-requests.csv.gz", stop_runs, order=(t.key for t in stop_runs)),
        )
    )
    if args.check:
        if target.read_text(encoding="utf-8") != rendered:
            raise SystemExit("Stale supplementary measurements. Run python benchmarks/experiments.py")
    else:
        target.write_text(rendered, encoding="utf-8")
    print(f"{len(extra)} additional attempts across {len(EXPERIMENTS)} experiments")


if __name__ == "__main__":
    main()
