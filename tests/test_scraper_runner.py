import json
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

import requests

from core.calendar_models import CalendarEvent
from core.circuit_breaker import CircuitBreaker
from core.dedup import DedupStore
from core.raw_news_writer import RawNewsWriter
from scraper.actual_value_writer import ActualValueWriter
from scraper.runner import BINANCE_SOURCE_ID, FOREXFACTORY_SOURCE_ID, ScraperRunner

FF_FIXTURES = Path(__file__).parent / "fixtures" / "forexfactory"
BN_FIXTURES = Path(__file__).parent / "fixtures" / "binance_announcements"


def _mock_get_html(text: str, status_code=200):
    resp = Mock()
    resp.text = text
    resp.status_code = status_code
    resp.raise_for_status = Mock()
    if status_code >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(f"{status_code}")
    return resp


def _mock_get_json(payload, status_code=200):
    resp = Mock()
    resp.status_code = status_code
    resp.raise_for_status = Mock()
    if status_code >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(f"{status_code}")
    resp.json = Mock(return_value=payload)
    return resp


def _make_runner(tmp_path, threshold=3):
    cb = CircuitBreaker(tmp_path / "cb.json", threshold=threshold)
    dedup = DedupStore(tmp_path / "dedup.json")
    raw_writer = RawNewsWriter(tmp_path / "raw_news.jsonl")
    actual_writer = ActualValueWriter(tmp_path / "actual_values.jsonl")
    return ScraperRunner(cb, dedup, raw_writer, actual_writer), tmp_path


def test_binance_run_writes_new_items(tmp_path):
    runner, _ = _make_runner(tmp_path)
    payload = json.loads((BN_FIXTURES / "valid_response.json").read_text(encoding="utf-8"))
    with patch("scraper.binance_announcements.requests.get", return_value=_mock_get_json(payload)):
        summary = runner.run_binance_announcements("https://example.com/api")
    assert summary["new_items"] == 2
    assert summary["failed"] is False


def test_binance_circuit_breaker_trips_after_threshold(tmp_path):
    runner, _ = _make_runner(tmp_path, threshold=3)
    with patch("scraper.binance_announcements.requests.get", side_effect=requests.ConnectionError("boom")):
        for _ in range(3):
            runner.run_binance_announcements("https://example.com/api")
    assert runner.circuit_breaker.is_disabled(BINANCE_SOURCE_ID) is True

    # Fourth call should not even attempt the request once disabled.
    with patch("scraper.binance_announcements.requests.get") as mock_get:
        summary = runner.run_binance_announcements("https://example.com/api")
        mock_get.assert_not_called()
    assert summary == {"new_items": 0, "failed": False}


def _nfp_event(event_datetime="07-03-2026 12:30pm"):
    return CalendarEvent(
        source_id="forexfactory_calendar",
        fetched_at="2026-07-03T12:00:00Z",
        country="USD",
        event_title="Non-Farm Employment Change",
        event_datetime=event_datetime,
        impact="high",
        forecast="180K",
        previous="150K",
    )


def test_forexfactory_run_success_writes_quality_gated_actual(tmp_path):
    runner, tmp = _make_runner(tmp_path)
    html = (FF_FIXTURES / "actual_present.html").read_text(encoding="utf-8")
    now = datetime(2026, 7, 3, 12, 35, tzinfo=timezone.utc)  # inside 30-min window

    with patch("scraper.forexfactory_scraper.requests.get", return_value=_mock_get_html(html)):
        summary = runner.run_forexfactory_actual_for_event(
            _nfp_event(),
            detail_page_url="https://www.forexfactory.com/calendar",
            primary_selector="td.calendar__actual",
            fallback_selector="td.actual",
            row_selector="tr.calendar__row",
            now=now,
            series_id="us_nonfarm_payrolls",
        )

    assert summary["status"] == "success"
    assert summary["quality_passed"] is True

    actual_values_path = tmp / "actual_values.jsonl"
    lines = actual_values_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["numeric_value"] == 190_000.0
    assert record["quality_passed"] is True


def test_forexfactory_outside_poll_window_is_skipped_without_network_call(tmp_path):
    runner, _ = _make_runner(tmp_path)
    now = datetime(2026, 7, 3, 11, 0, tzinfo=timezone.utc)  # long before the event

    with patch("scraper.forexfactory_scraper.requests.get") as mock_get:
        summary = runner.run_forexfactory_actual_for_event(
            _nfp_event(),
            detail_page_url="https://www.forexfactory.com/calendar",
            primary_selector="td.calendar__actual",
            fallback_selector="td.actual",
            row_selector="tr.calendar__row",
            now=now,
        )
        mock_get.assert_not_called()
    assert summary["status"] == "outside_poll_window"


def test_forexfactory_parse_failure_does_not_write_actual_value(tmp_path):
    runner, tmp = _make_runner(tmp_path)
    html = (FF_FIXTURES / "redesigned_broken.html").read_text(encoding="utf-8")
    now = datetime(2026, 7, 3, 12, 35, tzinfo=timezone.utc)

    with patch("scraper.forexfactory_scraper.requests.get", return_value=_mock_get_html(html)):
        summary = runner.run_forexfactory_actual_for_event(
            _nfp_event(),
            detail_page_url="https://www.forexfactory.com/calendar",
            primary_selector="td.calendar__actual",
            fallback_selector="td.actual",
            row_selector="tr.calendar__row",
            now=now,
        )

    assert summary["status"] == "parse_failure"
    actual_values_path = tmp / "actual_values.jsonl"
    assert not actual_values_path.exists()


def test_forexfactory_implausible_value_gated_out(tmp_path):
    runner, tmp = _make_runner(tmp_path)
    html = """<table><tr class="calendar__row">
      <td class="calendar__country">USD</td>
      <td class="calendar__event">Non-Farm Employment Change</td>
      <td class="calendar__actual">999999999</td>
    </tr></table>"""
    now = datetime(2026, 7, 3, 12, 35, tzinfo=timezone.utc)

    with patch("scraper.forexfactory_scraper.requests.get", return_value=_mock_get_html(html)):
        summary = runner.run_forexfactory_actual_for_event(
            _nfp_event(),
            detail_page_url="https://www.forexfactory.com/calendar",
            primary_selector="td.calendar__actual",
            fallback_selector="td.actual",
            row_selector="tr.calendar__row",
            now=now,
            series_id="us_nonfarm_payrolls",
        )

    assert summary["status"] == "success"  # scrape itself succeeded
    assert summary["quality_passed"] is False  # but the value is implausible

    record = json.loads((tmp / "actual_values.jsonl").read_text(encoding="utf-8").strip())
    assert record["quality_passed"] is False
    assert record["quality_reason"] == "implausible_value"


def test_forexfactory_circuit_breaker_disabled_skips_without_network(tmp_path):
    runner, _ = _make_runner(tmp_path, threshold=1)
    now = datetime(2026, 7, 3, 12, 35, tzinfo=timezone.utc)

    with patch("scraper.forexfactory_scraper.requests.get", side_effect=requests.ConnectionError("boom")):
        runner.run_forexfactory_actual_for_event(
            _nfp_event(),
            detail_page_url="https://x",
            primary_selector="td.calendar__actual",
            fallback_selector="td.actual",
            row_selector="tr.calendar__row",
            now=now,
        )
    assert runner.circuit_breaker.is_disabled(FOREXFACTORY_SOURCE_ID) is True

    with patch("scraper.forexfactory_scraper.requests.get") as mock_get:
        summary = runner.run_forexfactory_actual_for_event(
            _nfp_event(),
            detail_page_url="https://x",
            primary_selector="td.calendar__actual",
            fallback_selector="td.actual",
            row_selector="tr.calendar__row",
            now=now,
        )
        mock_get.assert_not_called()
    assert summary["status"] == "circuit_breaker_disabled"
