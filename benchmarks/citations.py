"""Compare two changes to the evidence supplied for a code-location answer."""

import argparse
import csv
import tomllib
from dataclasses import dataclass

from report import LABEL, avg, score
from report import table as markdown
from results import HERE, PANELS, Trial, read

PLAN = tomllib.loads((HERE / "citations.toml").read_text(encoding="utf8"))
LABELS = {"control": "Control", "cue": "Answer cue", "helper": "Cue + helper"}
COLUMNS = ["panel", "task", "model", "arm", "rep", "cues", "helpers", "answers", "first_passed", "lookups"]


def design():
    for p in PLAN["panels"]:
        for task in PANELS[p]["tasks"]:
            extra = PLAN["extra_repetitions"] if task in PLAN["repeat"] else 0
            for model in PLAN["models"]:
                for arm in PLAN["builds"]:
                    for rep in range(1, 2 + extra):
                        yield p, task, model, arm, rep


@dataclass(frozen=True, slots=True)
class Evidence:
    trial: Trial
    cues: int
    helpers: int
    answers: int
    first_passed: int
    lookups: int

    def validate(self):
        if (
            min(self.cues, self.helpers, self.answers, self.first_passed, self.lookups) < 0
            or max(self.cues, self.answers) > self.trial.s2_requests
            or self.first_passed > min(self.answers, 1)
            or (self.answers <= 1 and self.first_passed != self.trial.passed)
            or (self.trial.arm == "control" and self.cues)
            or self.helpers > int(self.trial.arm == "helper")
        ):
            raise ValueError(f"Unexpected answer measurements {self.trial.key}")


def join(trials, path):
    keys = list(design())
    by_key = {t.key: t for t in trials}
    if len(keys) != len(trials) or set(keys) != by_key.keys() or any(t.missing for t in trials):
        raise ValueError("Mismatched citation trials or missing usage")
    out = {}
    with path.open(encoding="utf8", newline="") as f:
        reader = csv.reader(f)
        if next(reader, None) != COLUMNS:
            raise ValueError("Unrecognized evidence columns")
        for panel, task, model, arm, rep, *measurements in reader:
            key = panel, task, model, arm, int(rep)
            if (t := by_key.pop(key, None)) is None or len(measurements) != 5:
                raise ValueError(f"Invalid or duplicate evidence for {key}")
            out[key] = Evidence(t, *map(int, measurements))
            out[key].validate()
    if by_key:
        raise ValueError("Missing answer measurements")
    return [out[k] for k in keys]


def summaries(rows):
    for first, subset in ((True, "All 23"), (False, "Five repeated")):
        for model in PLAN["models"]:
            for arm, label in LABELS.items():
                ev = [e for e in rows if (e.trial.rep == 1) == first and e.trial.model == model and e.trial.arm == arm]
                trials = [e.trial for e in ev]
                yield [
                    subset,
                    LABEL[model],
                    label,
                    *score(trials)[:4],
                    f"{avg(trials, 's1_requests', 1)} / {avg(trials, 's2_requests', 1)}",
                    sum(bool(e.cues) for e in ev),
                    sum(e.helpers for e in ev),
                    sum(e.lookups for e in ev),
                    sum(e.answers > 1 for e in ev),
                    sum(e.first_passed for e in ev),
                    sum(t.rate_limited for t in trials),
                ]


def render(rows):
    yield "# Evidence for code-location answers"
    yield ""
    yield "The controller sometimes supplied a useful helper name without enough code to explain it."
    yield "An answer could point to the right definition and still need another search. We tested two changes."
    yield ""
    edits = (
        "Existing evidence and answer instructions.",
        "Ask for the file and symbol for each relevant step. Batch requests for any missing evidence before answering.",
        "Also share at most one short Python definition from the same file, chosen from existing candidates using calls in the excerpt.",
    )
    yield from markdown(
        ["Configuration", "Revision", "Change"],
        (
            [LABELS[k], f"[`{rev[:7]}`](https://github.com/nace-ai/callosum/commit/{rev})", change]
            for (k, rev), change in zip(PLAN["builds"].items(), edits, strict=True)
        ),
    )
    yield "Each build ran once on the 23 location questions with each generator. We then ran two more"
    yield "attempts on five cases selected after a missing citation or a second answer in development."
    yield "We rotated the order within each group. Keep the additional repeats separate. These prompts"
    yield "were used for development and do not measure repository repair performance."
    yield ""
    yield "Dollars, seconds and System 1 / System 2 requests are means over all attempts. Cue and helper"
    yield "count attempts using each feature. Looks counts generator requests for more evidence. Multiple"
    yield "counts attempts with more than one written answer. First counts initial answers meeting the"
    yield "same string checks used on the last answer. A matching name alone cannot establish that"
    yield "the explanation was correct. The last column counts HTTP 429 responses."
    yield ""
    yield from markdown(
        [
            "Group",
            "Model",
            "Build",
            "Pass",
            "Pass/$",
            "USD",
            "Seconds",
            "Requests",
            "Cue",
            "Helper",
            "Looks",
            "Multiple",
            "First",
            "429s",
        ],
        summaries(rows),
    )
    yield "We kept the control. All three passed every string check. On the full set the cue"
    yield "increased mean cost for both models. Adding the extra helper to the cue reduced that"
    yield "cost, but Sonnet still spent more than the control. On the five repeated cases, the"
    yield "same combination saved money with Sonnet and cost more with DeepSeek. The reversals"
    yield "and small samples give us little reason to expand the default context."
    yield ""
    yield "[Design](citations.toml) · [Trial data](citations.csv) · [Event counts](citation-events.csv)"
    yield ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    rows = join(read(HERE / "citations.csv", check_plan=False), HERE / "citation-events.csv")
    text = "\n".join(render(rows))
    path = HERE / "citations.md"
    if args.check:
        if text != path.read_text(encoding="utf8"):
            raise SystemExit("Stale citation study")
    else:
        path.write_text(text, encoding="utf8")
    print(len(rows), "citation trials")


if __name__ == "__main__":
    main()
