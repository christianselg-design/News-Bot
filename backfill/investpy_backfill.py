"""One-time 24-month Investing.com backfill via investpy (Anhang D).

Different risk profile than the live scraper (Anhang C): this is a
half-manual, one-off run. If it fails, retry or patch — it does not warrant
the same production infrastructure (circuit breaker, fixture tests) as the
always-on scraper.

Always call `run_test_window()` first with a small range before
`run_full_backfill()` — investpy is no longer actively maintained and can
be blocked by Cloudflare/anti-bot measures without warning (Anhang D).
"""
from __future__ import annotations

import csv
from datetime import datetime, timedelta
from pathlib import Path

from backfill.event_mapper import EventMapper
from backfill.reference_stats import ReferenceStatsStore
from core.logging_setup import get_logger, log_extra
from scraper.quality_gate import parse_numeric

logger = get_logger("investpy_backfill")

DEFAULT_COUNTRIES = ["united states", "euro zone", "united kingdom", "japan", "germany"]
CHUNK_DAYS = 90  # chunked pulls, not one 24-month call at once — friendlier to the endpoint


def run_test_window(countries: list[str] | None = None, days: int = 7):
    """Small sanity call — run this manually before the full backfill
    (Anhang D: 'bei Implementierungsbeginn zuerst mit einem kleinen
    Testzeitraum prüfen, ob es noch funktioniert'). Raises whatever investpy
    raises — deliberately not swallowed, since a failure here means 'stop,
    don't attempt the full 24-month pull yet'."""
    import investpy

    countries = countries or DEFAULT_COUNTRIES
    to_date = datetime.now()
    from_date = to_date - timedelta(days=days)
    logger.info(
        "Running investpy test window",
        extra=log_extra(from_date=from_date.date().isoformat(), to_date=to_date.date().isoformat(), countries=countries),
    )
    df = investpy.economic_calendar(
        from_date=from_date.strftime("%d/%m/%Y"),
        to_date=to_date.strftime("%d/%m/%Y"),
        countries=countries,
        importances=["high", "medium"],
    )
    logger.info("investpy test window succeeded", extra=log_extra(row_count=len(df)))
    return df


def run_full_backfill(countries: list[str] | None = None, months: int = 24):
    """Chunked 24-month pull. A single chunk failing does not abort the
    whole run — it's logged and skipped, since a half-complete backfill
    (missing one quarter for one country) is still useful, whereas crashing
    on chunk 3 of 8 and losing everything already fetched is not."""
    import investpy
    import pandas as pd

    countries = countries or DEFAULT_COUNTRIES
    to_date = datetime.now()
    from_date = to_date - timedelta(days=30 * months)

    chunks = []
    cursor = from_date
    while cursor < to_date:
        chunk_end = min(cursor + timedelta(days=CHUNK_DAYS), to_date)
        try:
            df_chunk = investpy.economic_calendar(
                from_date=cursor.strftime("%d/%m/%Y"),
                to_date=chunk_end.strftime("%d/%m/%Y"),
                countries=countries,
                importances=["high", "medium"],
            )
            chunks.append(df_chunk)
            logger.info(
                "Backfill chunk succeeded",
                extra=log_extra(from_date=cursor.date().isoformat(), to_date=chunk_end.date().isoformat(), rows=len(df_chunk)),
            )
        except Exception as exc:  # noqa: BLE001 - one bad chunk must not lose the rest
            logger.error(
                "Backfill chunk failed — skipping this window, continuing with the rest",
                extra=log_extra(from_date=cursor.date().isoformat(), to_date=chunk_end.date().isoformat(), error=str(exc)),
            )
        cursor = chunk_end

    if not chunks:
        raise RuntimeError("All backfill chunks failed — no data retrieved, aborting")

    return pd.concat(chunks, ignore_index=True)


def save_backfill_csv(df, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(path, index=False)
    logger.info("Backfill saved", extra=log_extra(path=str(path), rows=len(df)))


def transform_to_reference_stats(rows: list[dict], event_mapper: EventMapper, stats_store: ReferenceStatsStore) -> dict:
    """rows: list of dicts with keys date/zone/currency/event/actual/forecast
    (matches the investpy DataFrame column names, but takes plain dicts so
    this is testable without importing pandas/investpy in unit tests)."""
    summary = {"matched": 0, "unmapped": 0, "unparsable": 0}

    for row in rows:
        country = row.get("zone") or row.get("country") or ""
        event_name = row.get("event", "")
        canonical_id = event_mapper.resolve_canonical_id("investing_com", country, event_name)
        if canonical_id is None:
            summary["unmapped"] += 1
            continue

        actual = parse_numeric(str(row.get("actual", "")))
        forecast = parse_numeric(str(row.get("forecast", "")))
        if actual is None or forecast is None:
            summary["unparsable"] += 1
            continue

        entry = event_mapper.entry_for(canonical_id)
        series = stats_store.get_or_create(
            series_id=canonical_id,
            canonical_name=entry.get("investing_com_name", canonical_id) if entry else canonical_id,
            investing_com_name=entry.get("investing_com_name", "") if entry else "",
            forexfactory_name=entry.get("forexfactory_name", "") if entry else "",
        )
        observed_at = _row_date_to_iso(row.get("date"))
        stats_store.add_observation(canonical_id, delta=actual - forecast, observed_at=observed_at)
        summary["matched"] += 1

    stats_store.save()
    logger.info("Backfill transform complete", extra=log_extra(**summary))
    return summary


def _row_date_to_iso(raw_date) -> str:
    if not raw_date:
        return datetime.now().strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        dt = datetime.strptime(str(raw_date), "%d/%m/%Y")
        return dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return datetime.now().strftime("%Y-%m-%dT%H:%M:%SZ")
