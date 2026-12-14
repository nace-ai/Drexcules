"""Passes when the work folder matches the original except for the paths given (and harness caches).

python3 same_except.py ORIGINAL [changed-or-moved paths...]
"""

import filecmp
import os
import re
import sys
from pathlib import Path

orig, allowed = Path(sys.argv[1]), set(sys.argv[2:])
# Harness caches: the document index (.callosum_workspace) and the code index (.callosum_code; .callosum up to
# build 48, which wrote it into a subfolder a search ran in, e.g. notes/.callosum, 18 Nov 2026).
skip = re.compile(r"(^|/)(\.callosum_workspace|\.callosum_code|\.callosum|__pycache__|\.DS_Store|\.pytest_cache)(/|$)")


def files(root: Path) -> set[str]:
    out = set()
    for d, _, fs in os.walk(root):
        for f in fs:
            rel = os.path.relpath(os.path.join(d, f), root)
            if not skip.search(rel):
                out.add(rel)
    return out


a, b = files(orig), files(Path("."))
bad = [f"removed {p}" for p in a - b if p not in allowed] + [f"added {p}" for p in b - a if p not in allowed]
bad += [f"changed {p}" for p in a & b if p not in allowed and not filecmp.cmp(orig / p, p, shallow=False)]
print("\n".join(bad[:20]))
sys.exit(1 if bad else 0)
