"""Fixture-based unit tests (Anhang C.5): frozen HTML snapshots under
tests/fixtures/forexfactory/, versioned in the repo. These tests must NEVER
make a real network call — that's what scraper/live_health_check.py is for,
and it deliberately lives outside tests/ so pytest never collects it.
"""
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import requests

from scraper.forexfactory_scraper import (
    ForexFactoryScraper,
    is_within_poll_window,
    parse_actual_value,
    poll_times_for_event,
)
from sources.base import SourceFetchError

FIXTURES = Path(__file__).parent / "fixtures" / "forexfactory"


def _fixture(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def test_parses_actual_value_present():
    outcome = parse_actual_value(_fixture("actual_present.html"), "Non-Farm Employment Change", "USD")
    assert outcome.status == "success"
    assert outcome.raw_value == "190K"
    assert outcome.selector_used == "td.calendar__actual"


def test_distinguishes_not_yet_released_from_parse_failure():
    outcome = parse_actual_value(_fixture("actual_not_yet_released.html"), "Non-Farm Employment Change", "USD")
    assert outcome.status == "not_yet_released"
    assert outcome.raw_value is None


def test_falls_back_to_secondary_selector():
    outcome = parse_actual_value(_fixture("actual_fallback_selector.html"), "Non-Farm Employment Change", "USD")
    assert outcome.status == "success"
    assert outcome.raw_value == "190K"
    assert outcome.selector_used == "td.actual"


def test_full_redesign_is_parse_failure_not_not_yet_released():
    """The critical distinction from Anhang C.1: a vanished row after the
    event time must NEVER be silently treated as 'not released yet'."""
    outcome = parse_actual_value(_fixture("redesigned_broken.html"), "Non-Farm Employment Change", "USD")
    assert outcome.status == "parse_failure"
    assert outcome.html_snapshot is not None
    assert outcome.raw_value is None


def test_row_found_but_actual_cell_missing_is_parse_failure():
    outcome = parse_actual_value(_fixture("row_found_no_actual_cell.html"), "Non-Farm Employment Change", "USD")
    assert outcome.status == "parse_failure"
    assert "Neither primary" in outcome.error


def test_unknown_event_not_in_page_is_parse_failure():
    outcome = parse_actual_value(_fixture("actual_present.html"), "Some Event Not On This Page", "USD")
    assert outcome.status == "parse_failure"


def test_matching_requires_both_title_and_country():
    outcome = parse_actual_value(_fixture("actual_present.html"), "Non-Farm Employment Change", "EUR")
    assert outcome.status == "parse_failure"


# --- Poll-window scheduling (pure logic, Anhang C.1) ---


def test_poll_times_are_every_2_minutes_for_30_minute_window():
    event_dt = datetime(2026, 7, 3, 12, 30, tzinfo=timezone.utc)
    times = poll_times_for_event(event_dt)
    assert len(times) == 15  # 30 / 2
    assert times[0] == datetime(2026, 7, 3, 12, 32, tzinfo=timezone.utc)
    assert times[-1] == datetime(2026, 7, 3, 13, 0, tzinfo=timezone.utc)


def test_within_poll_window_true_right_after_event():
    event_dt = datetime(2026, 7, 3, 12, 30, tzinfo=timezone.utc)
    now = datetime(2026, 7, 3, 12, 35, tzinfo=timezone.utc)
    assert is_within_poll_window(event_dt, now) is True


def test_within_poll_window_false_before_event():
    event_dt = datetime(2026, 7, 3, 12, 30, tzinfo=timezone.utc)
    now = datetime(2026, 7, 3, 12, 29, tzinfo=timezone.utc)
    assert is_within_poll_window(event_dt, now) is False


def test_within_poll_window_false_after_window_closes():
    event_dt = datetime(2026, 7, 3, 12, 30, tzinfo=timezone.utc)
    now = datetime(2026, 7, 3, 13, 1, tzinfo=timezone.utc)
    assert is_within_poll_window(event_dt, now) is False


def test_within_poll_window_true_at_exact_boundary():
    event_dt = datetime(2026, 7, 3, 12, 30, tzinfo=timezone.utc)
    now = datetime(2026, 7, 3, 13, 0, tzinfo=timezone.utc)
    assert is_within_poll_window(event_dt, now) is True


# --- ForexFactoryScraper (network mocked) ---


def _mock_response(text: str, status_code: int = 200):
    resp = Mock()
    resp.text = text
    resp.status_code = status_code
    resp.raise_for_status = Mock()
    if status_code >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(f"{status_code} error")
    return resp


def test_scraper_fetch_actual_success():
    with patch(
        "scraper.forexfactory_scraper.requests.get",
        return_value=_mock_response(_fixture("actual_present.html")),
    ):
        scraper = ForexFactoryScraper("https://www.forexfactory.com/calendar")
        outcome = scraper.fetch_actual("Non-Farm Employment Change", "USD")
    assert outcome.status == "success"
    assert outcome.raw_value == "190K"


def test_scraper_http_error_raises_source_fetch_error():
    with patch(
        "scraper.forexfactory_scraper.requests.get", return_value=_mock_response("", status_code=503)
    ):
        scraper = ForexFactoryScraper("https://www.forexfactory.com/calendar")
        with pytest.raises(SourceFetchError):
            scraper.fetch_actual("Non-Farm Employment Change", "USD")


def test_never_makes_a_real_network_call(monkeypatch):
    def _boom(*args, **kwargs):
        raise AssertionError("Test attempted a real network call — must mock requests.get")

    monkeypatch.setattr("scraper.forexfactory_scraper.requests.get", _boom)
    scraper = ForexFactoryScraper("https://www.forexfactory.com/calendar")
    with pytest.raises(AssertionError):
        scraper.fetch_actual("Non-Farm Employment Change", "USD")
