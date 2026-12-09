"""Print the current local release and its published index series.

    python jobs/show_index.py --profile donegal [--geography town:Letterkenny] [--frequency annual]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import duckdb
import yaml


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", default="donegal")
    parser.add_argument("--geography", default="scope")
    parser.add_argument("--frequency", default="annual")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    cfg = yaml.safe_load((root / "config" / "profiles" / f"{args.profile}.yml").read_text(
        encoding="utf-8"))
    db = root / cfg["storage"]["local"]["warehouse"]
    con = duckdb.connect(str(db), read_only=True)
    cat = db.stem
    release = con.execute(
        f"SELECT e.release_id, m.release_state, m.snapshot_id FROM {cat}.gold.release_events e "
        f"JOIN {cat}.gold.release_manifest m USING (release_id) "
        "ORDER BY e.event_at DESC LIMIT 1").fetchone()
    if release is None:
        print("no release published yet")
        return 1
    print(f"release {release[0]} ({release[1]}), snapshot {release[2]}")
    print(con.execute(
        f"SELECT period, round(index_value, 1) AS index_value, round(level_lo, 1) AS lo_95, "
        f"round(level_hi, 1) AS hi_95, endpoint_pairs, period_state "
        f"FROM {cat}.gold.index_vintages WHERE release_id = ? AND geography_id = ? "
        f"AND frequency = ? ORDER BY period",
        [release[0], args.geography, args.frequency]).df().to_string(index=False))
    return 0


if __name__ == "__main__":
    if exit_code := main():
        sys.exit(exit_code)
