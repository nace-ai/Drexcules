"""Check the extra Verified sample using only the instance_id column of the pinned dataset."""

import argparse
import hashlib
from pathlib import Path

from results import HERE, PANELS, PLAN


def selected(ids):
    ids = list(ids)
    excluded = set((HERE / "excluded.txt").read_text().splitlines())
    if len(set(ids)) != 500 or len(ids) != 500 or not excluded.issubset(ids):
        raise ValueError("Expected the 500 Verified IDs including every exclusion")
    prefix = PLAN["selection_prefix"]
    order = sorted(set(ids) - excluded, key=lambda key: hashlib.sha256((prefix + key).encode()).digest())
    return order[:24]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dataset", type=Path, help="Test split Parquet file or text with one ID per line")
    source = parser.parse_args().dataset
    if source.suffix == ".parquet":
        import duckdb

        rows = duckdb.read_parquet(str(source)).project("instance_id").fetchall()
        ids = [r[0] for r in rows]
    else:
        ids = source.read_text().splitlines()
    tasks = selected(ids)
    if tasks != PANELS["swe-extra"]["tasks"]:
        raise SystemExit("Sample disagrees with plan.toml")
    print("All 24 match the plan")


if __name__ == "__main__":
    main()
