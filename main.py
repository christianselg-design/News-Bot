"""News Bot entry point — Phase 1: RSS/API poller loop.

Each source is scheduled at its own poll_interval_minutes (Anhang A.1)
using the `schedule` library, consistent with the other bots in this
project family.
"""
from __future__ import annotations

import time

import schedule

from core.config import load_env, load_settings
from core.logging_setup import get_logger, log_extra
from core.pipeline import Pipeline

logger = get_logger("main")


def _run_and_log(pipeline: Pipeline, source_id: str) -> None:
    summary = pipeline.run_once(source_ids=[source_id])
    logger.info(
        "Poll cycle complete",
        extra=log_extra(
            source_id=source_id,
            new_items=summary["new_items"],
            new_calendar_events=summary["new_calendar_events"],
            failed=summary["failed"],
        ),
    )


def main() -> None:
    load_env()
    settings = load_settings()
    pipeline = Pipeline(settings)

    for source_cfg in settings["sources"]:
        if not source_cfg.get("enabled") or source_cfg.get("type") == "scraper":
            continue
        interval = source_cfg.get("poll_interval_minutes", 5)
        schedule.every(interval).minutes.do(_run_and_log, pipeline, source_cfg["id"])
        # Run once immediately on startup so we don't wait a full interval for first data.
        _run_and_log(pipeline, source_cfg["id"])

    logger.info("News Bot poller started", extra=log_extra(source_count=len(settings["sources"])))
    while True:
        schedule.run_pending()
        time.sleep(1)


if __name__ == "__main__":
    main()
