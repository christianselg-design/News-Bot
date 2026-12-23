import json
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
import requests

from core.models import RawNewsItem
from scraper.binance_announcements import BinanceAnnouncementsScraper, parse_announcements
from sources.base import SourceFetchError

FIXTURES = Path(__file__).parent / "fixtures" / "binance_announcements"


def _fixture(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_parses_valid_response():
    items = parse_announcements(_fixture("valid_response.json"), source_id="binance_announcements")
    assert len(items) == 2
    assert all(isinstance(i, RawNewsItem) for i in items)
    assert items[0].headline == "Binance Will Delist XYZ, ABC on 2026-07-10"
    assert items[0].track == "B"
    assert items[0].asset_scope == "binance"
    assert items[0].credibility_tier == 1.0
    assert items[0].url == "https://www.binance.com/en/support/announcement/abc123"
    assert items[0].published_at is not None


def test_schema_change_raises_source_fetch_error():
    with pytest.raises(SourceFetchError):
        parse_announcements(_fixture("schema_changed.json"), source_id="binance_announcements")


def test_empty_catalogs_list_is_not_an_error():
    payload = {"data": {"catalogs": []}}
    assert parse_announcements(payload, source_id="binance_announcements") == []


def test_article_missing_title_is_skipped():
    payload = {"data": {"catalogs": [{"catalogId": 1, "articles": [{"code": "abc"}]}]}}
    assert parse_announcements(payload, source_id="binance_announcements") == []


def test_article_missing_code_is_skipped():
    payload = {"data": {"catalogs": [{"catalogId": 1, "articles": [{"title": "No code here"}]}]}}
    assert parse_announcements(payload, source_id="binance_announcements") == []


def test_malformed_release_date_does_not_crash():
    payload = {
        "data": {
            "catalogs": [
                {"catalogId": 1, "articles": [{"code": "abc", "title": "Title", "releaseDate": "not-a-number"}]}
            ]
        }
    }
    items = parse_announcements(payload, source_id="binance_announcements")
    assert len(items) == 1
    assert items[0].published_at is None


def test_catalog_with_non_list_articles_is_skipped_not_crashed():
    payload = {"data": {"catalogs": [{"catalogId": 1, "articles": "not-a-list"}]}}
    assert parse_announcements(payload, source_id="binance_announcements") == []


# --- BinanceAnnouncementsScraper (network mocked) ---


def _mock_response(json_payload, status_code=200, raise_on_json=False):
    resp = Mock()
    resp.status_code = status_code
    resp.raise_for_status = Mock()
    if status_code >= 400:
        resp.raise_for_status.side_effect = requests.HTTPError(f"{status_code} error")
    if raise_on_json:
        resp.json = Mock(side_effect=ValueError("not json"))
    else:
        resp.json = Mock(return_value=json_payload)
    return resp


def test_scraper_fetch_success():
    with patch(
        "scraper.binance_announcements.requests.get",
        return_value=_mock_response(_fixture("valid_response.json")),
    ):
        scraper = BinanceAnnouncementsScraper("https://example.com/api")
        items = scraper.fetch()
    assert len(items) == 2


def test_scraper_http_error_raises():
    with patch("scraper.binance_announcements.requests.get", return_value=_mock_response({}, status_code=500)):
        scraper = BinanceAnnouncementsScraper("https://example.com/api")
        with pytest.raises(SourceFetchError):
            scraper.fetch()


def test_scraper_non_json_raises():
    with patch(
        "scraper.binance_announcements.requests.get", return_value=_mock_response(None, raise_on_json=True)
    ):
        scraper = BinanceAnnouncementsScraper("https://example.com/api")
        with pytest.raises(SourceFetchError):
            scraper.fetch()


def test_never_makes_a_real_network_call(monkeypatch):
    def _boom(*args, **kwargs):
        raise AssertionError("Test attempted a real network call — must mock requests.get")

    monkeypatch.setattr("scraper.binance_announcements.requests.get", _boom)
    scraper = BinanceAnnouncementsScraper("https://example.com/api")
    with pytest.raises(AssertionError):
        scraper.fetch()
