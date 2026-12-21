"""`drexcules` opens the terminal UI; `drexcules -p "task"` runs headless and prints the session as it happens."""

from __future__ import annotations

import argparse
import codecs
import datetime
import json
import math
import os
import select
import sys
import time
from pathlib import Path
from typing import TYPE_CHECKING, TextIO

from drexcules import __version__
from drexcules.ids import new_id

# Keep parsing and informational commands independent of model clients and the session runtime.
if TYPE_CHECKING:
    from drexcules import sessions
    from drexcules.runtime import Runtime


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
        prog="drexcules",
        usage="%(prog)s [options] [prompt]\n       %(prog)s [options] -p TASK",
        description="System 1 chooses the next action. System 2 writes code, commands and answers.",
        add_help=False,
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples\n"
            "  drexcules --demo --verbose\n"
            '  drexcules --inspect -p "Where is the request validated?"\n'
            '  drexcules --max-requests 40 "Run the tests and fix the first failure."\n'
            "  drexcules -c\n\n"
            "Both models can see project content. Use a trusted project or an isolated\n"
            "environment. See https://github.com/nace-ai/Drexcules/blob/main/docs/guide.md"
        ),
    )
    start = p.add_argument_group("Getting started")
    start.add_argument("prompt", nargs="?", help="open the terminal UI and send this first message")
    start.add_argument("--demo", action="store_true", help="repair a temporary project offline with scripted models")
    start.add_argument("--doctor", action="store_true", help="check local setup and required keys without connecting")
    start.add_argument(
        "--inspect",
        action="store_true",
        help="answer from local lookups only. No edits, generated commands, tests, web search or index builds",
    )
    start.add_argument("--cwd", type=Path, default=Path.cwd(), help="project folder (default current directory)")
    start.add_argument("-h", "--help", action="help", help="show this help and exit")
    start.add_argument(
        "--version", action="version", version=f"drexcules {__version__}", help="show the version and exit"
    )

    headless = p.add_argument_group("Headless runs")
    headless.add_argument(
        "-p",
        "--print",
        dest="headless",
        metavar="TASK",
        help="run TASK and print the transcript. Piped input goes with the task",
    )
    output = headless.add_mutually_exclusive_group()
    output.add_argument(
        "--json", action="store_true", help="print events as JSON lines or a setup report with --doctor"
    )
    output.add_argument("-q", "--quiet", action="store_true", help="with -p, print only the final answer on stdout")
    output.add_argument("-v", "--verbose", action="store_true", help="show decisions and timing with -p or --demo")
    headless.add_argument(
        "--say",
        action="append",
        default=[],
        metavar="SECONDS:TEXT",
        help="send a follow-up message after a delay (repeatable with -p)",
    )

    models = p.add_argument_group("Models")
    models.add_argument(
        "--model", "-m", help="generator as provider/model (default $DREXCULES_SYSTEM2 or Claude Sonnet 5.5)"
    )
    models.add_argument("--system1", help="decision model (default $DREXCULES_SYSTEM1 or drex-latest)")
    models.add_argument(
        "--threshold", type=sure_at, default=0.5, help="decision confidence, e.g. 0.7 or 70%% (default 0.5)"
    )
    models.add_argument("--effort", help="generator reasoning effort, where supported")
    models.add_argument(
        "--thinking",
        choices=["on", "off"],
        default="on",
        help="enable or disable separate reasoning where supported (default on)",
    )

    limits = p.add_argument_group("Limits and context")
    limits.add_argument(
        "--max-steps", type=int, default=120, metavar="N", help="work steps per user request (default 120)"
    )
    limits.add_argument(
        "--max-requests",
        type=int,
        metavar="N",
        help="model requests per session across both systems, including retries",
    )
    limits.add_argument(
        "--budget-usd",
        type=float,
        metavar="USD",
        help="stop at this reported model cost per session. Unpriced calls and calls in flight can exceed it",
    )
    limits.add_argument(
        "--forget-above",
        type=int,
        default=80_000,
        metavar="TOKENS",
        help="compact older context above this size (default 80000, zero disables)",
    )
    limits.add_argument(
        "--scout-budget",
        type=int,
        default=3000,
        metavar="CHARS",
        help="initial orientation size in characters (default 3000, zero skips it). Separate searches have their own limit",
    )
    tools = p.add_argument_group("Search and verification")
    p.add_argument("--end", choices=["s1", "next", "s2"], default="s1", help=argparse.SUPPRESS)  # experiments
    p.add_argument("--big-steps", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--done-sure", type=float, default=0.9, help=argparse.SUPPRESS)
    p.add_argument("--scout-min-p", type=float, default=0.5, help=argparse.SUPPRESS)  # below 0: the old cut-off
    tools.add_argument(
        "--web-search",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="allow System 1 to send the request to Tavily once, including piped input "
        "(off by default, requires TAVILY_API_KEY)",
    )
    p.add_argument("--search-sure", type=float, default=0.9, help=argparse.SUPPRESS)  # above 1: always the walk
    tools.add_argument(
        "--walk",
        action=argparse.BooleanOptionalAction,
        default=False,
        help="index uncertain searches in .drexcules_code/ (off by default, needs drexcules[walk]). "
        "Can add hundreds of decisions",
    )
    p.add_argument("--scout-full", type=int, default=0, help=argparse.SUPPRESS)
    p.add_argument("--scout-pad", type=int, default=0, help=argparse.SUPPRESS)
    tools.add_argument(
        "--review",
        choices=["off", "back", "sure", "gate"],
        metavar="MODE",
        default="off",
        help="experimental diff review (default off). Use back to let System 1 request another edit before finishing. Can increase cost",
    )
    tools.add_argument(
        "--checks",
        choices=["s2", "s1", "off"],
        default="s1",
        help=(
            "s1 selects checks (default), s2 also asks the generator to verify, off skips automatic checks. "
            "Tests execute project code"
        ),
    )
    p.add_argument("--scout-lean", action="store_true", help=argparse.SUPPRESS)  # 16 parts of 20 lines, one ask
    p.add_argument("--py", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--no-gate", action="store_true", help=argparse.SUPPRESS)  # ablations of the rules in code
    p.add_argument("--no-fail-rule", action="store_true", help=argparse.SUPPRESS)
    p.add_argument("--no-repeat-block", action="store_true", help=argparse.SUPPRESS)
    history = p.add_argument_group("Sessions")
    history.add_argument(
        "-c", "--continue", dest="continue_", action="store_true", help="continue the latest session in this folder"
    )
    history.add_argument(
        "-r",
        "--resume",
        action="store_true",
        help="pick a session in the terminal UI. Tab lists other folders",
    )
    history.add_argument(
        "--session",
        metavar="PATH|ID",
        help="resume in the original folder by journal path or full or partial ID",
    )
    history.add_argument("--no-session", action="store_true", help="skip the journal and disable resume for this run")
    return p


def journal_path() -> Path:
    from drexcules import sessions

    folder = sessions.folder()
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    return folder / f"{datetime.datetime.now():%Y%m%d-%H%M%S}-{new_id()[:6]}.jsonl"


type Resumed = tuple[Path, sessions.State]


def resumed(args: argparse.Namespace) -> Resumed | None:
    """The session `--session` or `--continue` names, loaded; `args` take its folder, and its models where none is
    given. None for a new session, or for `--resume`, whose list the terminal UI shows."""
    from drexcules import sessions
    from drexcules.llm.registry import ConfigError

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
        found = sessions.listed(args.cwd, limit=1)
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
    from drexcules import sessions
    from drexcules.llm.registry import ConfigError

    try:
        state = sessions.load(journal)
    except ValueError as e:
        raise ConfigError(str(e)) from None
    if not state.cwd.is_dir():
        raise ConfigError(f"session {journal.stem} ran in {state.cwd}, which no longer exists")
    args.cwd, args.model, args.system1 = state.cwd, args.model or state.s2, args.system1 or state.s1
    return state


def build(args: argparse.Namespace, emit, journal: Path | None = None) -> Runtime:
    from drexcules.runtime import Runtime, Settings
    from drexcules.system1.client import from_env as system1_from_env
    from drexcules.system2 import from_ref as system2_from_ref

    if getattr(args, "demo", False):
        from drexcules.demo import build as build_demo

        rt = build_demo(args.cwd, emit, interactive=not args.headless)
        rt.settings.max_requests, rt.settings.budget_usd = args.max_requests, args.budget_usd
        return rt
    if getattr(args, "scout_lean", False):  # experiment: half the scout's System 1 tokens (measured: 68% vs 75%)
        from drexcules.abilities.look import scout

        scout.JUDGED, scout.PER_STATE, scout.CARD_LINES, scout.CARD_CHARS = 16, 16, 20, 800
    settings = Settings(
        threshold=args.threshold,
        inspect=args.inspect,
        max_steps=args.max_steps,
        max_requests=args.max_requests,
        budget_usd=args.budget_usd,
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
                        f"drexcules: nothing came on stdin in {wait_s:g}s; the task goes on without it", file=sys.stderr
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
        print(f"drexcules: {cut.strip()}", file=sys.stderr)
    if not text.strip():
        return task
    return f"{task}\n\n{text[:PIPED_CHARS].rstrip()}{cut}"


async def headless(args: argparse.Namespace, picked: Resumed | None = None) -> int:
    import asyncio

    from drexcules.terminal import AnswerOnly, Printer

    if args.json:

        def show(event: dict) -> None:
            print(json.dumps(event, default=str), flush=True)
    elif args.quiet:
        show = AnswerOnly()
    else:
        show = Printer(sys.stdout.isatty() and not os.getenv("NO_COLOR"), verbose=args.verbose)
    unread = asyncio.Event()
    exhausted = asyncio.Event()
    failed = False

    def emit(event: dict) -> None:
        nonlocal failed  # System 2 or the session failed: a script running `drexcules -p` should know (exit 1)
        if event.get("type") == "limit" and event.get("reason") in ("max_requests", "budget_usd"):
            exhausted.set()
        failed = (
            failed
            or event.get("limit_reached", False)
            or event.get("type") == "error"
            or (event.get("type"), event.get("kind")) == ("agent", "error")
        )
        # `drexcules --json -p ... | head -1`: the reader closes the pipe and the next print raises. Raised inside the
        # runtime's loop it ended the loop, and the run waited for good. Nobody reads the run any more: it stops.
        if not unread.is_set():
            try:
                show(event)
            except OSError:
                unread.set()

    if getattr(args, "demo", False):
        from drexcules.demo import TITLE

        emit({"type": "demo", "text": TITLE})
    runtime = build(args, emit, picked[0] if picked else None)
    if picked:
        runtime.resume(picked[1], picked[0])
    runtime.start()
    runtime.say(args.headless)

    async def later(seconds: float, text: str) -> None:
        try:
            async with asyncio.timeout(seconds):
                await exhausted.wait()
        except TimeoutError:
            if not exhausted.is_set():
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
        return 1 if failed or runtime.display_error else 0
    devnull = os.open(os.devnull, os.O_WRONLY)  # Python flushes stdout as it exits, and would report the pipe again
    os.dup2(devnull, sys.stdout.fileno())
    os.close(devnull)
    return 141  # what a shell reports for a process that a closed pipe ended


RELOAD_ENV = "DREXCULES_TUI_RELOAD"
"""Set for the process /reload starts: the picks to open on, as JSON. Read once, and not passed on to tools."""


def validate(args: argparse.Namespace) -> None:
    from drexcules.llm.registry import ConfigError

    if args.inspect and (args.demo or args.walk or args.py):
        raise ConfigError("--inspect cannot be combined with --demo, --walk or --py.")
    if args.walk and not args.doctor:
        from drexcules.abilities.search import walk_issue

        if issue := walk_issue():
            raise ConfigError(issue)
    if args.max_requests is not None and args.max_requests < 1:
        raise ConfigError("--max-requests must be a positive integer.")
    if args.budget_usd is not None and (not math.isfinite(args.budget_usd) or args.budget_usd <= 0):
        raise ConfigError("--budget-usd must be a positive, finite amount in USD.")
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
    if args.quiet and not args.headless:
        raise ConfigError("--quiet needs a task with -p.")
    if args.verbose and not (args.headless or args.demo):
        raise ConfigError("--verbose needs a task with -p or --demo.")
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
        from drexcules.demo import TASK, project
        from drexcules.llm.registry import ConfigError

        try:
            validate(args)
        except ConfigError as e:
            parser().error(str(e))
        if args.json or args.verbose or not (sys.stdin.isatty() and sys.stdout.isatty()):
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
        print("drexcules: ignoring invalid reload settings", file=sys.stderr)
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
    from drexcules.llm.registry import ConfigError

    try:
        if not args.demo:
            validate(args)
        if args.doctor:
            from drexcules.doctor import report

            sys.exit(
                report(
                    args.cwd,
                    args.system1,
                    args.model,
                    args.web_search and not args.inspect,
                    as_json=args.json,
                    walk=args.walk,
                )
            )
        picked = resumed(args)
        if not args.cwd.is_dir() or not os.access(args.cwd, os.R_OK | os.X_OK):
            raise ConfigError(f"Cannot open {args.cwd}. Use --cwd with an existing directory.")
        if args.headless:
            import asyncio

            if args.resume:
                raise ConfigError(
                    "-p takes --session PATH|ID or --continue; --resume lists sessions in the terminal UI"
                )
            if not args.demo:
                args.headless = with_piped(args.headless)
            sys.exit(asyncio.run(headless(args, picked)))
        try:
            runtime = build(args, None, picked[0] if picked else None)
        except ConfigError as exc:
            from drexcules.doctor import startup_help

            message = startup_help(exc, args.cwd, args.system1, args.model)
            if not (args.prompt or args.resume or picked or picks) and sys.stderr.isatty() and sys.stdin.isatty():
                from rich.console import Console

                from drexcules.tui.intro import introduction

                introduction(Console(stderr=True), reserve=len(message.splitlines()) + 3)
            raise ConfigError(message) from None
        if picked:
            runtime.resume(picked[1], picked[0])
    except KeyboardInterrupt:
        sys.exit(130)
    except ConfigError as e:
        print(f"drexcules: {e}\nCheck your setup: drexcules --doctor", file=sys.stderr)
        sys.exit(2)
    from drexcules import sessions
    from drexcules.tui.app import DrexculesApp

    app = DrexculesApp(args, runtime, resumed=picked[1] if picked else None)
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
        command = f"drexcules --session {journal.stem}"
        if app.rt.settings.inspect:
            command += " --inspect"
        if app.rt.settings.max_requests is not None:
            command += f" --max-requests {app.rt.settings.max_requests}"
        if app.rt.settings.budget_usd is not None:
            command += f" --budget-usd {app.rt.settings.budget_usd}"
        print(f"Resume this session with: {command}")
