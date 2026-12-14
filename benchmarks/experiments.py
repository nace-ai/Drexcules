"""Rebuild the supplementary experiments from primary and additional attempts."""

import argparse
import tomllib
from collections.abc import Iterable
from dataclasses import replace
from statistics import mean

from report import LABEL, avg, paired, score, table, total
from results import HERE, PANELS, Trial, expected, group, read

PLAN = tomllib.loads((HERE / "experiments.toml").read_text(encoding="utf-8"))
EXPERIMENTS = PLAN["experiments"]
NAMES = {
    **LABEL,
    "candidate_walk": "Candidate with walk",
    "candidate_early": "Candidate 0.5",
    "candidate_never": "Candidate 1.01",
    "candidate_next": "Candidate Next",
    "retain": "Keep full context",
    "walk": "With walk",
    "early": "0.5",
    "never": "1.01",
    "next": "Next",
}


def design():
    """Map each experiment key to the primary row to reuse, or None for a fresh trial."""
    primary = {}
    for key in expected():
        panel, *fields = key
        if panel.startswith("tb-"):
            primary[tuple(fields)] = key
    result = {}
    for panel, spec in EXPERIMENTS.items():
        tasks = spec.get("tasks") or [task for p in spec["panels"] for task in PANELS[p]["tasks"]]
        for task in tasks:
            for model in spec["models"]:
                for rep in range(1, spec["repetitions"] + 1):
                    for arm in spec["arms"]:
                        key = (panel, task, model, arm, rep)
                        if key in result or arm not in PLAN["variants"]:
                            raise ValueError(f"Invalid experimental condition {key}")
                        result[key] = primary.get(key[1:]) if spec.get("reuse_primary") else None
    return result


def assemble(primary: Iterable[Trial], extra: Iterable[Trial]) -> list[Trial]:
    """Reuse existing controls only where specified. Never substitute across models or repeats."""
    controls = {r.key: r for r in primary}
    fresh = {}
    for row in extra:
        if row.key in fresh:
            raise ValueError(f"Duplicate additional attempt {row.key}")
        fresh[row.key] = row
    ordered = []
    for key, reuse in design().items():
        if reuse is None:
            if key not in fresh:
                raise ValueError(f"Missing additional attempt {key}")
            ordered.append(fresh.pop(key))
        else:
            if reuse not in controls:
                raise ValueError(f"Missing primary control {reuse}")
            ordered.append(replace(controls[reuse], panel=key[0]))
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


def render(data: list[Trial]) -> Iterable[str]:
    reused = sum(k is not None for k in design().values())
    yield "# Supplementary experiments"
    yield ""
    yield (
        f"The [plan](experiments.toml) covers {len(data)} attempts. "
        f"[Additional trials](experiments.csv) supply {len(data) - reused}. "
        f"The other {reused} come from [the primary comparison](trials.csv). "
        "The primary report excludes every additional trial. "
        "Every ratio includes the cost of failures and timeouts."
    )
    yield ""
    yield (
        "Passes, walks and receipts are totals. Cost, requests and tokens are means per attempt. "
        "Test share averages reported verifier fractions and gives the sample count in parentheses. "
        "Requests count HTTP attempts. Input tokens include cache reads. The walk and stop conditions change "
        "only the indicated flags on the same build. Previous uses the earlier Callosum build with its own defaults. "
        "pi uses the same generator with its own agent loop."
    )
    yield ""
    yield (
        "Differences subtract each alternative from the defaults for its build. Ratios use the listed alternative as denominator. Brackets are 95% paired "
        "task bootstrap intervals. They preserve all attempts for a sampled task. These are small diagnostic "
        "sets, especially the two image tasks. Paired runs can still differ in time of day, provider, "
        "load and cache state. A difference between builds can reflect multiple changes."
    )
    yield ""
    for (panel, model), rows in group(data, "panel", "model").items():
        spec = EXPERIMENTS[panel]
        arms = group(rows, "arm")
        ordered = [(a, arms[(a,)]) for a in spec["arms"]]
        yield f"## {spec['title']} · {NAMES[model]}"
        if panel == "compaction":
            yield ""
            yield "The first five completed tasks with a live DeepSeek compaction in both Previous and Candidate were chosen before the release runs. Both settings use fresh runs. The model can take a different path and never reach the threshold. All attempts count."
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
        if spec.get("reuse_primary"):
            n = sum(design_key is not None for key, design_key in design().items() if key[0] == panel)
            yield f"This comparison includes {n} matched primary attempts."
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
        yield from table(
            ["Reference", "Alternative", "Pass Δ (points)", "Passes/$ Δ", "Cost Δ (%)", "Time Δ (%)"],
            (
                [NAMES[ref], NAMES[a], *paired(rows, a, reference=ref)]
                for a, _ in ordered
                if a != "current"
                for ref in ["candidate" if a.startswith("candidate_") else "current"]
            ),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    primary = read()
    extra = read(HERE / "experiments.csv", check_plan=False)
    target = HERE / "ablations.md"
    rendered = "\n".join(render(assemble(primary, extra)))
    if args.check:
        if target.read_text(encoding="utf-8") != rendered:
            raise SystemExit("Stale supplementary measurements. Run python benchmarks/experiments.py")
    else:
        target.write_text(rendered, encoding="utf-8")
    print(f"{len(extra)} additional attempts across {len(EXPERIMENTS)} experiments")


if __name__ == "__main__":
    main()
