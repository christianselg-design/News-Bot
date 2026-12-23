import pytest

from core.models import RawNewsItem


def _make_item(**overrides) -> RawNewsItem:
    defaults = dict(
        source_id="trumpstruth",
        track="B",
        asset_scope="both",
        credibility_tier=1.0,
        fetched_at="2026-07-02T14:32:00Z",
        published_at="2026-07-02T14:28:00Z",
        headline="Trump announces tariffs",
        url="https://www.trumpstruth.org/posts/123",
        language="en",
    )
    defaults.update(overrides)
    return RawNewsItem(**defaults)


def test_valid_item_constructs():
    item = _make_item()
    assert item.track == "B"


def test_invalid_track_raises():
    with pytest.raises(ValueError):
        _make_item(track="C")


def test_invalid_asset_scope_raises():
    with pytest.raises(ValueError):
        _make_item(asset_scope="nasdaq")


def test_empty_headline_raises():
    with pytest.raises(ValueError):
        _make_item(headline="   ")


def test_empty_url_raises():
    with pytest.raises(ValueError):
        _make_item(url="")


def test_dedup_key_stable_for_same_source_and_url():
    item1 = _make_item()
    item2 = _make_item(headline="Different headline, same article")
    assert item1.dedup_key() == item2.dedup_key()


def test_dedup_key_differs_for_different_url():
    item1 = _make_item(url="https://www.trumpstruth.org/posts/123")
    item2 = _make_item(url="https://www.trumpstruth.org/posts/456")
    assert item1.dedup_key() != item2.dedup_key()


def test_dedup_key_differs_for_different_source():
    item1 = _make_item(source_id="trumpstruth")
    item2 = _make_item(source_id="yahoo_finance")
    assert item1.dedup_key() != item2.dedup_key()


def test_roundtrip_dict():
    item = _make_item()
    restored = RawNewsItem.from_dict(item.to_dict())
    assert restored == item
