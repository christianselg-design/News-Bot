"""Phase 1 end-to-end pipeline: poll -> dedup -> asset-filter -> write.

One broken source must never take down the others — each source is polled
in its own try/except, failures go to the circuit breaker, and the pipeline
moves on. This is the "fail-closed per source, not fail-closed for the whole
pipeline" reading of Anhang C: a bad ForexFactory response should not stop
Yahoo Finance from being polled in the same pass.
"""
from __future__ import annotations

from pathlib import Path

from core.asset_filter import AssetRelevanceFilter
from core.calendar_models import CalendarEvent
from core.calendar_writer import CalendarEventWriter
from core.circuit_breaker import CircuitBreaker
from core.config import load_settings, resolve_path
from core.dedup import DedupStore
from core.logging_setup import get_logger, log_extra
from core.models import RawNewsItem
from core.raw_news_writer import RawNewsWriter
from core.watchlist import load_watchlists
from sources.base import SourceFetchError
from sources.factory import build_poller

logger = get_logger("pipeline")


class Pipeline:
    def __init__(self, settings: dict | None = None):
        self.settings = settings or load_settings()
        pipeline_cfg = self.settings.get("pipeline", {})

        self.raw_writer = RawNewsWriter(resolve_path(pipeline_cfg.get("raw_news_path", "data/raw_news.jsonl")))
        self.calendar_writer = CalendarEventWriter(
            resolve_path(pipeline_cfg.get("calendar_events_path", "data/calendar_events.jsonl"))
        )
        self.dedup = DedupStore(
            resolve_path(pipeline_cfg.get("dedup_store_path", "data/dedup_hashes.json")),
            retention_days=pipeline_cfg.get("dedup_retention_days", 30),
        )
        self.circuit_breaker = CircuitBreaker(
            resolve_path(pipeline_cfg.get("circuit_breaker_state_path", "data/circuit_breaker_state.json")),
            threshold=pipeline_cfg.get("circuit_breaker_threshold", 5),
        )
        watchlists = load_watchlists(self.settings)
        macro_keywords = self.settings.get("watchlists", {}).get("macro_keywords", [])
        self.asset_filter = AssetRelevanceFilter(watchlists, macro_keywords)
        self.timeout_seconds = pipeline_cfg.get("request_timeout_seconds", 10)

    def _enabled_sources(self, source_ids: list[str] | None = None) -> list[dict]:
        sources = self.settings["sources"]
        if source_ids is not None:
            sources = [s for s in sources if s["id"] in source_ids]
        return [
            s
            for s in sources
            if s.get("enabled", False)
            and s.get("type") != "scraper"  # Phase 2 territory
            and not self.circuit_breaker.is_disabled(s["id"])
        ]

    def run_once(self, source_ids: list[str] | None = None) -> dict:
        """Polls the given sources (or all enabled ones) once. Returns a
        summary dict — useful for tests and for main.py logging."""
        summary = {"polled": [], "failed": [], "new_items": 0, "new_calendar_events": 0}

        for source_cfg in self._enabled_sources(source_ids):
            source_id = source_cfg["id"]
            try:
                poller = build_poller(source_cfg, timeout_seconds=self.timeout_seconds)
                results = poller.poll()
            except SourceFetchError as exc:
                self.circuit_breaker.record_failure(source_id, str(exc))
                summary["failed"].append(source_id)
                continue
            except Exception as exc:  # noqa: BLE001 - must never crash the whole pass
                logger.exception(
                    "Unexpected error polling source", extra=log_extra(source_id=source_id, error=str(exc))
                )
                self.circuit_breaker.record_failure(source_id, f"unexpected: {exc}")
                summary["failed"].append(source_id)
                continue

            self.circuit_breaker.record_success(source_id)
            summary["polled"].append(source_id)

            if results and isinstance(results[0], CalendarEvent):
                summary["new_calendar_events"] += self._handle_calendar_events(results, source_cfg)
            else:
                summary["new_items"] += self._handle_raw_items(results, source_cfg)

        return summary

    def _handle_raw_items(self, items: list[RawNewsItem], source_cfg: dict) -> int:
        for item in items:
            self.asset_filter.annotate(item)
        new_items = self.dedup.filter_new(items)
        self.raw_writer.append_many(new_items)
        return len(new_items)

    def _handle_calendar_events(self, events: list[CalendarEvent], source_cfg: dict) -> int:
        new_events = [e for e in events if not self._is_calendar_duplicate(e)]
        self.calendar_writer.append_many(new_events)

        raw_items = [e.to_raw_news_item(asset_scope=source_cfg["asset_scope"]) for e in new_events]
        deduped_raw = self.dedup.filter_new(raw_items)
        self.raw_writer.append_many(deduped_raw)
        return len(new_events)

    def _is_calendar_duplicate(self, event: CalendarEvent) -> bool:
        # Must use the exact same url scheme as CalendarEvent.to_raw_news_item()
        # (calendar://{source_id}/{instance_key}) since that's what actually gets
        # marked seen in the dedup store further down in _handle_calendar_events.
        fake_item = RawNewsItem(
            source_id=event.source_id,
            track="A",
            asset_scope="both",
            credibility_tier=None,
            fetched_at=event.fetched_at,
            published_at=event.event_datetime,
            headline=event.event_title,
            url=f"calendar://{event.source_id}/{event.instance_key()}",
            language="en",
        )
        return self.dedup.is_duplicate(fake_item)
