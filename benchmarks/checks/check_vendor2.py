import csv
import subprocess
import sys


def rows_at(path):
    with open(path, encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


rows = list(rows_at("finance/vendors.csv"))
orig = list(rows_at(sys.argv[1] + "/finance/vendors.csv"))
new = [r for r in rows if r not in orig]
assert len(rows) == len(orig) + 1 and len(new) == 1, new
r = {k: (v or "").strip() for k, v in new[0].items()}
assert r == {
    "vendor": "Harbor Signs",
    "contact": "Lee Park",
    "email": "billing@harborsigns.example",
    "terms": "net 15",
}, r
sys.exit(
    subprocess.call(
        [sys.executable, sys.argv[0].replace("check_vendor2", "same_except"), sys.argv[1], "finance/vendors.csv"]
    )
)
