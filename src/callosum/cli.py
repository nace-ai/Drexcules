"""`callosum` opens the terminal UI; `callosum -p "task"` runs headless and prints the session as it happens."""

from __future__ import annotations

import argparse
import asyncio
import codecs
import datetime
import json
import math
import os
import select
import sys
import time
from pathlib import Path
from typing import TextIO

from callosum import __version__, sessions
from callosum.ids import new_id
from callosum.llm.registry import ConfigError
from callosum.runtime import Runtime, Settings
from callosum.system1.client import from_env as system1_from_env
from callosum.system2 import from_ref as system2_from_ref

DIM, BOLD, CYAN, MAGENTA, GREEN, RED, YELLOW, RESET = (
    "\033[2m",
    "\033[1m",
    "\033[36m",
    "\033[35m",
    "\033[32m",
    "\033[31m",
    "\033[33m",
    "\033[0m",
)


def sure_at(text: str) -> float:
    """How sure System 1 must be, as 0.7 or as the masthead shows it, 70%. `/threshold 70` was taken as 7000%: no
    decision was ever that sure, and every move fell back to its default."""
    value = float(text.strip().removesuffix("%"))
    value = value / 100 if value > 1 or text.strip().endswith("%") else value
    if not 0 <= value <= 1:
        raise argparse.ArgumentTypeError(f"{text.strip()} is not between 0 and 1, nor 0% and 100%")
    return value


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="callosum",
        description="System 1 chooses the next action. System 2 writes code, commands and answers.",
        epilog='Start with callosum --doctor, then run callosum in a trusted project or use -p "your task".',
    )
    p.add_argument(
        "--demo", action="store_true", help="run an offline repair with scripted models in a temporary project"
    )
    p.add_argument("--doctor", action="store_true", help="check local setup and required keys without connecting")
    p.add_argument("prompt", nargs="?", help="a first message (the TUI sends it at start)")
    p.add_argument("-p", "--print", dest="headless", metavar="TASK", help="run TASK headless and print the session")
    p.add_argument("--json", action="store_true", help="headless: print every event as a JSON line")
    p.add_argument("--model", "-m", help="System 2, as provider/model (default $CALLOSUM_SYSTEM2 or Claude Sonnet 5.5)")
    p.add_argument("--system1", help="System 1 decision model on the console (default drex-latest)")
    p.add_argument(
        "--threshold", type=sure_at, default=0.5, help="how sure System 1 must be to decide: 0.7 or 70%% (default 0.5)"
    )
    p.add_argument("--effort", help="System 2's reasoning effort (low, medium, high, ...)")
    p.add_argument(
        "--thinking",
        choices=["on", "off"],
        default="on",
        help="System 2's hidden reasoning; off: it reasons in its visible text when a step needs it (faster)",
    )
    p.add_argument("--cwd", type=Path, default=Path.cwd(), help="project folder (default current directory)")
    p.add_argument("--max-steps", type=int, default=120, help="work steps per request (default 120)")
    p.add_argument(
        "--forget-above",
        type=int,
        default=80_000,
        metavar="TOKENS",
        help="past this prompt size System 2's old reasoning and the outputs System 1 judges spent leave its "
        "context (default 80000; 0: never)",
    )
    p.add_argument("--end", choices=["s1", "next", "s2"], default="s1", help=argparse.SUPPRESS)  # experiments
    p.add_argument("--big-steps", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--done-sure", type=float, default=0.9, help=argparse.SUPPRESS)
    p.add_argument(
        "--scout-budget",
        type=int,
        default=3000,
        metavar="CHARS",
        help="System 1 searches the code a request names first and puts up to CHARS of it in System 2's first "
        "message (default 3000; 0: System 2 asks for what it needs with look)",
    )
    p.add_argument("--scout-min-p", type=float, default=0.5, help=argparse.SUPPRESS)  # below 0: the old cut-off
    p.add_argument(
        "--web-search",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="let System 1 search the public web with Tavily (requires TAVILY_API_KEY; one search per request)",
    )
    p.add_argument("--search-sure", type=float, default=0.9, help=argparse.SUPPRESS)  # above 1: always the walk
    p.add_argument(
        "--walk",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="code search by a walk of the project's tree where the keyword search is not sure (60-280 System 1 "
        "asks a walk, and an index in .callosum_code/; on by default); exact and keyword lookups still work with --no-walk. "
        "/s1_caps in the terminal UI",
    )
    p.add_argument("--scout-full", type=int, default=0, help=argparse.SUPPRESS)
    p.add_argument("--scout-pad", type=int, default=0, help=argparse.SUPPRESS)
    p.add_argument("--review", choices=["off", "back", "sure", "gate"], default="off", help=argparse.SUPPRESS)
    p.add_argument(
        "--checks",
        choices=["s2", "s1", "off"],
        default="s2",
        help=(
            "verification after changes. s2 also asks the generator to check its work (default), s1 lets the controller "
            "choose, off disables automatic checks. Local tests execute project code."
        ),
    )
    p.add_argument("--scout-lean", action="store_true", help=argparse.SUPPRESS)  # 16 parts of 20 lines, one ask
    p.add_argument("--py", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--no-gate", action="store_true", help=argparse.SUPPRESS)  # ablations of the rules in code
    p.add_argument("--no-fail-rule", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--no-repeat-block", action="store_true", help=argparse.SUPPRESS)
    p.add_argument(
        "--say",
        action="append",
        default=[],
        metavar="SECONDS:TEXT",
        help="headless: the user writes TEXT this many seconds after the start (repeatable)",
    )
    # Sessions, as pi names them: -c, -r, --session, --no-session
    p.add_argument(
        "-c", "--continue", dest="continue_", action="store_true", help="continue the latest session in this folder"
    )
    p.add_argument(
        "-r",
        "--resume",
        action="store_true",
        help="pick a session to resume (this folder's; Tab lists every folder's); it runs in its own folder",
    )
    p.add_argument(
        "--session",
        metavar="PATH|ID",
        help="resume a session by its journal's path or its id (whole or partly); it runs in its own folder",
    )
    p.add_argument("--no-session", action="store_true", help="keep no journal: the session cannot be resumed")
    p.add_argument("--version", action="version", version=f"callosum {__version__}")
    return p


def journal_path() -> Path:
    folder = sessions.folder()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder / f"{datetime.datetime.now():%Y%m%d-%H%M%S}-{new_id()[:6]}.jsonl"


Resumed = tuple[Path, sessions.State]


def resumed(args: argparse.Namespace) -> Resumed | None:
    """The session `--session` or `--continue` names, loaded; `args` take its folder, and its models where none is
    given. None for a new session, or for `--resume`, whose list the terminal UI shows."""
    chosen = [
        flag
        for flag, on in (("--continue", args.continue_), ("--resume", args.resume), ("--session", args.session))
        if on
    ]
    if len(chosen) > 1 or (chosen and args.no_session):
        raise ConfigError(
            f"{' and '.join([*chosen, *(['--no-session'] if args.no_session else [])])} cannot be combined"
        )
    if args.continue_:
        found = sessions.listed(args.cwd)
        if not found:
            raise ConfigError(f"no session to continue in {args.cwd.resolve()}")
        journal = found[0].journal
    elif args.session:
        try:
            journal = sessions.find(args.session)
        except ValueError as e:
            raise ConfigError(str(e)) from None
    else:
        return None
    return journal, take(args, journal)


def take(args: argparse.Namespace, journal: Path) -> sessions.State:
    try:
        state = sessions.load(journal)
    except ValueError as e:
        raise ConfigError(str(e)) from None
    if not state.cwd.is_dir():
        raise ConfigError(f"session {journal.stem} ran in {state.cwd}, which no longer exists")
    args.cwd, args.model, args.system1 = state.cwd, args.model or state.s2, args.system1 or state.s1
    return state


def build(args: argparse.Namespace, emit, journal: Path | None = None) -> Runtime:
    if getattr(args, "demo", False):
        from callosum.demo import build as build_demo

        return build_demo(args.cwd, emit, interactive=not args.headless)
    if getattr(args, "scout_lean", False):  # experiment: half the scout's System 1 tokens (dev/scout_bench: 68% vs 75%)
        from callosum.abilities.look import scout

        scout.JUDGED, scout.PER_STATE, scout.CARD_LINES, scout.CARD_CHARS = 16, 16, 20, 800
    settings = Settings(
        threshold=args.threshold,
        max_steps=args.max_steps,
        forget_above=args.forget_above,
        end=args.end,
        done_sure=args.done_sure,
        scout_budget=args.scout_budget,
        scout_min_p=None if args.scout_min_p < 0 else args.scout_min_p,
        scout_full=args.scout_full,
        scout_pad=args.scout_pad,
        search_sure=args.search_sure,
        walk=args.walk,
        web_search=args.web_search,
        review=args.review,
        checks=args.checks,
        big_steps=args.big_steps,
        py=args.py,
        finish_gate=not args.no_gate,
        fail_rule=not args.no_fail_rule,
        repeat_block=not args.no_repeat_block,
        user_present=not (getattr(args, "headless", None) and not args.say),  # `-p` alone: nobody is there
    )
    return Runtime(
        system1_from_env(args.system1),
        system2_from_ref(args.model, effort=args.effort, thinking=args.thinking == "on"),
        args.cwd.resolve(),
        settings,
        emit=emit,
        journal=None if getattr(args, "no_session", False) else journal or journal_path(),
    )


class Printer:
    """The headless view: the conversation, System 2's steps and System 1's decisions, one line each."""

    def __init__(self, color: bool) -> None:
        self.color = color
        self.streaming: str | None = None

    def c(self, code: str, text: str) -> str:
        return f"{code}{text}{RESET}" if self.color else text

    def __call__(self, e: dict) -> None:
        t = e["type"]
        out = None
        if t == "demo":
            out = self.c(BOLD, e["text"])
        elif t == "user":
            out = self.c(BOLD, f"you › {e['text']}")
        elif t == "decision":
            probs = " ".join(f"{k} {v:.2f}" for k, v in sorted(e["probabilities"].items(), key=lambda kv: -kv[1]))
            tag = " (fallback)" if e["fallback"] else ""
            out = self.c(MAGENTA, f"  S1 {e['name']:<5} → {e['action']}{tag}  [{probs}] {e['latency_ms']:.0f}ms")
        elif t == "look":
            shown = ", ".join(f"{c['path']}:{c['start']}-{c['end']}" for c in e["shown"]) or e.get("error") or "none"
            who = "for S2" if e["by"] == "s2" else "opened"
            out = self.c(
                MAGENTA, f"  S1 look  → {who}: {shown}  [{e.get('what', '')[:60]}, {e.get('seconds', 0):.1f}s]"
            )
        elif t == "scout":
            shown = (
                ", ".join(f"{c['path']}:{c['start']} ({c['p']:.2f})" for c in e["shown"]) or e.get("error") or "none"
            )
            out = self.c(
                MAGENTA, f"  S1 read  → {shown}  [{e.get('judged', 0)} parts judged, {e.get('seconds', 0):.1f}s]"
            )
        elif t == "forget":
            out = self.c(
                MAGENTA,
                f"  S1 forgot → {e['put_away']} of {e['judged']} old outputs ({e['chars']:,} characters) and the "
                f"reasoning of {e['reasoning_steps']} steps, at {e['prompt_tokens']:,} tokens  [{e['seconds']:.1f}s]",
            )
        elif t == "doc_scout":
            shown = (
                ", ".join(f"{c['path']}{f' p{c["page"]}' if c.get('page') else ''} ({c['p']:.2f})" for c in e["shown"])
                or e.get("error")
                or "none"
            )
            out = self.c(
                MAGENTA,
                f"  S1 docs{'+' if e.get('again') else ' '} → {shown}  "
                f"[{e.get('judged', 0)} passages judged, {e.get('seconds', 0):.1f}s]",
            )
        elif t in ("index_start", "index_done"):
            out = self.c(DIM, f"  index: {e.get('folder') or e.get('killed') or e.get('line')}")
        elif t == "indexing" and (e.get("finished") or e.get("error")):
            done = f"{e.get('total')} files, {e.get('read')} read, {(e.get('duration_ms') or 0) / 1000:.1f}s"
            out = self.c(DIM, f"  code index: {e.get('error') or done}")
        elif t == "search":  # the places themselves are on the look line that follows
            found = f"{len(e.get('shown', []))} places opened, {e.get('also', 0)} named"
            cost = f"{e.get('asks', 0)} asks, ${e.get('cost_usd', 0):.4f}, {e.get('seconds', 0):.1f}s"
            how = "find" if e.get("tier") == "keywords" else "walk"  # the cheap search stood in for the walk
            out = self.c(MAGENTA, f"  S1 {how}  → {e.get('error') or found}  [{cost}]")
        elif t == "s2_done" and e["kind"] in ("edit", "run", "answer", "last") and e["calls"] and e["text"].strip():
            out = self.c(CYAN, f"  S2 {e['kind']}: {e['text'].strip()[:300]}")
        elif t == "tool_start":
            out = self.c(
                DIM,
                f"     #{e['number']} {e['name']} {e['summary'][:140]}"
                + (" [held]" if e["held"] else "")
                + (" [System 1's own]" if e.get("own") else ""),
            )
        elif t == "tool_done":
            mark = {"done": "✓" if e["ok"] else "✗", "killed": "■ killed", "refused": "⊘ held"}[e["status"]]
            out = self.c(DIM, f"     {mark} {e['elapsed']:.1f}s")
        elif t == "tool_detached":
            out = self.c(YELLOW, f"     ↷ #{e['number']} moved to the background")
        elif t == "agent":
            out = self.c(
                GREEN if e["kind"] != "error" else RED,
                f"agent ({e['kind']}{', System 1' if e.get('status') or e.get('receipt') else ''}) › {e['text'].strip()}",
            )
        elif t == "s2_cancelled":
            out = self.c(YELLOW, "  S2 generation cancelled")
        elif t == "error":
            out = self.c(RED, f"error: {e['text']}")
        elif t == "s1_error":
            out = self.c(RED, f"  {e['text']}")
        elif t == "finished":
            r = e.get("this_request", e)
            # asks run side by side (a walk is 60-280 of them): their sum read "S1 149 asks 187.3s" in a 16 s run
            each = f", {r['s1_ms'] / r['s1_asks'] / 1000:.1f}s each" if r["s1_asks"] else ""
            s1 = f"S1 {r['s1_asks']} asks{each}"
            out = self.c(
                DIM,
                f"── {'stopped' if e['stopped'] else 'finished'} in {e['elapsed']:.1f}s: {e['steps']} "
                f"steps, S2 {r['s2_calls']} calls ${r['s2_cost_usd']:.4f}, {s1}, moves {r['moves']}",
            )
        if out:
            print(out, flush=True)


PIPED_CHARS = 100_000  # shortcut: longer input is cut, not kept in a file System 2 could search; upgrade if logs come


def with_piped(task: str, stdin: TextIO | None = None, wait_s: float = 3.0) -> str:
    """Append piped input, bounded in both time and memory even when its writer never closes the pipe."""
    stdin = sys.stdin if stdin is None else stdin
    text, cut = "", ""
    try:
        if stdin is None or stdin.isatty():
            return task
        decoder = codecs.getincrementaldecoder(stdin.encoding or "utf-8")(errors="replace")
        deadline = time.monotonic() + wait_s
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([stdin], [], [], remaining)[0]:
                if not text:
                    print(
                        f"callosum: nothing came on stdin in {wait_s:g}s; the task goes on without it", file=sys.stderr
                    )
                    return task
                text += decoder.decode(b"", final=True)
                cut = f"\n[stdin cut after {wait_s:g}s before EOF]"
                break
            chunk = os.read(stdin.fileno(), 8192)
            text += decoder.decode(chunk, final=not chunk)
            if len(text) > PIPED_CHARS:
                cut = f"\n[stdin cut at {PIPED_CHARS:,} characters]"
                break
            if not chunk:
                break
    except (OSError, ValueError):  # a closed stdin
        return task
    if cut:
        print(f"callosum: {cut.strip()}", file=sys.stderr)
    if not text.strip():
        return task
    return f"{task}\n\n{text[:PIPED_CHARS].rstrip()}{cut}"


async def headless(args: argparse.Namespace, picked: Resumed | None = None) -> int:
    show = (
        (lambda e: print(json.dumps(e, default=str), flush=True))
        if args.json
        else Printer(sys.stdout.isatty() and not os.getenv("NO_COLOR"))
    )
    unread = asyncio.Event()
    failed = False

    def emit(event: dict) -> None:
        nonlocal failed  # System 2 or the session failed: a script running `callosum -p` should know (exit 1)
        failed = (
            failed
            or event.get("limit_reached", False)
            or event.get("type") == "error"
            or (event.get("type"), event.get("kind")) == ("agent", "error")
        )
        # `callosum --json -p ... | head -1`: the reader closes the pipe and the next print raises. Raised inside the
        # runtime's loop it ended the loop, and the run waited for good. Nobody reads the run any more: it stops.
        if not unread.is_set():
            try:
                show(event)
            except OSError:
                unread.set()

    if getattr(args, "demo", False):
        from callosum.demo import TITLE

        emit({"type": "demo", "text": TITLE})
    runtime = build(args, emit, picked[0] if picked else None)
    if picked:
        runtime.resume(picked[1], picked[0])
    runtime.start()
    runtime.say(args.headless)

    async def later(seconds: float, text: str) -> None:
        await asyncio.sleep(seconds)
        runtime.say(text)

    async def work() -> None:
        await asyncio.gather(*(later(float(s), text) for s, _, text in (item.partition(":") for item in args.say)))
        await runtime.wait_idle()

    run, left = asyncio.create_task(work()), asyncio.create_task(unread.wait())
    try:
        await asyncio.wait({run, left}, return_when=asyncio.FIRST_COMPLETED)
    finally:
        left.cancel()
        run.cancel()
        await asyncio.gather(run, left, return_exceptions=True)
        await runtime.close()
    if not unread.is_set():
        run.result()  # an error in the run is raised here, as before
        return 1 if failed else 0
    devnull = os.open(os.devnull, os.O_WRONLY)  # Python flushes stdout as it exits, and would report the pipe again
    os.dup2(devnull, sys.stdout.fileno())
    os.close(devnull)
    return 141  # what a shell reports for a process that a closed pipe ended


RELOAD_ENV = "CALLOSUM_TUI_RELOAD"
"""Set for the process /reload starts: the picks to open on, as JSON. Read once, and not passed on to tools."""


def validate(args: argparse.Namespace) -> None:
    if args.max_steps < 1 or args.scout_budget < 0 or args.forget_above < 0:
        raise ConfigError("--max-steps must be positive. --scout-budget and --forget-above cannot be negative.")
    if args.headless is not None and (not args.headless.strip() or args.prompt is not None):
        raise ConfigError("Give -p one nonempty task, without a separate prompt.")
    if args.doctor and (args.headless or args.prompt or args.continue_ or args.resume or args.session):
        raise ConfigError("--doctor checks configuration only. Omit the task and session options.")
    if args.demo and (
        args.doctor or args.headless or args.prompt or args.continue_ or args.resume or args.session or args.say
    ):
        raise ConfigError("--demo runs its own offline example. Omit other tasks, sessions and setup checks.")
    if ((args.json and not (args.doctor or args.demo)) or args.say) and not args.headless:
        raise ConfigError("--json and --say need a task with -p. --doctor also accepts --json.")
    for item in args.say:
        delay, _, text = item.partition(":")
        try:
            seconds = float(delay)
        except ValueError:
            seconds = -1
        if not math.isfinite(seconds) or seconds < 0 or not text.strip():
            raise ConfigError("--say expects SECONDS:TEXT with a nonnegative delay and a message.")


def main() -> None:
    args = parser().parse_args()
    if args.demo:
        from callosum.demo import TASK, project

        try:
            validate(args)
        except ConfigError as e:
            parser().error(str(e))
        if args.json or not (sys.stdin.isatty() and sys.stdout.isatty()):
            args.headless = TASK
        else:
            args.prompt = TASK
        while True:
            with project() as folder:
                args.cwd, args.no_session = folder, True
                if not run(args, {}):
                    return
    try:
        picks = json.loads(os.environ.pop(RELOAD_ENV, None) or "{}")
        if not isinstance(picks, dict):
            raise ValueError
    except ValueError:
        print("callosum: ignoring invalid reload settings", file=sys.stderr)
        picks = {}
    if picks:  # restarted by /reload: its session and the picks made before it, and no first message sent again
        args.prompt, args.continue_, args.resume, args.session = None, False, False, picks.get("session")
        for flag, pick in (
            ("model", "system2"),
            ("effort", "effort"),
            ("system1", "system1"),
            ("threshold", "threshold"),
            ("walk", "walk"),
            ("web_search", "web_search"),
        ):
            if picks.get(pick) is not None:
                setattr(args, flag, picks[pick])
    run(args, picks)


def run(args: argparse.Namespace, picks: dict) -> bool | None:
    try:
        if not args.demo:
            validate(args)
        if args.doctor:
            from callosum.doctor import report

            sys.exit(report(args.cwd, args.system1, args.model, args.web_search, as_json=args.json))
        picked = resumed(args)
        if not args.cwd.is_dir() or not os.access(args.cwd, os.R_OK | os.X_OK):
            raise ConfigError(f"Cannot open {args.cwd}. Use --cwd with an existing directory.")
        if args.headless:
            if args.resume:
                raise ConfigError(
                    "-p takes --session PATH|ID or --continue; --resume lists sessions in the terminal UI"
                )
            if not args.demo:
                args.headless = with_piped(args.headless)
            sys.exit(asyncio.run(headless(args, picked)))
        runtime = build(args, None, picked[0] if picked else None)
        if picked:
            runtime.resume(picked[1], picked[0])
    except KeyboardInterrupt:
        sys.exit(130)
    except ConfigError as e:
        print(f"callosum: {e}\nRun callosum --doctor to check your setup.", file=sys.stderr)
        sys.exit(2)
    from callosum.tui.app import CallosumApp

    app = CallosumApp(args, runtime, resumed=picked[1] if picked else None)
    if picks.get("theme"):
        app.theme = picks["theme"]
    app.run()
    if args.demo:
        return app.replay_demo
    if app.reloading is not None:
        # The same interpreter and command line, so an editable install or a reinstall runs its new code.
        os.execve(sys.executable, sys.orig_argv, {**os.environ, RELOAD_ENV: json.dumps(app.reloading)})
    for job in app.left:  # a server the user asked to leave running: it does not outlive the session
        print(f"Stopped what still ran in the background: {job}")
    # as intern does on quit: how to come back to this session
    if (journal := app.rt.journal_path) is not None and sessions.state_path(journal).is_file():
        print(f"Resume this session with: callosum --session {journal.stem}")
