"""Every knob of a session, in one place: the loop's own and each ability's."""

from __future__ import annotations

from dataclasses import dataclass, replace

from drexcules.abilities.look.scout import MIN_P


@dataclass
class Settings:
    threshold: float = 0.5  # how sure System 1 must be to decide; below it, the decision is the fallback's
    guard_threshold: float = 0.7  # P(risky) at which a call is held
    # False for a headless run nobody watches (`-p` with no scripted user): no ask, speak or update moves, and
    # System 1's state does not count how long the user has gone without news.
    user_present: bool = True
    max_steps: int = 120  # System 2 work steps per request
    # Optional session-wide budgets. Request count includes retries. Cost uses both systems' latest reports.
    max_requests: int | None = None
    budget_usd: float | None = None
    first_watch_s: float = 5.0
    max_watch_s: float = 60.0
    # A busy process can be a long search or an infinite loop. Require stronger evidence early.
    busy_kill_after_s: float = 120.0
    busy_kill_p: float = 0.7
    scout: bool = True  # System 1 reads the folder for a new request before System 2's first step
    scout_timeout_s: float = 12.0
    # Bound the initial orientation. A search chosen as a move uses look_budget, even on the first turn.
    scout_budget: int = 3_000
    scout_min_p: float | None = MIN_P
    scout_full: int = 0
    scout_pad: int = 0  # lines shown before and after the best part, and between parts that lie this close
    # Search is normally a first-class action. Disabling it restores a precomputed code excerpt.
    search: bool = True
    # Search stays with System 1. A full indexed walk is opt-in because one uncertain query can
    # otherwise cost hundreds of decisions in a large repository.
    web_search: bool = False  # Explicit opt-in. Queries can contain user text and piped input.
    walk: bool = False
    # Allow cheap local search when plausible even if a generation step ranks higher.
    search_bar: float = 0.35
    # Only an explicit --walk can escalate an uncertain match to the full project index.
    search_sure: float = 0.9
    search_timeout_s: float = 60.0
    look_budget: int = 6_000  # characters of code one look shows: System 2's call, or what a failure points at
    # After a change System 1 may run again a check that ran before it, but not one that took longer than this:
    # System 2 may know a narrower one.
    recheck_max_s: float = 120.0
    # A folder of documents is indexed in the background (System 1 watches the build) and System 1 searches it
    # before System 2's first step, as it greps code.
    workspace: bool = True
    index_wait_s: float = 1.0  # from the index's start: how long the document scout waits for it at most
    snapshot_files: int = 20_000  # off git, the receipt compares the folder before and after: up to this many files
    # Trigger context compaction at this many tokens. Zero keeps the complete thread.
    forget_above: int = 80_000
    # Who ends the work. "s1": System 1's done ends it. "next": headless, System 1's done first has System 2 asked
    # whether anything is left (the `last` cue), and ends the work unless that step is new work. "s2": System 1 never
    # ends it; System 2's answer to that cue does. In "s2" System 1's done is noted with a fingerprint of the change
    # so far, so a run shows what ending there would have saved and whether the change was final.
    end: str = "s1"
    # Require stronger evidence to finish before a generated answer. After an answer use threshold.
    done_sure: float = 0.9
    # Experimental diff review. "back" questions a weak patch at the end. "sure" checks for early
    # completion after each edit. "gate" enables both. Local checks remain the default.
    review: str = "off"
    # "s1": System 1 runs known checks and delegates writing custom commands to System 2.
    # "s2": the generator is also asked to check its own changes.
    # "off": System 2 is not told to check, and a change with no check after it is not sent back for one: System 1 is
    # asked whether the work is over as after any step.
    checks: str = "s1"
    review_hi: float = 0.9
    review_lo: float = 0.85
    big_steps: bool = False  # System 2 is told to make each step as large as it can
    py: bool = False  # System 2 has the `py` tool (code mode) and is told to use it for whole pieces of work
    # Rules in code, where the answer is a fact (off for ablations): a change that leaves a file unparsable does not
    # end the work (abilities/finish/gate.py); after calls that failed, the work goes on (System 1 is asked only how); and a call that
    # failed in the step before is held once. Repeating actions with no new evidence or project changes
    # trigger a warning, then an incomplete result (abilities/guard).
    finish_gate: bool = True
    fail_rule: bool = True
    repeat_block: bool = True
    inspect: bool = False

    def for_inspection(self) -> Settings:
        """Keep the built-in file lookups. No generation of actions or background indexing."""
        return replace(
            self,
            inspect=True,
            checks="off",
            end="s1",
            finish_gate=False,
            review="off",
            py=False,
            big_steps=False,
            web_search=False,
            walk=False,
            workspace=False,
        )
