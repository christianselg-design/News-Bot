"""transform_to_reference_stats is tested against plain dicts (the shape of
one investpy DataFrame row via .to_dict('records')) — no pandas/investpy
import needed for the default suite. The one test that actually calls
investpy is marked `live` and excluded from the default run (pytest.ini:
`-m "not live"`), matching the Anhang C.5 test-level split applied to the
backfill's own live dependency.
"""
import pytest

from backfill.event_mapper import EventMapper
from backfill.investpy_backfill import transform_to_reference_stats
from backfill.reference_stats import ReferenceStatsStore

MAPPING_PATH_CONTENT = """
events:
  - canonical_id: us_nonfarm_payrolls
    country: "united states"
    investing_com_name: "Nonfarm Payrolls"
    forexfactory_name: "Non-Farm Employment Change"
    impact: high
"""


@pytest.fixture
def mapper(tmp_path):
    path = tmp_path / "mapping.yaml"
    path.write_text(MAPPING_PATH_CONTENT, encoding="utf-8")
    return EventMapper(path)


@pytest.fixture
def stats_store(tmp_path):
    return ReferenceStatsStore(tmp_path / "ref.json")


def test_matched_row_adds_observation(mapper, stats_store):
    rows = [
        {"date": "03/07/2026", "zone": "united states", "event": "Nonfarm Payrolls (Jun)", "actual": "190K", "forecast": "180K"}
    ]
    summary = transform_to_reference_stats(rows, mapper, stats_store)
    assert summary == {"matched": 1, "unmapped": 0, "unparsable": 0}
    series = stats_store.get("us_nonfarm_payrolls")
    assert series.sample_count == 1
    assert series.mean_delta == 10_000.0  # 190K - 180K


def test_unmapped_event_is_counted_not_crashed(mapper, stats_store):
    rows = [{"date": "03/07/2026", "zone": "united states", "event": "Some Random Indicator", "actual": "1", "forecast": "1"}]
    summary = transform_to_reference_stats(rows, mapper, stats_store)
    assert summary == {"matched": 0, "unmapped": 1, "unparsable": 0}


def test_unparsable_actual_is_counted_not_crashed(mapper, stats_store):
    rows = [{"date": "03/07/2026", "zone": "united states", "event": "Nonfarm Payrolls", "actual": "N/A", "forecast": "180K"}]
    summary = transform_to_reference_stats(rows, mapper, stats_store)
    assert summary == {"matched": 0, "unmapped": 0, "unparsable": 1}


def test_forexfactory_named_row_from_a_live_scraper_would_also_match(mapper, stats_store):
    """Simulates what happens once Phase 2's live scraper starts feeding the
    same store using ForexFactory's name for the same series — must land in
    the same series_id as the Investing.com backfill rows."""
    investing_rows = [
        {"date": "03/06/2026", "zone": "united states", "event": "Nonfarm Payrolls (May)", "actual": "150K", "forecast": "140K"}
    ]
    transform_to_reference_stats(investing_rows, mapper, stats_store)

    canonical_from_ff = mapper.resolve_canonical_id("forexfactory", "united states", "Non-Farm Employment Change")
    assert canonical_from_ff == "us_nonfarm_payrolls"
    assert stats_store.get(canonical_from_ff).sample_count == 1


def test_mixed_batch_partial_failures_do_not_abort_others(mapper, stats_store):
    rows = [
        {"date": "03/07/2026", "zone": "united states", "event": "Nonfarm Payrolls", "actual": "190K", "forecast": "180K"},
        {"date": "03/07/2026", "zone": "united states", "event": "Unknown Event", "actual": "1", "forecast": "1"},
        {"date": "03/07/2026", "zone": "united states", "event": "Nonfarm Payrolls", "actual": "bad", "forecast": "180K"},
    ]
    summary = transform_to_reference_stats(rows, mapper, stats_store)
    assert summary == {"matched": 1, "unmapped": 1, "unparsable": 1}


@pytest.mark.live
def test_investpy_small_window_live():
    """Manual/CI-optional: `py -m pytest -m live tests/test_investpy_backfill.py`.
    Verifies investpy still works against the real investing.com endpoint
    before ever attempting the full 24-month pull (Anhang D)."""
    from backfill.investpy_backfill import run_test_window

    df = run_test_window(countries=["united states"], days=7)
    assert len(df) > 0
    assert "event" in df.columns
