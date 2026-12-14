"""Validate and describe development experiments separately from the matched comparisons."""

import argparse
import tomllib
from collections.abc import Iterable

from experiments import EXPERIMENTS
from report import LABEL, avg, score, table
from results import HERE, PANELS, Trial, group, read
from variants.restore import BUILDS

PILOTS = tomllib.loads((HERE / "pilots.toml").read_text(encoding="utf-8"))

NOTES = {
    "outline": "Eight location prompts where an initial search gave a second file a probability of at least 0.65. The paired variant compares symbols in both files within one decision request. These prompts include rewordings of the same question.",
    "once": "These three prompts include both a Python example and a traceback. Two of the issues also appear in the previous comparison. The third build requests a single focused verification command. All three variants use the same budget.",
    "repro": "A first work cue draws attention to an explicit request to rerun a Python example. On three of these five issues the candidate previously ran successful test commands without any other successful shell command in at least one attempt. Two controls already had separate commands. One of the three issues motivated the change.",
    "checkout": "Four of the first seven completed issues on the uncertain-search panel had DeepSeek attempts to fetch a remote resource. The sandbox denied network access. One line in the system prompt asks the generator to solve from the working copy without seeking an upstream fix.",
    "links": "The previous two-file experiment mixed up two functions that both process output. This rerun compares the original one-file approach to the two-file variant with actual Python call names included. The same eight prompts informed its design.",
    "markup": "Two phrasings of the same question about recovering tool calls. A previous trial retried a correct answer after mistaking a quoted example for malformed tool arguments. The second build requires an explicit tool finish signal by default.",
    "doc": "These questions include two edits. Both touch spreadsheets and were investigated again below.",
    "cells": "The four builds were run in stages. The first adds an exact cell editor, the next suggests it when relevant and the last uses sheet labels to disambiguate repeated values.",
    "wire": "All repetitions concern **one** Python task. A correct solution must connect the argument parser to the existing behavior.",
    "case": "An overlay did not apply. Both labels have the same source digest and flags. This is a repeatability check. The next experiment applies and verifies the change.",
    "exact": "Six issue texts contain unquoted words that match a different filename on a case-insensitive filesystem.",
    "runner": "These were the first four cases in the uncertain search panel. The extra reminder applies when a custom test runner is named in the request.",
    "held": "These four issues had at least five held lookups with Sonnet in earlier logs. A held lookup is a proposed search that the controller handles internally. The second build can resolve more literal alternatives and local subdirectories.",
    "heldds": "These three issues had at least two held lookups with DeepSeek in earlier logs. This targeted experiment overrepresents cases where more search evidence might help.",
    "view": "Both builds ran on the same 26 code questions. Only `inspect` disables writing files and running commands.",
    "batch": "The next three panels cover the four tasks where a generated command or change also received auxiliary reads in an earlier trace. The second build consumes the excerpts immediately. Both preserve the option for the controller to open files and decide again.",
    "pace": "On three Terminal-Bench tasks an earlier DeepSeek trial used at least 50 steps. The second build can add a reminder during command-heavy work and near the step limit. Each attempt still gets up to 120 work steps.",
    "scratch": "These four spreadsheet tasks and the next two groups of issues saw denied writes to /tmp in earlier trials. The second build reports an available local $TMPDIR when /tmp is unwritable. Shell commands in a separate test container can have different permissions.",
    "short": "Both use `--inspect`. The second build asks for a concise answer and a specific description of any evidence still needed.",
}
UNRELIABLE = {"folder", "proof", "confirm"}


def design():
    tasks = {task for name, spec in PANELS.items() if name != "swe-extra" for task in spec["tasks"]}
    tasks.update(EXPERIMENTS["wording"]["tasks"])
    keys = {}
    for panel, spec in PILOTS.items():
        for task in spec["tasks"]:
            if task not in tasks:
                raise ValueError(f"Unknown pilot task {task}")
            for model in spec["models"]:
                for rep in range(1, spec["repetitions"] + 1):
                    for arm in spec["arms"]:
                        if arm not in BUILDS:
                            raise ValueError(f"Unknown pilot configuration {arm}")
                        key = (panel, task, model, arm, rep)
                        if key in keys:
                            raise ValueError(f"Duplicate pilot key {key}")
                        keys[key] = None
    return keys


def validate(rows: Iterable[Trial]) -> list[Trial]:
    expected = design()
    for row in rows:
        row.validate()
        if row.missing:
            raise ValueError(f"Missing usage for {row.key}")
        if row.key not in expected or expected[row.key] is not None:
            raise ValueError(f"Unexpected or duplicate pilot attempt {row.key}")
        expected[row.key] = row
    for key, row in expected.items():
        if row is None:
            raise ValueError(f"Missing pilot attempt {key}")
    return list(expected.values())


def render(rows: list[Trial]):
    yield "# Development experiments"
    yield ""
    yield f"These {len(rows):,} attempts were used to debug behavior or compare alternatives. They are excluded from the primary results. Tasks were chosen as problems surfaced. Repeated attempts at one task share the same instructions and tests. The sets overlap, so adding the wins across experiments would overstate the evidence."
    yield ""
    yield "The [retrospective task list](pilots.toml) and [trial data](pilots.csv) include failures and discarded variants. See the [builds](variants/builds.toml) for each revision, patch and command flag. Cost in USD, latency in seconds, physical requests and tokens are per-attempt means except for the median column. Cost includes both systems. Provider load and cache state varied between runs. Small differences can occur even when running the same code twice."
    yield ""
    yield "To check all package hashes from a full Git clone run `python benchmarks/variants/restore.py`. To recreate one source tree run `python benchmarks/variants/restore.py labels /tmp/callosum-labels` with a new destination. Use the additional flags printed for that build. See the [reproduction guide](reproduce.md) for runner details and data availability."
    yield ""
    yield "Early Terminal-Bench pilots ran before a submitted-directory permissions problem was found. One verifier also timed out. Their raw scores appear for audit only. Use the fresh [main runs](measurements.md) for task performance."
    yield ""
    for (panel,), subset in group(rows, "panel").items():
        spec = PILOTS[panel]
        yield f"## {spec['title']}"
        yield ""
        if panel in UNRELIABLE:
            yield "**Grading uncertain.** Do not use these outcomes to infer an effect on success."
            yield ""
        if panel == "checkout":
            yield "The [command scan](signals.py) uses the same patterns as the offline Verified report. A match can include a local package install or a blocked call. Counts alone do not show successful access."
            yield ""
            yield from table(
                ["Build", "Attempts", "With marker", "Matching commands", "With connection error"],
                (
                    [
                        f"`{arm}`",
                        len(r),
                        sum(bool(t.fetch_markers) for t in r),
                        sum(t.fetch_markers for t in r),
                        sum(bool(t.connect_errors) for t in r),
                    ]
                    for (arm,), r in group(subset, "arm").items()
                ),
            )
        if panel in NOTES:
            yield NOTES[panel]
            yield ""
        yield from table(
            [
                "Generator",
                "Build",
                "Passed",
                "Passes/$",
                "$",
                "Mean s",
                "Median s",
                "S1 requests",
                "S2 requests",
                "S1 in",
                "S1 out",
                "S2 in",
                "S2 out",
            ],
            (
                [
                    LABEL[model],
                    f"`{arm}`",
                    *score(r),
                    avg(r, "s1_requests", 1),
                    avg(r, "s2_requests", 1),
                    *(avg(r, k, 0) for k in ("s1_input", "s1_output", "s2_input", "s2_output")),
                ]
                for (model, arm), r in group(subset, "model", "arm").items()
            ),
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    rows = validate(read(HERE / "pilots.csv", check_plan=False))
    target = HERE / "development.md"
    report = "\n".join(render(rows))
    if args.check:
        if target.read_text(encoding="utf-8") != report:
            raise SystemExit("Stale measurements. Run python benchmarks/pilots.py")
    else:
        target.write_text(report, encoding="utf-8")
    print(f"{len(rows)} pilot attempts across {len(PILOTS)} development experiments")


if __name__ == "__main__":
    main()
