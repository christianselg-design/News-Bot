"""Corroboration window tests — boundary cases mirror the poll-window tests
from Phase 2 (scraper/forexfactory_scraper.py) on purpose: exactly 15
minutes apart must still count, one second past must not.
"""
from pathlib import Path

import pytest

from core.corroboration import count_independent_sources
from core.models import RawNewsItem
from core.track_b_scorer import EntityKeywordMatcher

ENTITIES_PATH = Path(__file__).parent.parent / "config" / "track_b_entities.yaml"
KEYWORDS_PATH = Path(__file__).parent.parent / "config" / "track_b_keywords.yaml"


@pytest.fixture
def matcher():
    return EntityKeywordMatcher(ENTITIES_PATH, KEYWORDS_PATH)


def _item(source_id, headline, fetched_at, credibility_tier=0.7):
    return RawNewsItem(
        source_id=source_id,
        track="B",
        asset_scope="both",
        credibility_tier=credibility_tier,
        fetched_at=fetched_at,
        published_at=None,
        headline=headline,
        url=f"https://example.com/{source_id}",
        language="en",
    )


def test_single_source_counts_as_one(matcher):
    item = _item("cointelegraph", "Trump announces new tariffs", "2026-07-03T12:00:00Z")
    assert count_independent_sources(item, [], matcher) == 1


def test_same_event_different_source_within_window_counts(matcher):
    item = _item("cointelegraph", "Trump announces new tariffs", "2026-07-03T12:00:00Z")
    other = _item("coindesk", "Trump announces new tariffs on steel", "2026-07-03T12:10:00Z")
    assert count_independent_sources(item, [other], matcher) == 2


def test_exactly_at_15_minute_boundary_still_counts(matcher):
    item = _item("cointelegraph", "Trump announces new tariffs", "2026-07-03T12:00:00Z")
    other = _item("coindesk", "Trump announces new tariffs", "2026-07-03T12:15:00Z")
    assert count_independent_sources(item, [other], matcher) == 2


def test_one_second_past_15_minutes_does_not_count(matcher):
    item = _item("cointelegraph", "Trump announces new tariffs", "2026-07-03T12:00:00Z")
    other = _item("coindesk", "Trump announces new tariffs", "2026-07-03T12:15:01Z")
    assert count_independent_sources(item, [other], matcher) == 1


def test_window_is_symmetric_before_and_after(matcher):
    item = _item("cointelegraph", "Trump announces new tariffs", "2026-07-03T12:15:00Z")
    other = _item("coindesk", "Trump announces new tariffs", "2026-07-03T12:00:00Z")
    assert count_independent_sources(item, [other], matcher) == 2


def test_different_event_within_window_does_not_count(matcher):
    item = _item("cointelegraph", "Trump announces new tariffs", "2026-07-03T12:00:00Z")
    other = _item("coindesk", "Binance CEO resigns amid investigation", "2026-07-03T12:05:00Z")
    assert count_independent_sources(item, [other], matcher) == 1


def test_same_source_reporting_twice_is_not_double_counted(matcher):
    item = _item("cointelegraph", "Trump announces new tariffs", "2026-07-03T12:00:00Z")
    other = _item("cointelegraph", "Trump announces new tariffs (updated)", "2026-07-03T12:05:00Z")
    assert count_independent_sources(item, [other], matcher) == 1


def test_multiple_independent_sources_all_count(matcher):
    item = _item("cointelegraph", "Trump announces new tariffs", "2026-07-03T12:00:00Z")
    others = [
        _item("coindesk", "Trump announces tariffs on China", "2026-07-03T12:03:00Z"),
        _item("newsbtc", "Trump tariff announcement shakes markets", "2026-07-03T12:08:00Z"),
        _item("yahoo_finance", "Trump unveils new tariff policy", "2026-07-03T12:12:00Z"),
    ]
    assert count_independent_sources(item, others, matcher) == 4


def test_same_event_matched_via_shared_keyword_not_entity(matcher):
    item = _item("cointelegraph", "Exchange hack drains millions from hot wallet", "2026-07-03T12:00:00Z")
    other = _item("coindesk", "Major exchange hack drains user funds overnight", "2026-07-03T12:05:00Z")
    assert count_independent_sources(item, [other], matcher) == 2


def test_track_a_candidates_are_ignored(matcher):
    item = _item("cointelegraph", "Trump announces new tariffs", "2026-07-03T12:00:00Z")
    track_a_item = RawNewsItem(
        source_id="forexfactory_calendar",
        track="A",
        asset_scope="both",
        credibility_tier=None,
        fetched_at="2026-07-03T12:01:00Z",
        published_at=None,
        headline="USD Trump-related calendar event",
        url="calendar://x/1",
        language="en",
    )
    assert count_independent_sources(item, [track_a_item], matcher) == 1
