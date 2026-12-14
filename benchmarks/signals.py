"""Count controller decisions, context changes and explicit pi package paths in a single event stream."""

import json
import re
import sys
from collections.abc import Iterable

PACKAGE = re.compile(r"[/\\]node_modules[/\\]@earendil-works[/\\]pi-[a-zA-Z0-9_-]+")


def control(events: Iterable[dict], pi: bool) -> dict:
    pending = 0
    totals = dict(
        edit_cues=0,
        off_cue=0,
        off_edit=0,
        pi_package=0,
        pi_cache_warm=0,
        compactions=0,
        removed_chars=0,
        removed_steps=0,
        next_prompts=0,
        before_input=0,
        after_input=0,
        after_cached=0,
        after_written=0,
    )
    for event in events:
        kind = event.get("type")
        if pi:
            if kind == "entry_appended" and event.get("entry", {}).get("kind") == "cache_warm":
                totals["pi_cache_warm"] += 1
            if kind in ("tool_start", "tool_execution_start"):
                arguments = event.get("args") or {}
                text = event.get("summary") or arguments.get("command") or arguments.get("path")
                if isinstance(text, str) and PACKAGE.search(text):
                    totals["pi_package"] = 1
            continue
        if kind == "s2_start" and event.get("kind") == "edit":
            totals["edit_cues"] += 1
        if kind == "decision" and event.get("name") == "cue" and event.get("action") == "off":
            totals["off_cue"] += 1
            totals["off_edit"] += int(event["moment"].endswith(": edit"))
        if kind == "forget":
            pending = event["prompt_tokens"]
            totals["compactions"] += 1
            totals["removed_chars"] += event["chars"]
            totals["removed_steps"] += event["reasoning_steps"]
        if pending and kind == "s2_done":
            usage = event.get("usage") or {}
            if usage.get("input_tokens", 0):
                totals["next_prompts"] += 1
                totals["before_input"] += pending
                totals["after_input"] += usage["input_tokens"]
                totals["after_cached"] += usage.get("cache_read_tokens", 0)
                totals["after_written"] += usage.get("cache_write_tokens", 0)
            pending = 0
    return totals


if __name__ == "__main__":
    print(json.dumps(control(map(json.loads, sys.stdin), "--pi" in sys.argv)))
