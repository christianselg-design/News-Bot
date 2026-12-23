"""Unit tests for RssSource — network is always mocked, never hits a real
feed (same fail-closed-testing spirit as the fixture rule in Anhang C.5,
applied to every external call in this project, not just the scraper)."""
from unittest.mock import Mock, patch

import pytest
import requests

from core.models import RawNewsItem
from sources.base import SourceFetchError
from sources.rss_source import RssSource

VALID_RSS = b"""<?xml version="1.0"?>
<rss version="2.0">
  <channel>
    <title>Test Feed</title>
    <item>
      <title>Fed announces surprise rate cut</title>
      <link>https://example.com/fed-rate-cut</link>
      <pubDate>Thu, 02 Jul 2026 14:28:00 GMT</pubDate>
    </item>
    <item>
      <title>Second story</title>
      <link>https://example.com/second</link>
    </item>
  </channel>
</rss>
"""

SOURCE_CFG = {
    "id": "yahoo_finance",
    "url": "https://finance.yahoo.com/news/rssindex",
    "track": "B",
    "asset_scope": "alpaca",
    "credibility_tier": 0.7,
    "language": "en",
}


def _mock_response(content: bytes, status_code: int = 200):
    resp = Mock()
    resp.content = content
    resp.status_code = status_code
    resp.raise_for_status = Mock()
    if status_code >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(f"{status_code} error")
    return resp


def test_parses_valid_feed_into_raw_news_items():
    with patch("sources.rss_source.requests.get", return_value=_mock_response(VALID_RSS)):
        source = RssSource(SOURCE_CFG)
        items = source.poll()

    assert len(items) == 2
    assert all(isinstance(i, RawNewsItem) for i in items)
    assert items[0].headline == "Fed announces surprise rate cut"
    assert items[0].url == "https://example.com/fed-rate-cut"
    assert items[0].source_id == "yahoo_finance"
    assert items[0].track == "B"
    assert items[0].published_at == "2026-07-02T14:28:00Z"


def test_entry_missing_link_is_skipped_not_crashed():
    rss = b"""<?xml version="1.0"?>
<rss version="2.0"><channel>
  <item><title>No link here</title></item>
</channel></rss>"""
    with patch("sources.rss_source.requests.get", return_value=_mock_response(rss)):
        source = RssSource(SOURCE_CFG)
        items = source.poll()
    assert items == []


def test_http_error_raises_source_fetch_error():
    with patch("sources.rss_source.requests.get", return_value=_mock_response(b"", status_code=503)):
        source = RssSource(SOURCE_CFG)
        with pytest.raises(SourceFetchError):
            source.poll()


def test_network_timeout_raises_source_fetch_error():
    with patch("sources.rss_source.requests.get", side_effect=requests.Timeout("timed out")):
        source = RssSource(SOURCE_CFG)
        with pytest.raises(SourceFetchError):
            source.poll()


def test_unparseable_garbage_raises_source_fetch_error():
    with patch("sources.rss_source.requests.get", return_value=_mock_response(b"not xml at all {}")):
        source = RssSource(SOURCE_CFG)
        with pytest.raises(SourceFetchError):
            source.poll()


def test_never_makes_a_real_network_call(monkeypatch):
    """Guard rail: fail loudly if a test forgets to mock requests.get."""
    def _boom(*args, **kwargs):
        raise AssertionError("Test attempted a real network call — must mock requests.get")

    monkeypatch.setattr("sources.rss_source.requests.get", _boom)
    source = RssSource(SOURCE_CFG)
    with pytest.raises(AssertionError):
        source.poll()
