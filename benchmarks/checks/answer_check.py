"""Passes when the final answer contains, for every argument, one of its |-separated alternatives (any case)."""

import json
import os
import sys
from pathlib import Path

events = [json.loads(line) for line in Path(os.environ["EVENTS"]).read_text().splitlines() if line.startswith("{")]
agent = [e for e in events if e.get("type") == "agent" and e.get("kind") != "error"]
text = (agent[-1]["text"] if agent else "").lower()
missing = [arg for arg in sys.argv[1:] if not any(alt.lower() in text for alt in arg.split("|"))]
print("missing:", missing) if missing else None
sys.exit(1 if missing or not agent else 0)
