"""Probe the client built by a completed add_flag task in its isolated grading environment."""

import json
import os
import sys
from pathlib import Path


def observe():
    # The task edits a historical project called callosum. Import that checkout, even if
    # another harness is installed in the worker's environment.
    source = Path.cwd() / "src"
    sys.path.insert(0, str(source))
    os.environ.update(DREX_API_KEY="dummy", ANTHROPIC_API_KEY="dummy", OPENROUTER_API_KEY="dummy")
    from callosum import cli

    if not Path(cli.__file__).resolve().is_relative_to(source):
        raise RuntimeError("Loaded the wrong checkout")
    observed = []
    for flags in ([], ["--system1-timeout", "3"], ["--system1-timeout", "2.5"]):
        try:
            args = cli.parser().parse_args(["-m", "anthropic/claude-sonnet-4-5", "-p", "test", *flags])
            observed.append(cli.build(args, None).s1.timeout_s)
        except (Exception, SystemExit) as exc:
            observed.append(type(exc).__name__)
    return observed


if __name__ == "__main__":
    values = observe()
    print(json.dumps(values))
    sys.exit(0 if values == [6.0, 3.0, 2.5] else 1)
