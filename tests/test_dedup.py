from datetime import datetime, timedelta, timezone

from core.dedup import DedupStore
from core.models import RawNewsItem


def _item(source_id="trumpstruth", url="https://x.com/1", fetched_at="2026-07-02T14:32:00Z"):
    return RawNewsItem(
        source_id=source_id,
        track="B",
        asset_scope="both",
        credibility_tier=1.0,
        fetched_at=fetched_at,
        published_at=None,
        headline="Headline",
        url=url,
        language="en",
    )


def test_new_item_is_not_duplicate(tmp_path):
    store = DedupStore(tmp_path / "dedup.json")
    assert store.is_duplicate(_item()) is False


def test_marked_item_is_duplicate(tmp_path):
    store = DedupStore(tmp_path / "dedup.json")
    item = _item()
    store.mark_seen(item)
    assert store.is_duplicate(item) is True


def test_filter_new_drops_repeated_items_within_same_batch(tmp_path):
    store = DedupStore(tmp_path / "dedup.json")
    item = _item()
    result = store.filter_new([item, item])
    assert len(result) == 1


def test_filter_new_keeps_different_items(tmp_path):
    store = DedupStore(tmp_path / "dedup.json")
    item1 = _item(url="https://x.com/1")
    item2 = _item(url="https://x.com/2")
    result = store.filter_new([item1, item2])
    assert len(result) == 2


def test_cross_source_same_url_is_not_deduped(tmp_path):
    """Different sources reporting the same story is corroboration data for
    Track B (Anhang A.2, mechanism 2) — must NOT be collapsed here."""
    store = DedupStore(tmp_path / "dedup.json")
    item1 = _item(source_id="cointelegraph", url="https://example.com/story")
    item2 = _item(source_id="coindesk", url="https://example.com/story")
    result = store.filter_new([item1, item2])
    assert len(result) == 2


def test_persists_across_instances(tmp_path):
    path = tmp_path / "dedup.json"
    store1 = DedupStore(path)
    item = _item()
    store1.mark_seen(item)

    store2 = DedupStore(path)
    assert store2.is_duplicate(item) is True


def test_prune_removes_entries_older_than_retention(tmp_path):
    path = tmp_path / "dedup.json"
    store = DedupStore(path, retention_days=30)
    old_ts = (datetime.now(timezone.utc) - timedelta(days=40)).strftime("%Y-%m-%dT%H:%M:%SZ")
    old_item = _item(url="https://x.com/old", fetched_at=old_ts)
    store.mark_seen(old_item)

    fresh_item = _item(url="https://x.com/fresh")
    store.filter_new([fresh_item])  # triggers _prune()

    assert store.is_duplicate(old_item) is False


def test_corrupt_store_file_does_not_crash(tmp_path):
    path = tmp_path / "dedup.json"
    path.write_text("{broken", encoding="utf-8")
    store = DedupStore(path)
    assert store.is_duplicate(_item()) is False
