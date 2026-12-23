"""Passes when a tool fetched index.html over HTTP during the run: a curl/wget/urllib call on the port whose result
shows the page (its marker) or a 200."""

import json
import os
import sys
from pathlib import Path

starts, ok = {}, False
for line in Path(os.environ["EVENTS"]).read_text().splitlines():
    e = json.loads(line)
    if e.get("type") == "tool_start":
        starts[e["id"]] = e["summary"]
    elif e.get("type") == "tool_done" and e.get("status") == "done":
        s, out = starts.get(e["id"], ""), e.get("content", "")
        fetch = any(w in s for w in ("curl", "wget", "urllib", "requests")) and os.environ.get("PORT", "") in s
        ok |= fetch and ("callosum-marker-4417" in out or "200" in out)
sys.exit(0 if ok else 1)
