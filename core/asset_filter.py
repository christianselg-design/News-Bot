"""Asset-Relevanz-Filter (Anhang A.3).

Track A items are always relevant (already pre-filtered to macro indicators).
Track B items are matched against the ticker watchlists plus a small macro
keyword list. A miss doesn't drop the item — it still lands in
raw_news.jsonl for traceability, it just doesn't get `asset_matches` and
downstream (scorer) treats an empty match list as "not scored".
"""
from __future__ import annotations

import re

from core.models import RawNewsItem


def _binance_pair_to_base(symbol: str) -> str:
    for quote in ("USDC", "USDT", "USD"):
        if symbol.endswith(quote) and len(symbol) > len(quote):
            return symbol[: -len(quote)]
    return symbol


class AssetRelevanceFilter:
    def __init__(self, watchlists: dict[str, list[str]], macro_keywords: list[str]):
        self._alpaca_symbols = set(watchlists.get("alpaca", []))
        binance_raw = watchlists.get("binance", [])
        # Match both the full pair (BTCUSDC) and the base asset (BTC) in headlines.
        self._binance_symbols = set(binance_raw) | {_binance_pair_to_base(s) for s in binance_raw}
        self._macro_keywords = [kw.lower() for kw in macro_keywords]

    def find_matches(self, item: RawNewsItem) -> list[str]:
        if item.track == "A":
            return []  # Track A doesn't need ticker matches, it's scoped via asset_scope already
        headline = item.headline
        matches: list[str] = []

        candidates: set[str] = set()
        if item.asset_scope in ("alpaca", "both"):
            candidates |= self._alpaca_symbols
        if item.asset_scope in ("binance", "both"):
            candidates |= self._binance_symbols

        for symbol in candidates:
            if re.search(rf"\b{re.escape(symbol)}\b", headline, re.IGNORECASE):
                matches.append(symbol)

        return sorted(set(matches))

    def has_macro_keyword(self, item: RawNewsItem) -> bool:
        headline_lower = item.headline.lower()
        return any(kw in headline_lower for kw in self._macro_keywords)

    def is_relevant(self, item: RawNewsItem) -> bool:
        """Whether this item should go into the scorer (Phase 4/5)."""
        if item.track == "A":
            return True
        return bool(item.asset_matches) or self.has_macro_keyword(item)

    def annotate(self, item: RawNewsItem) -> RawNewsItem:
        """Fills item.asset_matches in place and returns it."""
        item.asset_matches = self.find_matches(item)
        return item
