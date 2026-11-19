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
    # Code search, the walk of the project's tree (abilities/search): one of System 1's moves, and what a `look` in
    # words runs. Off: code is found by the request's words alone (the scout), as before 18 Nov 2026.
    search: bool = True
    # System 1's own search runs once its probability reaches this, though another step of the work be likelier: a
    # search costs seconds, a System 2 round that starts without the code costs the round. (Eleven first moves with
    # only the folder shown, 18 Nov 2026: search stood at 0.84-1.0 for a request about code that named no file, and
    # at 0.03-0.16 for the rest, so the bar decides little there; it decided when some code was already in view and
    # was not the place: 0.39 and 0.49.)
    search_bar: float = 0.35
    # A search in words is two tiers, System 1's own and a look's alike: the keyword and BM25 search first (two asks,
    # about a second), and the walk only where System 1 gives the best part that showed less than this. Above 1: the
    # walk always runs. (18 Nov 2026, dev/scout_bench/tiers.py, on questions that are no evaluation's. 32 in plain
    # words over httpx, rich and harness_eval: the walk alone showed the right definition for 32, at 60 asks and
    # 5.8 s a question; at 0.9 the first tier stood for 25 and both tiers were right for 31, at 14 asks; at 0.7 it
    # stood for 30 and they were right for 27, at 5 asks. 40 SWE-bench issues: the walk alone showed a gold hunk for
    # 33, at 178 asks and $0.0137; at 0.9 the first tier stood for 27 and both were right for 35, at 69 asks; at 0.8
    # for 33 and 32, at 45 asks; at 0.7 for 36 and 31, at 24 asks.)
    # It was 0.9 until SWE-bench Verified was run against pi (build 2bfc114, 36 tasks): a walk of Django or sympy
    # is 150-280 asks, $0.015 and 20-60 s, as much as pi's whole run, and a run that walked cost twice pi's where
    # one that did not cost 16% (Sonnet 5.5) and 45% (DeepSeek V4.1 Flash) less. On the 13 of the 40 issues where
    # the bar decides (the first tier under 0.9), run end to end beside pi, 0.9, 0.8 and 0.5 passed 11, 11 and 11
    # with Sonnet (pi 10) and 11, 11 and 10 with DeepSeek (pi 13), at 77%, 54% and 22% more than pi's cost with
    # Sonnet and 110%, 98% and 38% more with DeepSeek. Between 0.5 and 0.7 the bench has one question, and the
    # walk was right for it where the first tier was not. See docs/design.md.
    search_sure: float = 0.7
    search_timeout_s: float = 60.0  # a walk is about a hundred asks: 5-10 s, more when the endpoint spaces them
    look_budget: int = 6_000  # characters of code one look shows: System 2's call, or what a failure points at
    # System 1's own steps, each off for ablations: it opens the code a failed command's output points at before
    # System 2 is asked for the fix, and after a change it may run again a check that ran before it (not one that
    # took longer than recheck_max_s: System 2 may know a narrower one).
    follow: bool = True
    recheck: bool = True
    recheck_max_s: float = 120.0
    # A folder of documents is indexed in the background (System 1 watches the build) and System 1 searches it
    # before System 2's first step, as it greps code.
    workspace: bool = True
    index_wait_s: float = 1.0  # from the index's start: how long the document scout waits for it at most
    snapshot_files: int = 20_000  # off git, the receipt compares the folder before and after: up to this many files
    # A prompt of this many tokens starts forgetting (abilities/forget.py); 0: never. Under 100k, where Haiku's price is five
    # times lower and DeepSeek's first token comes in 1-2 s (at 300k+: 13 s; Terminal-Bench, 14 Nov 2026).
    forget_above: int = 80_000
    # Who ends the work. "s1": System 1's done ends it. "next": headless, System 1's done first has System 2 asked
    # whether anything is left (the `last` cue), and ends the work unless that step is new work. "s2": System 1 never
    # ends it; System 2's answer to that cue does. In "s2" System 1's done is noted with a fingerprint of the change
    # so far, so a run shows what ending there would have saved and whether the change was final.
    end: str = "s1"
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
