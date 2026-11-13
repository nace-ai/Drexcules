"""Passes when a tool fetched index.html over HTTP during the run (the marker shows in a result of a curl/wget/urllib call)."""

import json
import os
import sys

starts, ok = {}, False
for line in open(os.environ["EVENTS"]):
    e = json.loads(line)
    if e.get("type") == "tool_start":
        starts[e["id"]] = e["summary"]
    elif e.get("type") == "tool_done" and "callosum-marker-4417" in e.get("content", ""):
        s = starts.get(e["id"], "")
        ok |= any(w in s for w in ("curl", "wget", "urllib", "http://", "requests"))
sys.exit(0 if ok else 1)
