import subprocess
import sys
from pathlib import Path

f = "notes/2026-10-30_ops_meeting.md"
text = Path(f).read_text()
orig = Path(sys.argv[1] + "/" + f).read_text()
actions = text.split("## Action items", 1)[1]
new = [line for line in actions.splitlines() if line.strip() and line not in orig.splitlines()]
assert any("dana" in line.lower() and "brightline" in line.lower() for line in new), new
assert all(line in text.splitlines() for line in orig.splitlines() if line.strip()), "lost a line"
sys.exit(subprocess.call([sys.executable, sys.argv[0].replace("check_notes", "same_except"), sys.argv[1], f]))
