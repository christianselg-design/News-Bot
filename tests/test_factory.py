import pytest

from sources.api_poll_source import ApiPollSource
from sources.calendar_xml_source import CalendarXmlSource
from sources.factory import build_poller
from sources.rss_source import RssSource


def test_builds_rss_source():
    cfg = {"id": "yahoo_finance", "type": "rss", "url": "https://x", "track": "B", "asset_scope": "alpaca"}
    assert isinstance(build_poller(cfg), RssSource)


def test_builds_calendar_xml_source():
    cfg = {"id": "forexfactory_calendar", "type": "rss_xml", "url": "https://x", "track": "A", "asset_scope": "both"}
    assert isinstance(build_poller(cfg), CalendarXmlSource)


def test_builds_api_poll_source():
    cfg = {"id": "gdelt_doc", "type": "api_poll", "url": "https://x", "track": "B", "asset_scope": "both"}
    assert isinstance(build_poller(cfg), ApiPollSource)


def test_unknown_type_raises():
    cfg = {"id": "mystery", "type": "carrier_pigeon", "url": "https://x", "track": "B", "asset_scope": "both"}
    with pytest.raises(ValueError):
        build_poller(cfg)


def test_scraper_type_not_handled_here():
    """Phase 2 territory — factory must not silently build something for it."""
    cfg = {"id": "binance_announcements", "type": "scraper", "url": "https://x", "track": "B", "asset_scope": "binance"}
    with pytest.raises(ValueError):
        build_poller(cfg)
