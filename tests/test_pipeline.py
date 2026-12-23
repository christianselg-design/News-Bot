"""End-to-end pipeline tests (Phase 1 goal: poll -> raw_news.jsonl).

All network access is mocked; the pipeline is exercised against tmp_path so
tests never touch the real data/ directory or the real sibling bot configs.
"""
import json
from unittest.mock import Mock, patch

import pytest
import requests

from core.pipeline import Pipeline

GOOD_RSS = b"""<?xml version="1.0"?>
<rss version="2.0"><channel>
  <item>
    <title>AAPL surges on earnings</title>
    <link>https://example.com/aapl-earnings</link>
  </item>
</channel></rss>"""


def _mock_response(content=b"", status_code=200):
    resp = Mock()
    resp.content = content
    resp.status_code = status_code
    resp.raise_for_status = Mock()
    if status_code >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(f"{status_code} error")
    return resp


@pytest.fixture
def settings(tmp_path):
    alpaca_cfg = tmp_path / "alpaca_settings.yaml"
    alpaca_cfg.write_text("broker:\n  symbols:\n    - AAPL\n    - SPY\n", encoding="utf-8")
    binance_cfg = tmp_path / "binance_settings.yaml"
    binance_cfg.write_text("broker:\n  symbols:\n    - BTCUSDC\n", encoding="utf-8")

    return {
        "pipeline": {
            "raw_news_path": str(tmp_path / "raw_news.jsonl"),
            "calendar_events_path": str(tmp_path / "calendar_events.jsonl"),
            "dedup_store_path": str(tmp_path / "dedup.json"),
            "circuit_breaker_state_path": str(tmp_path / "cb_state.json"),
            "circuit_breaker_threshold": 3,
            "request_timeout_seconds": 5,
        },
        "watchlists": {
            "alpaca_settings_path": str(alpaca_cfg),
            "binance_settings_path": str(binance_cfg),
            "macro_keywords": ["inflation"],
        },
        "sources": [
            {
                "id": "yahoo_finance",
                "name": "Yahoo Finance",
                "type": "rss",
                "url": "https://finance.yahoo.com/news/rssindex",
                "track": "B",
                "category": "macro_general",
                "credibility_tier": 0.7,
                "asset_scope": "alpaca",
                "poll_interval_minutes": 5,
                "language": "en",
                "enabled": True,
            },
            {
                "id": "binance_announcements",
                "name": "Binance Announcements",
                "type": "scraper",
                "url": "https://example.com",
                "track": "B",
                "category": "exchange_announcement",
                "credibility_tier": 1.0,
                "asset_scope": "binance",
                "poll_interval_minutes": 5,
                "language": "en",
                "enabled": False,
            },
        ],
    }


def test_run_once_writes_new_item_to_raw_news_jsonl(settings, tmp_path):
    with patch("sources.rss_source.requests.get", return_value=_mock_response(GOOD_RSS)):
        pipeline = Pipeline(settings)
        summary = pipeline.run_once()

    assert summary["new_items"] == 1
    assert summary["polled"] == ["yahoo_finance"]

    raw_path = tmp_path / "raw_news.jsonl"
    lines = raw_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["headline"] == "AAPL surges on earnings"
    assert record["asset_matches"] == ["AAPL"]


def test_disabled_scraper_source_is_never_polled(settings):
    with patch("sources.rss_source.requests.get", return_value=_mock_response(GOOD_RSS)):
        pipeline = Pipeline(settings)
        summary = pipeline.run_once()
    assert "binance_announcements" not in summary["polled"]


def test_second_run_does_not_duplicate(settings, tmp_path):
    with patch("sources.rss_source.requests.get", return_value=_mock_response(GOOD_RSS)):
        pipeline = Pipeline(settings)
        pipeline.run_once()
        summary2 = pipeline.run_once()

    assert summary2["new_items"] == 0
    raw_path = tmp_path / "raw_news.jsonl"
    lines = raw_path.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1


def test_one_broken_source_does_not_block_others(settings):
    settings["sources"].append(
        {
            "id": "tagesschau",
            "name": "Tagesschau",
            "type": "rss",
            "url": "https://www.tagesschau.de/xml/rss2",
            "track": "B",
            "category": "macro_general_de",
            "credibility_tier": 0.7,
            "asset_scope": "both",
            "poll_interval_minutes": 5,
            "language": "de",
            "enabled": True,
        }
    )

    def fake_get(url, **kwargs):
        if "tagesschau" in url:
            raise requests.ConnectionError("boom")
        return _mock_response(GOOD_RSS)

    with patch("sources.rss_source.requests.get", side_effect=fake_get):
        pipeline = Pipeline(settings)
        summary = pipeline.run_once()

    assert "yahoo_finance" in summary["polled"]
    assert "tagesschau" in summary["failed"]


def test_circuit_breaker_disables_source_after_threshold_failures(settings):
    with patch("sources.rss_source.requests.get", side_effect=requests.ConnectionError("boom")):
        pipeline = Pipeline(settings)
        for _ in range(3):  # threshold configured to 3 in the fixture
            pipeline.run_once()
        assert pipeline.circuit_breaker.is_disabled("yahoo_finance") is True

        summary = pipeline.run_once()
        assert summary["polled"] == []
        assert summary["failed"] == []  # not even attempted, circuit breaker skips it
