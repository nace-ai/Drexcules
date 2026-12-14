import csv
import subprocess
import sys


def rows_at(path):
    with open(path, encoding="utf-8") as stream:
        return list(csv.DictReader(stream))


rows = {r["vendor"]: r for r in rows_at("finance/vendors.csv")}
assert rows["Acme Supplies"]["email"].strip() == "ap@acme-supplies.example", rows["Acme Supplies"]
orig = {r["vendor"]: r for r in rows_at(sys.argv[1] + "/finance/vendors.csv")}
for v, r in orig.items():
    if v != "Acme Supplies":
        assert rows[v] == r, (v, rows.get(v))
assert rows["Acme Supplies"]["contact"] == orig["Acme Supplies"]["contact"]
sys.exit(
    subprocess.call(
        [sys.executable, sys.argv[0].replace("check_vendor", "same_except"), sys.argv[1], "finance/vendors.csv"]
    )
)
