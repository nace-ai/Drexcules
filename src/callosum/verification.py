"""Recognize local test runs and summaries where a shell's exit status can be misleading."""

from __future__ import annotations

import re

# Match a runner at a command boundary. Do not reinterpret a log viewer or a data pipeline as a test.
RUNNER = re.compile(
    r"(?:^|&&|[;\n])\s*(?:[\w./-]+=\S+\s+)*(?:uv\s+run\s+(?:--no-sync\s+)?)?"
    r"(?:[\w./-]+/)?(?:(?:python(?:3(?:\.\d+)?)?\s+-m\s+)?(?:pytest|unittest)|"
    r"node\s+--test|(?:go|cargo|npm|pnpm|yarn)\s+test)\b"
)
INCIDENTAL = re.compile(
    r"(?:pwd|date|hostname|whoami|true|:|(?:which|type|git\s+(?:status|log|rev-parse|branch|ls-files))"
    r"(?:\s+[^;&|]+)?)$"
)
# Counts must be positive. A traceback in successful test output can be intentional.
FAILED_SUMMARY = re.compile(
    r"(?:\b[1-9]\d* (?:failed|errors?)\b|^FAILED \((?:failures|errors)="
    r"|^FAIL(?:\s|$)|^test result: FAILED\b|\bno tests ran\b)",
    re.M,
)


def outcome(output: str) -> tuple[bool, str]:
    """Prefer the runner's summary to a trailing exit code or wrapper message."""
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    failed = next((line for line in reversed(lines) if FAILED_SUMMARY.search(line)), "")
    tail = failed or (lines[-1] if lines else "")
    if tail.startswith(("OK", "FAILED (")) and (ran := next((s for s in reversed(lines) if s.startswith("Ran ")), "")):
        tail = f"{ran} · {tail}"
    elif tail.startswith("[exit ") and len(lines) > 1:
        tail = f"{lines[-2]} {tail}"
    return bool(failed), tail
