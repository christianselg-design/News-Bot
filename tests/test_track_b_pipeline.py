import json
from pathlib import Path

import pytest

from core.models import RawNewsItem
from core.track_b_log import TrackBLogWriter
from core.track_b_pipeline import TrackBPipeline, load_track_b_items
from core.track_b_scorer import EntityKeywordMatcher

ENTITIES_PATH = Path(__file__).parent.parent / "config" / "track_b_entities.yaml"
KEYWORDS_PATH = Path(__file__).parent.parent / "config" / "track_b_keywords.yaml"


@pytest.fixture
def pipeline(tmp_path):
    matcher = EntityKeywordMatcher(ENTITIES_PATH, KEYWORDS_PATH)
    log_writer = TrackBLogWriter(tmp_path / "track_b_scores.jsonl")
    return TrackBPipeline(matcher, log_writer), tmp_path


def _item(source_id, headline, fetched_at="2026-07-03T12:00:00Z", credibility_tier=1.0, track="B"):
    return RawNewsItem(
        source_id=source_id,
        track=track,
        asset_scope="both",
        credibility_tier=credibility_tier,
        fetched_at=fetched_at,
        published_at=None,
        headline=headline,
        url=f"https://example.com/{source_id}/{hash(headline) & 0xffff}",
        language="en",
    )


def test_score_batch_writes_a_note_per_item(pipeline):
    tracka, tmp_path = pipeline
    items = [
        _item("cointelegraph", "Trump announces new tariffs", "2026-07-03T12:00:00Z"),
        _item("coindesk", "Trump announces tariffs on China", "2026-07-03T12:05:00Z"),
        _item("yahoo_finance", "Local bakery wins award"),
    ]
    results = tracka.score_batch(items)
    assert len(results) == 3

    lines = (tmp_path / "track_b_scores.jsonl").read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 3


def test_corroborating_items_in_same_batch_boost_each_others_score(pipeline):
    tracka, tmp_path = pipeline
    items = [
        _item("cointelegraph", "Trump announces new tariffs", "2026-07-03T12:00:00Z", credibility_tier=0.5),
        _item("coindesk", "Trump announces tariffs on China", "2026-07-03T12:05:00Z", credibility_tier=0.5),
    ]
    results = tracka.score_batch(items)
    # both should see source_count=2 -> corroboration_factor=1.0, not the lone-source 0.5x
    assert all(r.source_count == 2 for r in results)
    assert all(r.corroboration_factor == 1.0 for r in results)


def test_zero_severity_item_writes_note_but_no_score(pipeline):
    tracka, tmp_path = pipeline
    items = [_item("yahoo_finance", "Local bakery wins regional award")]
    results = tracka.score_batch(items)
    assert results[0].action == "zero_severity_not_scored"

    record = json.loads((tmp_path / "track_b_scores.jsonl").read_text(encoding="utf-8").strip())
    assert record["action"] == "zero_severity_not_scored"
    assert record["score"] is None


def test_score_item_uses_provided_candidate_pool(pipeline):
    tracka, tmp_path = pipeline
    existing = [_item("coindesk", "Trump announces tariffs on China", "2026-07-03T12:05:00Z")]
    new_item = _item("cointelegraph", "Trump announces new tariffs", "2026-07-03T12:00:00Z")

    result = tracka.score_item(new_item, existing)
    assert result.source_count == 2


# --- load_track_b_items ---


def test_load_track_b_items_filters_track_a(tmp_path):
    raw_path = tmp_path / "raw_news.jsonl"
    track_b = _item("cointelegraph", "Trump announces new tariffs")
    track_a = RawNewsItem(
        source_id="forexfactory_calendar",
        track="A",
        asset_scope="both",
        credibility_tier=None,
        fetched_at="2026-07-03T12:00:00Z",
        published_at=None,
        headline="USD calendar event",
        url="calendar://x/1",
        language="en",
    )
    with open(raw_path, "w", encoding="utf-8") as f:
        f.write(json.dumps(track_b.to_dict()) + "\n")
        f.write(json.dumps(track_a.to_dict()) + "\n")

    items = load_track_b_items(raw_path)
    assert len(items) == 1
    assert items[0].track == "B"


def test_load_track_b_items_missing_file_returns_empty(tmp_path):
    assert load_track_b_items(tmp_path / "does_not_exist.jsonl") == []


def test_load_track_b_items_skips_malformed_lines(tmp_path):
    raw_path = tmp_path / "raw_news.jsonl"
    good = _item("cointelegraph", "Trump announces new tariffs")
    with open(raw_path, "w", encoding="utf-8") as f:
        f.write(json.dumps(good.to_dict()) + "\n")
        f.write("{not valid json\n")
        f.write("\n")  # blank line, must also be skipped cleanly

    items = load_track_b_items(raw_path)
    assert len(items) == 1
