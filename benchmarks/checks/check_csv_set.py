"""check_csv_set.py <original repo> <file> <key column> <key> <column> <value>: one cell changed, nothing else."""

import csv
import subprocess
import sys


def rows_at(path):
    with open(path, encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


orig, f, kc, key, col, val = sys.argv[1:7]
old, new = list(rows_at(f"{orig}/{f}")), list(rows_at(f))
assert len(old) == len(new) and [r[kc] for r in old] == [r[kc] for r in new], [r[kc] for r in new]
for a, b in zip(old, new, strict=False):
    want = {**a, col: val} if a[kc] == key else a
    assert {k: (v or "").strip() for k, v in b.items()} == want, (a, b)
sys.exit(subprocess.call([sys.executable, sys.argv[0].replace("check_csv_set", "same_except"), orig, f]))
