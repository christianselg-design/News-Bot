"""Phase 2 orchestration: wires the ForexFactory + Binance scrapers into the
same circuit-breaker / dedup / raw-writer infrastructure Phase 1 built,
without pretending they're the same risk class as an RSS feed (Anhang C
intro) — every failure here that would matter to Chris is logged at ERROR
or CRITICAL, never silently swallowed.
"""
from __future__ import annotations

from datetime import datetime, timezone

from core.calendar_models import CalendarEvent
from core.circuit_breaker import CircuitBreaker
from core.dedup import DedupStore
from core.logging_setup import get_logger, log_extra
from core.raw_news_writer import RawNewsWriter
from scraper.actual_value_writer import ActualValueRecord, ActualValueWriter
from scraper.binance_announcements import BinanceAnnouncementsScraper
from scraper.forexfactory_scraper import ForexFactoryScraper, is_within_poll_window
from scraper.quality_gate import run_quality_gate
from sources.base import SourceFetchError

logger = get_logger("scraper_runner")

BINANCE_SOURCE_ID = "binance_announcements"
FOREXFACTORY_SOURCE_ID = "forexfactory_actual_scraper"


class ScraperRunner:
    def __init__(
        self,
        circuit_breaker: CircuitBreaker,
        dedup: DedupStore,
        raw_writer: RawNewsWriter,
        actual_writer: ActualValueWriter,
    ):
        self.circuit_breaker = circuit_breaker
        self.dedup = dedup
        self.raw_writer = raw_writer
        self.actual_writer = actual_writer

    def run_binance_announcements(self, api_url: str) -> dict:
        summary = {"new_items": 0, "failed": False}
        if self.circuit_breaker.is_disabled(BINANCE_SOURCE_ID):
            return summary

        try:
            scraper = BinanceAnnouncementsScraper(api_url, source_id=BINANCE_SOURCE_ID)
            items = scraper.fetch()
        except SourceFetchError as exc:
            self.circuit_breaker.record_failure(BINANCE_SOURCE_ID, str(exc))
            summary["failed"] = True
            return summary
        except Exception as exc:  # noqa: BLE001 - never let one bad response crash the runner
            logger.exception("Unexpected error in Binance announcements scraper", extra=log_extra(error=str(exc)))
            self.circuit_breaker.record_failure(BINANCE_SOURCE_ID, f"unexpected: {exc}")
            summary["failed"] = True
            return summary

        self.circuit_breaker.record_success(BINANCE_SOURCE_ID)
        new_items = self.dedup.filter_new(items)
        self.raw_writer.append_many(new_items)
        summary["new_items"] = len(new_items)
        return summary

    def run_forexfactory_actual_for_event(
        self,
        event: CalendarEvent,
        detail_page_url: str,
        primary_selector: str,
        fallback_selector: str,
        row_selector: str,
        now: datetime | None = None,
        series_id: str | None = None,
        reference_mean: float | None = None,
        reference_stddev: float | None = None,
    ) -> dict:
        """Fetches+quality-gates the Actual value for a single pending
        calendar event. Callers are expected to only invoke this within the
        event's poll window (Anhang C.1) — that scheduling decision lives in
        main.py, not here, so this stays a pure per-event operation and is
        directly testable."""
        summary = {"status": None, "quality_passed": None}
        now = now or datetime.now(timezone.utc)

        if self.circuit_breaker.is_disabled(FOREXFACTORY_SOURCE_ID):
            summary["status"] = "circuit_breaker_disabled"
            return summary

        event_dt = _parse_event_datetime(event.event_datetime)
        if event_dt is not None and not is_within_poll_window(event_dt, now):
            summary["status"] = "outside_poll_window"
            return summary

        try:
            scraper = ForexFactoryScraper(
                detail_page_url,
                primary_selector=primary_selector,
                fallback_selector=fallback_selector,
                row_selector=row_selector,
            )
            outcome = scraper.fetch_actual(event.event_title, event.country)
        except SourceFetchError as exc:
            self.circuit_breaker.record_failure(FOREXFACTORY_SOURCE_ID, str(exc))
            summary["status"] = "fetch_failed"
            return summary
        except Exception as exc:  # noqa: BLE001
            logger.exception("Unexpected error in ForexFactory scraper", extra=log_extra(error=str(exc)))
            self.circuit_breaker.record_failure(FOREXFACTORY_SOURCE_ID, f"unexpected: {exc}")
            summary["status"] = "fetch_failed"
            return summary

        self.circuit_breaker.record_success(FOREXFACTORY_SOURCE_ID)
        summary["status"] = outcome.status

        if outcome.status != "success":
            return summary

        gate = run_quality_gate(
            outcome.raw_value,
            series_id=series_id,
            reference_mean=reference_mean,
            reference_stddev=reference_stddev,
        )
        record = ActualValueRecord.from_gate_result(
            source_id=FOREXFACTORY_SOURCE_ID,
            event_id=event.event_id(),
            instance_key=event.instance_key(),
            country=event.country,
            event_title=event.event_title,
            fetched_at=event.fetched_at,
            raw_value=outcome.raw_value,
            gate=gate,
        )
        self.actual_writer.append(record)
        summary["quality_passed"] = gate.passed
        return summary


def _parse_event_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    for fmt in ("%m-%d-%Y %I:%M%p", "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            dt = datetime.strptime(value, fmt)
            return dt.replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None
