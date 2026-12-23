"""End-to-end Track A wiring tests. The most important test in this file is
test_unvalidated_actual_value_never_reaches_scorer_or_stats — it's the
concrete proof of the fail-closed principle applied across the whole
Phase 2 -> 3 -> 4 chain, not just documented in a docstring somewhere.
"""
import json
from datetime import datetime, timezone

import pytest

from backfill.event_mapper import EventMapper
from backfill.reference_stats import ReferenceStatsStore
from core.calendar_models import CalendarEvent
from core.low_impact_log import LowImpactLogWriter
from core.track_a_pipeline import TrackAPipeline
from scraper.actual_value_writer import ActualValueRecord

MAPPING_YAML = """
events:
  - canonical_id: us_nonfarm_payrolls
    country: "USD"
    investing_com_name: "Nonfarm Payrolls"
    forexfactory_name: "Non-Farm Employment Change"
    impact: high
"""


@pytest.fixture
def pipeline(tmp_path):
    mapping_path = tmp_path / "mapping.yaml"
    mapping_path.write_text(MAPPING_YAML, encoding="utf-8")
    mapper = EventMapper(mapping_path)
    stats = ReferenceStatsStore(tmp_path / "ref.json")
    notes = LowImpactLogWriter(tmp_path / "notes.jsonl")
    return TrackAPipeline(mapper, stats, notes), stats, notes, tmp_path


def _event(**overrides):
    defaults = dict(
        source_id="forexfactory_calendar",
        fetched_at="2026-07-03T12:00:00Z",
        country="USD",
        event_title="Non-Farm Employment Change",
        event_datetime="07-03-2026 12:30pm",
        impact="high",
        forecast="180K",
        previous="150K",
    )
    defaults.update(overrides)
    return CalendarEvent(**defaults)


def _actual_record(event, numeric_value=190_000.0, quality_passed=True, quality_reason=None, raw_value="190K"):
    return ActualValueRecord(
        source_id="forexfactory_actual_scraper",
        event_id=event.event_id(),
        instance_key=event.instance_key(),
        country=event.country,
        event_title=event.event_title,
        fetched_at="2026-07-03T12:35:00Z",
        raw_value=raw_value,
        numeric_value=numeric_value,
        quality_passed=quality_passed,
        quality_flags=[],
        quality_reason=quality_reason,
    )


def test_unvalidated_actual_value_never_reaches_scorer_or_stats(pipeline):
    """The core fail-closed guarantee (Anhang C.3/C.6): a quality-gate
    failure must produce zero downstream effects — no score, no stats
    update, no note."""
    tracka, stats, notes, tmp_path = pipeline
    event = _event()
    bad_record = _actual_record(event, numeric_value=None, quality_passed=False, quality_reason="not_numeric", raw_value="garbage")

    result = tracka.process(event, bad_record)

    assert result is None
    assert stats.get("us_nonfarm_payrolls") is None or stats.get("us_nonfarm_payrolls").sample_count == 0
    notes_path = tmp_path / "notes.jsonl"
    assert not notes_path.exists()


def test_valid_value_with_insufficient_history_writes_note_and_updates_stats(pipeline):
    tracka, stats, notes, tmp_path = pipeline
    event = _event()
    record = _actual_record(event)

    result = tracka.process(event, record)

    assert result is not None
    assert result.triggers_llm is False
    assert result.action == "insufficient_sample_note"

    series = stats.get("us_nonfarm_payrolls")
    assert series.sample_count == 1  # this observation was added even though it wasn't scored

    lines = (tmp_path / "notes.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1


def test_llm_triggered_event_does_not_write_a_low_impact_note(pipeline):
    tracka, stats, notes, tmp_path = pipeline
    event = _event()

    # Build up 5 low-variance observations first so the 6th is scoreable.
    for i in range(5):
        filler_event = _event(event_datetime=f"0{i+1}-01-2026 12:30pm")
        filler_record = _actual_record(filler_event, numeric_value=180_000.0 + i, raw_value=f"{180+i}K")
        tracka.process(filler_event, filler_record)

    huge_surprise = _actual_record(event, numeric_value=2_000_000.0, raw_value="2000000K")
    result = tracka.process(event, huge_surprise)

    assert result.triggers_llm is True
    assert result.action == "llm_triggered"

    lines = (tmp_path / "notes.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 5  # only the 5 filler (unscored) events wrote notes, not the trigger


def test_unmapped_event_writes_note_but_no_stats_update(pipeline):
    tracka, stats, notes, tmp_path = pipeline
    event = _event(event_title="Some Totally Unmapped Indicator")
    record = _actual_record(event)

    result = tracka.process(event, record)

    assert result is None
    assert stats.all_series() == []
    lines = (tmp_path / "notes.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    assert json.loads(lines[0])["action"] == "unmapped_event"


def test_missing_forecast_writes_note_but_no_stats_update(pipeline):
    tracka, stats, notes, tmp_path = pipeline
    event = _event(forecast=None)
    record = _actual_record(event)

    result = tracka.process(event, record)

    assert result is None
    assert stats.all_series() == []
