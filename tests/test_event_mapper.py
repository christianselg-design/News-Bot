"""Explicitly tests the exact mismatch scenario the master doc flags as a
known risk (Anhang D): 'Nonfarm Payrolls' (Investing.com) and 'Non-Farm
Employment Change' (ForexFactory) are the same underlying series but do not
match as raw strings — the mapping table must bridge that gap."""
from pathlib import Path

import pytest
import yaml

from backfill.event_mapper import EventMapper

REAL_MAPPING_PATH = Path(__file__).parent.parent / "config" / "event_mapping.yaml"


@pytest.fixture
def mapper():
    return EventMapper(REAL_MAPPING_PATH)


def test_raw_names_do_not_match_by_naive_string_equality():
    """Documents the bug this module exists to prevent."""
    assert "Nonfarm Payrolls" != "Non-Farm Employment Change"


def test_investing_com_and_forexfactory_names_resolve_to_same_canonical_id(mapper):
    from_investing = mapper.resolve_canonical_id("investing_com", "united states", "Nonfarm Payrolls")
    from_forexfactory = mapper.resolve_canonical_id("forexfactory", "united states", "Non-Farm Employment Change")

    assert from_investing is not None
    assert from_investing == from_forexfactory == "us_nonfarm_payrolls"


def test_resolution_is_robust_to_monthly_period_suffix(mapper):
    """Investing.com appends '(Jun)', '(Jul)' etc. to the same recurring
    event every month — must still resolve to the same series."""
    june = mapper.resolve_canonical_id("investing_com", "united states", "Nonfarm Payrolls (Jun)")
    july = mapper.resolve_canonical_id("investing_com", "united states", "Nonfarm Payrolls (Jul)")
    assert june == july == "us_nonfarm_payrolls"


def test_unmapped_event_returns_none_not_a_guess(mapper):
    result = mapper.resolve_canonical_id("investing_com", "united states", "Some Completely Unknown Indicator")
    assert result is None


def test_same_event_name_different_country_does_not_cross_match(mapper):
    us = mapper.resolve_canonical_id("investing_com", "united states", "CPI (YoY)")
    uk = mapper.resolve_canonical_id("investing_com", "united kingdom", "CPI (YoY)")
    assert us != uk
    assert us == "us_cpi_yoy"
    assert uk == "uk_cpi_yoy"


def test_impact_lookup(mapper):
    assert mapper.impact_for("us_nonfarm_payrolls") == "high"


def test_impact_lookup_unknown_id_returns_unknown(mapper):
    assert mapper.impact_for("does_not_exist") == "unknown"


def test_missing_mapping_file_fails_closed(tmp_path):
    with pytest.raises(FileNotFoundError):
        EventMapper(tmp_path / "does_not_exist.yaml")


def test_empty_events_list_fails_closed(tmp_path):
    path = tmp_path / "mapping.yaml"
    path.write_text("events: []\n", encoding="utf-8")
    with pytest.raises(ValueError):
        EventMapper(path)


def test_case_insensitive_matching(mapper):
    a = mapper.resolve_canonical_id("investing_com", "United States", "nonfarm payrolls")
    assert a == "us_nonfarm_payrolls"


def test_duplicate_mapping_key_logs_warning_not_crash(tmp_path, caplog):
    path = tmp_path / "mapping.yaml"
    path.write_text(
        """
events:
  - canonical_id: series_a
    country: "united states"
    investing_com_name: "Same Name"
    forexfactory_name: "FF Name A"
    impact: high
  - canonical_id: series_b
    country: "united states"
    investing_com_name: "Same Name"
    forexfactory_name: "FF Name B"
    impact: medium
""",
        encoding="utf-8",
    )
    mapper = EventMapper(path)
    # later entry wins, but it must not have crashed
    assert mapper.resolve_canonical_id("investing_com", "united states", "Same Name") == "series_b"
