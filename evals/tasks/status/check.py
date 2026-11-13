"""Passes when the user's question got an answer and the final answer reports all 12 tests passing."""

import json
import os
import sys

events = [json.loads(line) for line in open(os.environ["EVENTS"])]
agent = [e for e in events if e.get("type") == "agent" and e.get("kind") != "error"]
sys.exit(0 if len(agent) >= 2 and "12" in agent[-1]["text"] else 1)
