"""Entry point for the one-time 24-month backfill (Anhang D).

Usage:
    py backfill/run_backfill.py            # test window (7 days) only
    py backfill/run_backfill.py --full     # test window, then full 24-month backfill

Always run without --full first and check the printed row count looks sane
before committing to the full pull (Anhang D: investpy is unmaintained and
can be blocked without warning).
"""
from __future__ import annotations

import argparse
import sys

from backfill.event_mapper import EventMapper
from backfill.investpy_backfill import (
    DEFAULT_COUNTRIES,
    run_full_backfill,
    run_test_window,
    save_backfill_csv,
    transform_to_reference_stats,
)
from backfill.reference_stats import ReferenceStatsStore
from core.config import resolve_path
from core.logging_setup import get_logger

logger = get_logger("run_backfill")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--full", action="store_true", help="Run the full 24-month backfill after the test window")
    args = parser.parse_args()

    print("Running investpy test window (7 days) first...")
    try:
        test_df = run_test_window(countries=DEFAULT_COUNTRIES, days=7)
    except Exception as exc:  # noqa: BLE001
        print(f"FAILED: investpy test window did not succeed: {exc}")
        print("See Anhang D Plan B (direct endpoint access or Apify) before retrying.")
        return 1

    print(f"Test window OK: {len(test_df)} rows retrieved.")
    if not args.full:
        print("Not running full backfill (pass --full to proceed).")
        return 0

    print("Running full 24-month backfill (chunked)...")
    full_df = run_full_backfill(countries=DEFAULT_COUNTRIES, months=24)
    print(f"Full backfill retrieved {len(full_df)} rows.")

    csv_path = resolve_path("backfill/backfill_raw.csv")
    save_backfill_csv(full_df, csv_path)
    print(f"Saved raw backfill to {csv_path}")

    mapper = EventMapper(resolve_path("config/event_mapping.yaml"))
    stats_store = ReferenceStatsStore(resolve_path("data/reference_stats.json"))
    summary = transform_to_reference_stats(full_df.to_dict("records"), mapper, stats_store)
    print(f"Transform summary: {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
