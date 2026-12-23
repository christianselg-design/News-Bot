from core.asset_filter import AssetRelevanceFilter
from core.models import RawNewsItem


def _watchlists():
    return {"alpaca": ["SPY", "AAPL", "TSLA"], "binance": ["BTCUSDC", "ETHUSDC"]}


def _item(headline, track="B", asset_scope="both"):
    return RawNewsItem(
        source_id="yahoo_finance",
        track=track,
        asset_scope=asset_scope,
        credibility_tier=0.7,
        fetched_at="2026-07-02T14:32:00Z",
        published_at=None,
        headline=headline,
        url="https://example.com/a",
        language="en",
    )


def test_track_a_always_relevant_no_matches_needed():
    f = AssetRelevanceFilter(_watchlists(), macro_keywords=[])
    item = _item("Fed holds rates steady", track="A")
    assert f.is_relevant(item) is True
    assert f.find_matches(item) == []


def test_track_b_matches_alpaca_ticker():
    f = AssetRelevanceFilter(_watchlists(), macro_keywords=[])
    item = _item("AAPL beats earnings expectations", asset_scope="alpaca")
    matches = f.find_matches(item)
    assert matches == ["AAPL"]


def test_track_b_matches_binance_base_asset_not_just_full_pair():
    f = AssetRelevanceFilter(_watchlists(), macro_keywords=[])
    item = _item("BTC drops 5% after exchange outage", asset_scope="binance")
    assert "BTC" in f.find_matches(item)


def test_track_b_no_ticker_match_and_no_macro_keyword_is_not_relevant():
    f = AssetRelevanceFilter(_watchlists(), macro_keywords=["inflation"])
    item = _item("Local bakery wins award", asset_scope="both")
    assert f.is_relevant(item) is False


def test_track_b_macro_keyword_makes_item_relevant_without_ticker():
    f = AssetRelevanceFilter(_watchlists(), macro_keywords=["recession"])
    item = _item("Economists warn of looming recession", asset_scope="both")
    assert f.is_relevant(item) is True
    assert f.find_matches(item) == []  # no ticker match, but still relevant


def test_ticker_match_is_case_insensitive():
    f = AssetRelevanceFilter(_watchlists(), macro_keywords=[])
    item = _item("aapl announces new product", asset_scope="alpaca")
    assert "AAPL" in f.find_matches(item)


def test_substring_false_positive_avoided_by_word_boundary():
    # "SPY" should not match inside an unrelated longer word.
    f = AssetRelevanceFilter(_watchlists(), macro_keywords=[])
    item = _item("A spyware vendor was fined", asset_scope="alpaca")
    assert f.find_matches(item) == []


def test_asset_scope_restricts_candidate_set():
    f = AssetRelevanceFilter(_watchlists(), macro_keywords=[])
    item = _item("BTC and AAPL both mentioned here", asset_scope="alpaca")
    matches = f.find_matches(item)
    assert "AAPL" in matches
    assert "BTC" not in matches


def test_annotate_sets_asset_matches_in_place():
    f = AssetRelevanceFilter(_watchlists(), macro_keywords=[])
    item = _item("TSLA rallies on delivery numbers", asset_scope="alpaca")
    f.annotate(item)
    assert item.asset_matches == ["TSLA"]
