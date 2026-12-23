"""Cross-source corroboration for Track B (Anhang A.2 mechanism 2 + Abschnitt 5).

Cross-source similarity is deliberately NOT resolved at ingestion (Anhang
A.2) — different sources reporting the same story are kept as separate
raw_news.jsonl entries on purpose. This module does the "einfacher
Zeitfenster+Keyword-Overlap-Vergleich" the doc describes: two Track B items
corroborate each other if they fall within a 15-minute window AND share the
same best-matched entity or the same best-matched keyword.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from core.models import RawNewsItem
from core.track_b_scorer import EntityKeywordMatcher

CORROBORATION_WINDOW_MINUTES = 15


def _parse_iso(ts: str) -> datetime:
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def _within_window(a: str, b: str, window_minutes: int = CORROBORATION_WINDOW_MINUTES) -> bool:
    delta = abs((_parse_iso(a) - _parse_iso(b)).total_seconds())
    return delta <= window_minutes * 60


def _same_event(matcher: EntityKeywordMatcher, item_a: RawNewsItem, item_b: RawNewsItem) -> bool:
    entity_a = matcher.find_best_entity(item_a.headline)
    entity_b = matcher.find_best_entity(item_b.headline)
    if entity_a is not None and entity_b is not None and entity_a.name == entity_b.name:
        return True

    keyword_a = matcher.find_best_keyword(item_a.headline)
    keyword_b = matcher.find_best_keyword(item_b.headline)
    if keyword_a is not None and keyword_b is not None and keyword_a.matched_keyword == keyword_b.matched_keyword:
        return True

    return False


def count_independent_sources(
    item: RawNewsItem,
    candidates: list[RawNewsItem],
    matcher: EntityKeywordMatcher,
    window_minutes: int = CORROBORATION_WINDOW_MINUTES,
) -> int:
    """Counts distinct source_ids (including `item`'s own source) reporting
    the same event within the corroboration window. `candidates` should be
    all other Track B items currently in raw_news.jsonl — filtering is done
    here, not by the caller."""
    source_ids = {item.source_id}
    for candidate in candidates:
        if candidate.track != "B":
            continue
        if candidate.source_id == item.source_id:
            continue  # same source polled twice is not independent corroboration
        if not _within_window(item.fetched_at, candidate.fetched_at, window_minutes):
            continue
        if not _same_event(matcher, item, candidate):
            continue
        source_ids.add(candidate.source_id)
    return len(source_ids)
