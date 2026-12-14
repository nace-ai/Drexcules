"""Read measured trials. All calculations use unrounded costs, including unsuccessful work."""

import csv
import math
import tomllib
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, fields, replace
from pathlib import Path

HERE = Path(__file__).resolve().parent
PLAN = tomllib.loads((HERE / "plan.toml").read_text())
ARMS = tuple(PLAN["arms"])
PANELS = PLAN["panels"]
FOLLOWUP = PLAN["followup"]
ALL_ARMS = (*ARMS, FOLLOWUP["arm"])
COMPARATORS = (FOLLOWUP["arm"], "pi")
DREX = 0.04  # USD per million input tokens on the console at measurement time
HISTORICAL = 0.06  # sensitivity to the rate used in the previous README


@dataclass(frozen=True, slots=True)
class Trial:
    panel: str
    task: str
    model: str
    arm: str
    rep: int
    passed: int
    seconds: float
    timeout: int
    tests_fraction: float | None
    answer_s: float | None
    react_s: float | None
    s1_requests: int
    s1_questions: int
    s1_input: int
    s1_output: int
    s2_requests: int
    s2_input: int
    s2_output: int
    cache_read: int
    cache_write: int
    s2_usd: float
    http_errors: int
    rate_limited: int
    s1_failures: int
    missing: int
    recovered: int
    walks: int
    confident: int
    uncertain: int
    first_confident: int
    held_lookups: int
    held_actions: int
    s1_reads: int
    s2_reads: int
    s1_checks: int
    receipts: int
    edit_cues: int
    off_cue: int
    off_edit: int
    pi_package: int
    pi_cache_warm: int
    fetch_markers: int
    connect_errors: int
    compactions: int
    removed_chars: int
    removed_steps: int
    next_prompts: int
    before_input: int
    after_input: int
    after_cached: int
    after_written: int
    first_generation_s: float | None
    move_s: float
    watch_s: float
    search_s: float
    s1_active_s: float
    s2_active_s: float

    @property
    def key(self):
        return self.panel, self.task, self.model, self.arm, self.rep

    @property
    def s1_usd(self):
        return self.s1_input * DREX / 1e6

    @property
    def usd(self):
        return self.s1_usd + self.s2_usd

    @property
    def legacy_usd(self):
        return self.s1_input * HISTORICAL / 1e6 + self.s2_usd

    @property
    def fixed_usd(self):
        """Hold the generator's USD rates fixed, retaining actual cache hits and writes."""
        fresh = self.s2_input - self.cache_read - self.cache_write
        if self.model == "sonnet":
            charge = 2 * fresh + 0.1 * self.cache_read + 2.5 * self.cache_write + 10 * self.s2_output
        elif self.model == "ds":
            charge = 0.30 * fresh + 0.006 * self.cache_read + 1.2 * self.s2_output
        else:
            raise ValueError(self.model)
        return self.s1_usd + charge / 1e6

    def validate(self):
        for field in fields(self):
            value = getattr(self, field.name)
            if isinstance(value, (int, float)) and (not math.isfinite(value) or value < 0):
                raise ValueError(f"Invalid {field.name} for {self.key}")
        if self.rep < 1 or self.passed not in (0, 1) or self.timeout not in (0, 1):
            raise ValueError(f"Invalid attempt or outcome for {self.key}")
        if self.tests_fraction is not None and self.tests_fraction > 1:
            raise ValueError(f"Invalid test fraction for {self.key}")
        if self.model not in ("sonnet", "ds") or (self.model == "ds" and self.cache_write):
            raise ValueError(f"Unknown model or cache accounting for {self.key}")
        if self.first_confident not in (0, 1) or self.first_confident > self.confident:
            raise ValueError(f"Inconsistent search route for {self.key}")
        if self.pi_package not in (0, 1) or (self.arm != "pi" and self.pi_package):
            raise ValueError(f"Unexpected package path for {self.key}")
        if self.pi_cache_warm > self.s2_requests or (self.arm != "pi" and self.pi_cache_warm):
            raise ValueError(f"Invalid pi cache warm count for {self.key}")
        if self.connect_errors > self.fetch_markers:
            raise ValueError(f"Invalid count of command markers for {self.key}")
        if self.off_edit > min(self.off_cue, self.edit_cues):
            raise ValueError(f"Inconsistent edit cues for {self.key}")
        if (
            self.next_prompts > self.compactions
            or (not self.compactions and (self.removed_chars or self.removed_steps))
            or bool(self.next_prompts) != bool(self.before_input)
            or bool(self.next_prompts) != bool(self.after_input)
            or self.after_cached + self.after_written > self.after_input
        ):
            raise ValueError(f"Inconsistent context data for {self.key}")
        if self.arm == "pi" and any(
            (
                self.s1_requests,
                self.s1_input,
                self.s1_output,
                self.s1_questions,
                self.walks,
                self.confident,
                self.uncertain,
                self.held_lookups,
                self.held_actions,
                self.watch_s,
                self.s1_reads,
                self.s2_reads,
                self.s1_checks,
                self.receipts,
                self.edit_cues,
                self.off_cue,
                self.compactions,
                self.first_generation_s,
                self.move_s,
                self.search_s,
                self.s1_active_s,
                self.s1_failures,
            )
        ):
            raise ValueError(f"Unexpected System 1 usage for {self.key}")
        if self.cache_read + self.cache_write > self.s2_input:
            raise ValueError(f"Invalid cached tokens for {self.key}")
        if self.s1_questions < self.s1_requests:
            raise ValueError(f"Missing System 1 batch size for {self.key}")
        if self.http_errors > self.s1_requests + self.s2_requests or self.rate_limited > self.http_errors:
            raise ValueError(f"Invalid request counts for {self.key}")
        if self.passed and not self.s2_requests:
            raise ValueError(f"Missing generator records for {self.key}")
        if self.model == "sonnet" and abs(self.usd - self.fixed_usd) > 1e-7:
            raise ValueError(f"Unexpected Sonnet price for {self.key}")


TERMINAL = PLAN["terminal_cutoff"]["completed"]


def planned():
    """The original launch plan, including attempts that never ran."""
    for panel, spec in PANELS.items():
        for task in spec["tasks"]:
            for model in spec["models"]:
                for rep in range(1, spec["repetitions"] + 1):
                    for arm in ARMS:
                        yield panel, task, model, arm, rep


def expected():
    """Every graded primary attempt, in plan order. Unmatched results stay in the ledger."""
    for key in planned():
        panel, task, _, arm, _ = key
        if not panel.startswith("tb-") or arm in TERMINAL[task]:
            yield key


def revised_keys():
    """Reuse the plan's ordering. The follow-up has its own arm and trial IDs."""
    for panel, task, model, arm, rep in expected():
        if arm == FOLLOWUP["replace"] and panel not in FOLLOWUP["exclude"]:
            yield panel, task, model, FOLLOWUP["arm"], rep


def measured_keys():
    """The request and verdict ledgers cover both runs without changing any primary ID."""
    yield from expected()
    yield from revised_keys()


def comparable(rows: Iterable[Trial]) -> list[Trial]:
    """Only tasks completed by all four agents. The cutoff is independent of the scores."""
    return [r for r in rows if not r.panel.startswith("tb-") or set(TERMINAL[r.task]) == set(ARMS)]


def read(path: Path = HERE / "trials.csv", *, check_plan: bool = True) -> list[Trial]:
    rows = {}
    with path.open(encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != [field.name for field in fields(Trial)]:
            raise ValueError("Unknown measurement format")
        for line in reader:
            values = {}
            for field in fields(Trial):
                v = line[field.name]
                if field.type == float | None:
                    values[field.name] = float(v) if v != "" else None
                else:
                    values[field.name] = field.type(v)
            row = Trial(**values)
            row.validate()
            if row.key in rows:
                raise ValueError(f"Duplicate attempt {row.key}")
            rows[row.key] = row
    if check_plan:
        keys = list(expected())
        if len(set(keys)) != len(keys):
            raise ValueError("Repeated task in plan")
        for key in keys:
            if key not in rows:
                raise ValueError(f"Missing attempt {key}")
        if extra := rows.keys() - set(keys):
            raise ValueError(f"Unexpected attempt {min(extra)}")
        return [rows[k] for k in keys]
    return list(rows.values())


def followup(rows: Iterable[Trial]) -> list[Trial]:
    """Require a fresh measurement for every planned cell, including failures."""
    keys = list(revised_keys())
    data = list(rows)
    by_key = {t.key: t for t in data}
    if len(data) != len(keys) or set(keys) != by_key.keys():
        raise ValueError("Missing, extra or duplicate follow-up attempt")
    if any(t.missing for t in data):
        raise ValueError("Unreconciled follow-up usage")
    return [by_key[k] for k in keys]


def measured() -> list[Trial]:
    return read() + followup(read(HERE / "followup.csv", check_plan=False))


def headline(rows: Iterable[Trial]) -> list[Trial]:
    """The same strict pairs for the README and viewer. Never fill gaps with an earlier build."""
    data = [t for t in rows if t.arm in COMPARATORS and t.panel not in FOLLOWUP["exclude"]]
    if not data:
        raise ValueError("No comparisons")
    for key, pair in group(data, "panel", "task", "model", "rep").items():
        if len(pair) != 2 or {t.arm for t in pair} != set(COMPARATORS) or any(t.missing for t in pair):
            raise ValueError(f"Missing, unpriced or duplicate comparison for {key}")
    return data


def latest(rows: list[Trial]) -> list[Trial]:
    """For the four-column view only, substitute the entire later run outside Terminal-Bench.

    The input contains two distinctly named versions of the same configuration.
    Preserve the frozen build on both Terminal-Bench panels, including unmatched grades.
    """
    alt, original = FOLLOWUP["arm"], FOLLOWUP["replace"]
    rerun = followup(t for t in rows if t.arm == alt)
    earlier = [t for t in rows if t.arm != alt]
    keys = set(expected())
    if len(earlier) != len(keys) or {t.key for t in earlier} != keys:
        raise ValueError("Incomplete primary attempts")
    by_key = {}
    for t in rerun:
        substitute = replace(t, arm=original)
        by_key[substitute.key] = substitute
    return [by_key.get(t.key, t) for t in earlier]


def group(trials: Iterable[Trial], *attributes: str) -> dict[tuple, list[Trial]]:
    groups = defaultdict(list)
    for t in trials:
        groups[tuple(getattr(t, key) for key in attributes)].append(t)
    return dict(groups)
