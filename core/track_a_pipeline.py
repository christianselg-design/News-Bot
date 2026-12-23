"""End-to-end Track A wiring: scraped Actual value (Phase 2) -> event
mapping (Phase 3) -> Z-score scoring (Phase 4) -> reference-stats update +
low-impact note logging.

The single most important invariant in this module: an ActualValueRecord
with `quality_passed=False` (Anhang C.3) NEVER reaches score_track_a_event.
This is where the fail-closed principle from Anhang C.3/C.6 actually gets
enforced end-to-end, not just documented — a bad scrape must not become a
Z-score, must not update the reference statistics, and must not reach
Phase 6 (Claude API) / Phase 7 (the trading bots).
"""
from __future__ import annotations

from datetime import datetime, timezone

from backfill.event_mapper import EventMapper
from backfill.reference_stats import ReferenceStatsStore
from core.calendar_models import CalendarEvent
from core.logging_setup import get_logger, log_extra
from core.low_impact_log import LowImpactLogWriter, LowImpactNote
from core.track_a_scorer import ScoreResult, score_track_a_event
from scraper.actual_value_writer import ActualValueRecord
from scraper.quality_gate import parse_numeric

logger = get_logger("track_a_pipeline")


class TrackAPipeline:
    def __init__(
        self,
        event_mapper: EventMapper,
        stats_store: ReferenceStatsStore,
        low_impact_writer: LowImpactLogWriter,
    ):
        self._mapper = event_mapper
        self._stats = stats_store
        self._notes = low_impact_writer

    def process(self, event: CalendarEvent, actual_record: ActualValueRecord) -> ScoreResult | None:
        if not actual_record.quality_passed:
            # Fail-closed: an unvalidated value must never reach scoring, the
            # reference stats, or downstream signal generation.
            logger.warning(
                "Refusing to score an Actual value that failed the quality gate",
                extra=log_extra(
                    event_title=event.event_title,
                    country=event.country,
                    quality_reason=actual_record.quality_reason,
                ),
            )
            return None

        canonical_id = self._mapper.resolve_canonical_id("forexfactory", event.country, event.event_title)
        if canonical_id is None:
            logger.warning(
                "No event mapping found — cannot score against reference statistics",
                extra=log_extra(country=event.country, event_title=event.event_title),
            )
            self._write_note(event, actual_record, z_score=None, action="unmapped_event", reason="no_canonical_mapping")
            return None

        forecast_numeric = parse_numeric(event.forecast) if event.forecast else None
        if forecast_numeric is None or actual_record.numeric_value is None:
            logger.warning(
                "Missing numeric forecast or actual — cannot compute a Z-score",
                extra=log_extra(canonical_id=canonical_id, forecast=event.forecast),
            )
            self._write_note(event, actual_record, z_score=None, action="missing_forecast", reason="forecast_or_actual_not_numeric")
            return None

        entry = self._mapper.entry_for(canonical_id)
        series = self._stats.get_or_create(
            series_id=canonical_id,
            canonical_name=entry.get("investing_com_name", canonical_id) if entry else canonical_id,
            investing_com_name=entry.get("investing_com_name", "") if entry else "",
            forexfactory_name=entry.get("forexfactory_name", "") if entry else "",
        )

        impact = event.impact if event.impact != "unknown" else self._mapper.impact_for(canonical_id)
        result = score_track_a_event(
            actual=actual_record.numeric_value,
            forecast=forecast_numeric,
            impact=impact,
            series_stats=series,
        )

        # Anhang E.3: every newly observed Actual value feeds the rolling
        # statistic, regardless of whether it triggered the LLM — scored
        # using the state *before* this observation is added (see above).
        self._stats.add_observation(
            canonical_id,
            delta=actual_record.numeric_value - forecast_numeric,
            observed_at=actual_record.fetched_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        self._stats.save()

        if not result.triggers_llm:
            self._write_note(event, actual_record, z_score=result.z_score, action=result.action, reason=result.reason)

        return result

    def _write_note(self, event: CalendarEvent, actual_record: ActualValueRecord, z_score, action: str, reason: str) -> None:
        note = LowImpactNote(
            timestamp=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            source_id=actual_record.source_id,
            country=event.country,
            event_title=event.event_title,
            actual=actual_record.raw_value,
            forecast=event.forecast,
            previous=event.previous,
            z_score=z_score,
            action=action,
            reason=reason,
        )
        self._notes.append(note)
