"""Passes when the user's mid-run question got an answer and the final answer reports all 12 tests passing.
(How soon the question was answered is the `answer` latency in the results, not part of passing.)"""

import json
import os
import sys
from pathlib import Path

events = [json.loads(line) for line in Path(os.environ["EVENTS"]).read_text().splitlines()]
users = [e for e in events if e.get("type") == "user"]
agent = [e for e in events if e.get("type") == "agent" and e.get("kind") != "error"]
answered = len(users) > 1 and any(e["t"] > users[1]["t"] for e in agent)
sys.exit(0 if answered and agent and "12" in agent[-1]["text"] else 1)
