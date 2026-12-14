"""check_notes_lines.py <original repo> <file> attendee <name> | action <word>...: the notes keep every original
line in order; `attendee`: the Attendees line also names <name>; `action`: one new line under Action items holds
every <word> (any case)."""

import subprocess
import sys
from pathlib import Path

orig, f, kind, *words = sys.argv[1:]
old, new = Path(f"{orig}/{f}").read_text().splitlines(), Path(f).read_text().splitlines()
if kind == "attendee":
    assert len(new) == len(old), new
    for a, b in zip(old, new, strict=False):
        if a.startswith("Attendees:"):
            names = {n.strip().rstrip(".") for n in b.split(":", 1)[1].replace(" and ", ",").split(",")}
            assert names >= {n.strip() for n in a.split(":", 1)[1].split(",")} | {words[0]}, b
        else:
            assert a == b, (a, b)
else:
    it = iter(new)
    assert all(any(line == n for n in it) for line in old), "an original line was lost or moved"
    added = [n for n in new if n not in old and n.strip()]
    assert len(added) == 1 and all(w.lower() in added[0].lower() for w in words), added
    assert new.index(added[0]) > new.index("## Action items"), "not under Action items"
sys.exit(subprocess.call([sys.executable, sys.argv[0].replace("check_notes_lines", "same_except"), orig, f]))
