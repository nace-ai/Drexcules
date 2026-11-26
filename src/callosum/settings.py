"""Every knob of a session, in one place: the loop's own and each ability's."""

from __future__ import annotations

from dataclasses import dataclass

from callosum.abilities.look.scout import MIN_P


@dataclass
class Settings:
    threshold: float = 0.5  # how sure System 1 must be to decide; below it, the decision is the fallback's
    guard_threshold: float = 0.7  # P(risky) at which a call is held
    # False for a headless run nobody watches (`-p` with no scripted user): no ask, speak or update moves, and
    # System 1's state does not count how long the user has gone without news.
    user_present: bool = True
    max_steps: int = 120  # System 2 work steps per request
    first_watch_s: float = 5.0
    max_watch_s: float = 60.0
    # For its first two minutes (Claude Code's fixed command timeout), a command busy computing is stopped only on a
    # clear call: a long search and a busy infinite loop look alike (Terminal-Bench searches were stopped at kill 0.54-0.64, the local hang's loop at
    # 0.59-0.75; set with both in view)
    busy_kill_after_s: float = 120.0
    busy_kill_p: float = 0.7
    scout: bool = True  # System 1 reads the folder for a new request before System 2's first step
    scout_timeout_s: float = 12.0
    # The code scout is System 1's first step on a request: System 2 cannot search, so without it the first round
    # goes to a look call. Under the old loop (System 2 grepping for itself) it saved Sonnet 0.9-1.4 steps a run on
    # SWE-bench and cost 6-7% more in total at 7,000 characters, 21% more with Haiku; a digest of 3,000 cost Sonnet
    # 10% less than that (15 Nov 2026; docs/design.md, "What a run costs"). Not yet measured under this loop.
    # What the scout shows System 2: at most this many characters of code (0: no code scout), only parts System 1
    # gives at least scout_min_p (None: 0.15, or 0.3 of the best part's, as before 15 Nov 2026), and the first scout_full of them in full
    # with the rest by place only (0: all in full).
    scout_budget: int = 3_000
    scout_min_p: float | None = MIN_P
    scout_full: int = 0
    scout_pad: int = 0  # lines shown before and after the best part, and between parts that lie this close
    # Code search (abilities/search): one of System 1's moves, and what a `look` in words runs. Off: `search` is no
    # move, and code is found by the request's words before System 1's first move, as before 18 Nov 2026.
    search: bool = True
    # The walk of the project's tree (intern's decision_code) is a capability, on unless switched off (`--no-walk`,
    # or `/s1_caps` in the terminal UI; off by default from 18 to 21 Nov 2026, for the cost below). On, it is the search's second tier: it runs where System 1 is not sure of what
    # the keyword search found, and its index is built (`.callosum_code/`). Off, the second tier is System 2's own
    # search commands. (SWE-bench Verified against pi, 18 Nov 2026, build 2bfc114, walks on: a walk of Django or
    # sympy was 150-280 asks, $0.015 and 20-60 s, as much as pi's whole run on the task. Runs with a walk cost 108%
    # (Sonnet 5.5) and 119% (DeepSeek V4.1 Flash) more than pi's; runs without one 16% and 45% less. On small
    # projects a walk is 60 asks, $0.003 and 6 s, and it found the right definition for 32 of 32 questions in
    # plain words where the keyword search found 25.)
    web_search: bool = True  # available only with TAVILY_API_KEY; never saved with credentials
    walk: bool = True
    # System 1's own search runs once its probability reaches this, though another step of the work be likelier: a
    # search costs seconds, a System 2 round that starts without the code costs the round. (Eleven first moves with
    # only the folder shown, 18 Nov 2026: search stood at 0.84-1.0 for a request about code that named no file, and
    # at 0.03-0.16 for the rest, so the bar decides little there; it decided when some code was already in view and
    # was not the place: 0.39 and 0.49.)
    search_bar: float = 0.35
    # A search in words is two tiers, System 1's own and a look's alike: the keyword and BM25 search first (two asks,
    # about a second), and where System 1 gives the best part that showed less than this, the second: System 2's
    # own search commands run (abilities/look, `free`), or with walks on, the walk. Above 1: with walks on, the
    # walk always runs. A bar that is too high costs what a plain loop spends finding the code; one that is too
    # low leaves System 2 with code that is not the place. (18 Nov 2026, dev/scout_bench/tiers.py, on questions
    # that are no evaluation's. 32 in plain words over httpx, rich and harness_eval: at 0.9 the first tier stood
    # for 25 and was right for 24; at 0.8 for 29 and 25. 40 SWE-bench issues: at 0.9 it stood for 27 and was right
    # for 25; at 0.8 for 33 and 28; at 0.7 for 36 and 28. With walks on, both tiers at 0.9 showed the right place
    # for 31 of the 32 at 14 asks a question and for 35 of the 40 at 69 asks; the walk alone for 32 at 60 asks and
    # for 33 at 178.)
    search_sure: float = 0.9
    search_timeout_s: float = 60.0  # a walk is about a hundred asks: 5-10 s, more when the endpoint spaces them
    look_budget: int = 6_000  # characters of code one look shows: System 2's call, or what a failure points at
    # After a change System 1 may run again a check that ran before it, but not one that took longer than this:
    # System 2 may know a narrower one.
    recheck_max_s: float = 120.0
    # A folder of documents is indexed in the background (System 1 watches the build) and System 1 searches it
    # before System 2's first step, as it greps code.
    workspace: bool = True
    index_wait_s: float = 1.0  # from the index's start: how long the document scout waits for it at most
    snapshot_files: int = 20_000  # off git, the receipt compares the folder before and after: up to this many files
    # A prompt of this many tokens starts forgetting (abilities/forget.py); 0: never. Under 100k, where Haiku's price is five
    # times lower and DeepSeek's first token comes in 1-2 s (at 300k+: 13 s; Terminal-Bench, 14 Nov 2026).
    forget_above: int = 80_000
    # Who ends the work. "named", the default: with a user there, as "s1"; headless, System 2's own answer ends it, as
    # a plain loop's does, and System 1's done stands only where the request names a check (`check.py`, `pytest
    # tests/x.py`) and it passed after the latest change: then its receipt ends the work. The facts still hold an end
    # back (the finish gate, a call that just failed, a change asked for and not made, a step that promises more).
    # "s1": System 1's done ends it, headless too (the default until 24 Nov 2026). "next": headless, System 1's done
    # first has System 2 asked whether anything is left (the `last` cue), and ends the work unless that step is new
    # work. "s2": System 1 never ends it; System 2's answer to that cue does. In "s2" System 1's done is noted with a
    # fingerprint of the change so far, so a run shows what ending there would have saved and whether the change
    # was final. (Terminal-Bench 4.1 with DeepSeek, four tasks, 22 Nov 2026: 4 of 12 passed with "s1", 8 of 12 when
    # System 1 never ended unfinished work, 4 of 12 with "next"; docs/design.md, "The end is System 1's too".)
    end: str = "named"
    # How sure System 1 must be to end work System 2 has not ended itself (once System 2 has answered, `threshold`).
    # One more step costs seconds; a change cut short costs the task.
    done_sure: float = 0.5
    # System 1 reads the change (git's diff) against the request. "back": before it ends the work; a change it doubts
    # (under review_lo) goes back to System 2 once. "sure": after every step that changed files; one it is sure of
    # (review_hi) ends the work there, with no step spent on a check. "gate": both. An experiment, off: its P does not
    # tell a right change from a wrong one. On the 12 SWE-bench tasks it was built on, 231 of the 242 patches it gave
    # 0.9 or more passed and 112 of the 171 under 0.85 (AUC 0.72); on 24 fresh tasks 58 of 67 and 74 of 82 (AUC 0.47).
    # Sending a doubted change back cost 8-27% more than pi and gained no pass (15 Nov 2026).
    review: str = "off"
    # "s1": System 2 is not told to check its changes; System 1, reading each, has a check run when it is not sure.
    # "off": System 2 is not told to check, and a change with no check after it is not sent back for one: System 1 is
    # asked whether the work is over as after any step.
    checks: str = "s2"
    review_hi: float = 0.9
    review_lo: float = 0.85
    big_steps: bool = False  # System 2 is told to make each step as large as it can
    py: bool = False  # System 2 has the `py` tool (code mode) and is told to use it for whole pieces of work
    # Rules in code, where the answer is a fact (off for ablations): a change that leaves a file unparsable does not
    # end the work (abilities/finish/gate.py); after calls that failed, the work goes on (System 1 is asked only how); and a call that
    # failed in the step before, repeated with nothing changed since, is not run again.
    finish_gate: bool = True
    fail_rule: bool = True
    repeat_block: bool = True
